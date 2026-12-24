"""The virtual sound card on Linux: PulseAudio, or PipeWire through its PulseAudio server.

  rfsound_tx    sink    "RadioFoundry TX"   applications play here; its monitor is what we transmit
  rfsound_feed  sink    (internal)          we play received audio here
  rfsound_rx    source  "RadioFoundry RX"   the feed's monitor under a name of its own; applications record it
"""
import fcntl
import logging
import os
import re
import struct
import subprocess
import termios
import threading
import time

from .usrp import FRAME_BYTES, FRAME_S, RATE, SILENCE

log = logging.getLogger("rfsound")

TX_SINK, RX_SOURCE = "rfsound_tx", "rfsound_rx"        # with the default name

PIPE_MAX = 12 * FRAME_BYTES        # 240 ms: more would only add delay
IDLE_MAX = 3 * FRAME_BYTES
WATCH_S = 5


class AudioError(Exception):
    pass


def _pactl(*args):
    try:
        r = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=10,
                           env=_env())
    except FileNotFoundError:
        raise AudioError("pactl not found: install pulseaudio-utils")
    except subprocess.TimeoutExpired:
        raise AudioError("the sound server doesn't answer")
    if r.returncode:
        raise AudioError("pactl %s: %s" % (args[0], r.stderr.strip() or "failed"))
    return r.stdout


def _env():
    return dict(os.environ, LC_ALL="C")


def _streams(text):
    """[(("pid" or "module", its number), device number)] from pactl list source-outputs or sink-inputs"""
    out = []
    for block in re.split(r"\n(?=S\w+ (?:Output|Input) #)", text):
        device = re.search(r"^\s+(?:Source|Sink): (\d+)", block, re.M)
        for kind, pattern in (("pid", r'application\.process\.id = "(\d+)"'), ("module", r"^\s+Owner Module: (\d+)")):
            m = re.search(pattern, block, re.M)
            if device and m:
                out.append(((kind, m[1]), device[1]))
    return out


def play(pcm, rate, name=TX_SINK):
    """Play as an application would; returns when it has been played"""
    subprocess.run(["pacat", "--playback", "--device=" + name, "--raw", "--format=s16le", "--rate=%d" % rate,
                    "--channels=1", "--latency-msec=60"], input=pcm)


