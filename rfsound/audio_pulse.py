"""The virtual sound card on Linux: PulseAudio, or PipeWire through its PulseAudio server.

  rfsound_tx    sink    "RadioFoundry TX"   applications play here; its monitor is what we transmit
  rfsound_feed  sink    (internal)          we play received audio here
  rfsound_rx    source  "RadioFoundry RX"   the feed's monitor under a name of its own; applications record it
"""
import fcntl
import logging
import os
import struct
import subprocess
import termios
import time

from .usrp import FRAME_BYTES, FRAME_S, RATE, SILENCE

log = logging.getLogger("rfsound")

TX_SINK, FEED_SINK, RX_SOURCE = "rfsound_tx", "rfsound_feed", "rfsound_rx"

PIPE_MAX = 12 * FRAME_BYTES        # 240 ms: more would only add delay
IDLE_MAX = 3 * FRAME_BYTES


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


def play(pcm, rate, name=TX_SINK):
    """Play as an application would; returns when it has been played"""
    subprocess.run(["pacat", "--playback", "--device=" + name, "--raw", "--format=s16le", "--rate=%d" % rate,
                    "--channels=1", "--latency-msec=60"], input=pcm)


class PulseCard:
    names = {"output": "RadioFoundry TX (to radio)", "input": "RadioFoundry RX (from radio)"}

    def __init__(self):
        self._modules = []
        self._play = self._rec = None

    def open(self):
        self._remove_leftovers()
        self._load("module-null-sink", "sink_name=" + TX_SINK, "rate=48000", "channels=2",
                   "sink_properties='device.description=\"RadioFoundry TX (to radio)\"'")
        self._load("module-null-sink", "sink_name=" + FEED_SINK, "rate=48000", "channels=1",
                   "sink_properties='device.description=\"RadioFoundry internal\"'")
        self._load("module-remap-source", "source_name=" + RX_SOURCE, "master=" + FEED_SINK + ".monitor", "channels=1", "master_channel_map=mono", "channel_map=mono",
                   "source_properties='device.description=\"RadioFoundry RX (from radio)\"'")
        for args in (("set-sink-volume", TX_SINK), ("set-sink-volume", FEED_SINK), ("set-source-volume", RX_SOURCE)):
            _pactl(*args, "100%")
        fmt = ["--raw", "--format=s16le", "--rate=%d" % RATE, "--channels=1"]
        # The left channel only: QSSTV leaves the right one silent, and the mean of both would be half as loud
        self._rec = subprocess.Popen(
            ["parec", "--device=" + TX_SINK + ".monitor", "--latency-msec=20", "--client-name=rfsound",
             "--stream-name=to radio", "--channel-map=front-left", *fmt], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            start_new_session=True)
        self._play = subprocess.Popen(
            ["pacat", "--playback", "--device=" + FEED_SINK, "--latency-msec=60", "--client-name=rfsound",
             "--stream-name=from radio", *fmt], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
            start_new_session=True)
        os.set_blocking(self._play.stdin.fileno(), False)
        self._settle()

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
            if len(f) >= 3 and any("_name=" + n in f[2] for n in (TX_SINK, FEED_SINK, RX_SOURCE)):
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