class PulseCard:
    """name: the beginning of the devices' names, so that several radios can each have a card"""

    def __init__(self, name="rfsound"):
        self.tx_sink, self.feed_sink, self.rx_source = name + "_tx", name + "_feed", name + "_rx"
        self.title = "RadioFoundry" + ("" if name == "rfsound" else " " + name)
        self.names = {"output": self.title + " TX (to radio)", "input": self.title + " RX (from radio)"}
        self._modules = []
        self._play = self._rec = None

    def open(self):
        self._remove_leftovers()
        self._load("module-null-sink", "sink_name=" + self.tx_sink, "rate=48000", "channels=2",
                   "sink_properties='device.description=\"%s\"'" % self.names["output"])
        self._load("module-null-sink", "sink_name=" + self.feed_sink, "rate=48000", "channels=1",
                   "sink_properties='device.description=\"%s internal\"'" % self.title)
        self._load("module-remap-source", "source_name=" + self.rx_source,
                   "master=" + self.feed_sink + ".monitor", "channels=1", "master_channel_map=mono", "channel_map=mono",
                   "source_properties='device.description=\"%s\"'" % self.names["input"])
        for args in (("set-sink-volume", self.tx_sink), ("set-sink-volume", self.feed_sink),
                     ("set-source-volume", self.rx_source)):
            _pactl(*args, "100%")
        fmt = ["--raw", "--format=s16le", "--rate=%d" % RATE, "--channels=1"]
        # The left channel only: QSSTV leaves the right one silent, and the mean of both would be half as loud
        self._rec = subprocess.Popen(
            ["parec", "--device=" + self.tx_sink + ".monitor", "--latency-msec=20", "--client-name=rfsound",
             "--stream-name=to radio", "--channel-map=front-left", *fmt], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            start_new_session=True)
        self._play = subprocess.Popen(
            ["pacat", "--playback", "--device=" + self.feed_sink, "--latency-msec=60", "--client-name=rfsound",
             "--stream-name=from radio", *fmt], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            start_new_session=True)
        os.set_blocking(self._play.stdin.fileno(), False)
        self._settle()
        for _ in range(20):
            wrong = self._misrouted()
            if not wrong:
                threading.Thread(target=self._watch, args=(self._rec,), daemon=True).start()
                return
            time.sleep(0.1)
        raise AudioError("the sound server connected " + wrong)

    def _misrouted(self):
        """Which of our streams isn't connected to our own devices, None if all are right. While the desktop starts,
        PipeWire may connect them to the default devices: the radio would transmit the PC's sound"""
        for kind, streams, wanted in (
                ("sources", "source-outputs", ((self._rec, self.tx_sink + ".monitor"),
                                               (self._modules[2], self.feed_sink + ".monitor"))),
                ("sinks", "sink-inputs", ((self._play, self.feed_sink),))):
            devices = dict(line.split("\t")[:2] for line in _pactl("list", "short", kind).splitlines())
            listed = _streams(_pactl("list", streams))
            for who, device in wanted:
                key = ("module", who) if isinstance(who, str) else ("pid", str(who.pid))
                found = [devices.get(d) for k, d in listed if k == key]
                if found != [device]:
                    return "%s to %s" % (device, found[0] if found else "nothing")
        return None

    def _watch(self, rec):
        """Ends the card, so that it is opened again, when its streams have been moved to other devices"""
        while rec.poll() is None:
            wrong = None
            for pause in (WATCH_S, 0.5):            # twice: a change may be under way
                time.sleep(pause)
                try:
                    wrong = self._misrouted() if rec.poll() is None else None
                except AudioError:
                    wrong = None                    # no answer is no proof
                if not wrong:
                    break
            if wrong and rec.poll() is None:
                log.warning("the sound server moved %s", wrong)
                rec.terminate()

    def _settle(self):
        """PulseAudio's null sink starts with a block of up to 2 s and takes nothing more until that has played: the
        card is ready once silence flows at the normal rate"""
        flowing = 0
        blocked = False
        due = time.perf_counter()
        for _ in range(200):
            flowing = flowing + 1 if self.write(SILENCE) else 0
            blocked = blocked or not flowing
            if flowing >= (15 if blocked else 25):
                while self._waiting() > FRAME_BYTES and self.alive():
                    time.sleep(FRAME_S / 4)     # what piled up would stay as delay
                return
            due += FRAME_S
            time.sleep(max(0, due - time.perf_counter()))
        raise AudioError("the sound server doesn't play")

    def _load(self, *args):
        self._modules.append(_pactl("load-module", *args).strip())

    def _remove_leftovers(self):
        """Devices of an earlier run that was killed"""
        for line in _pactl("list", "short", "modules").splitlines():
            f = line.split("\t")
            if len(f) >= 3 and any("_name=" + n in f[2] for n in (self.tx_sink, self.feed_sink, self.rx_source)):
                try:
                    _pactl("unload-module", f[0])
                except AudioError:
                    pass                        # went with its master

    def alive(self):
        return all(p is not None and p.poll() is None for p in (self._play, self._rec))

    def read(self):
        """20 ms of what applications play; blocks. None once the stream has ended"""
        out = b""
        while len(out) < FRAME_BYTES:
            more = self._rec.stdout.read(FRAME_BYTES - len(out))
            if not more:
                return None
            out += more
        return out

    def _waiting(self):
        """Bytes the player hasn't taken yet"""
        return struct.unpack("i", fcntl.ioctl(self._play.stdin.fileno(), termios.FIONREAD, bytes(4)))[0]

    def write(self, pcm, idle=False):
        """20 ms for the applications to record; idle: only silence between receptions. False if it was dropped"""
        try:
            # Limited here and not by F_SETPIPE_SZ: a one-page pipe takes only part of a write now and then
            waiting = self._waiting()
            if idle and waiting > IDLE_MAX:
                return True                     # catch up now, so that a reception finds room
            return waiting <= PIPE_MAX and self._play.stdin.write(pcm) == len(pcm)
        except (OSError, ValueError):
            return False

    def close(self):
        for p in (self._play, self._rec):
            if p is not None and p.poll() is None:
                p.terminate()
                try:
                    p.wait(2)
                except subprocess.TimeoutExpired:
                    p.kill()
        for m in reversed(self._modules):
            try:
                _pactl("unload-module", m)
            except AudioError as e:
                log.debug("%s", e)
        self._modules = []
