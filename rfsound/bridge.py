"""The bridge: USRP frames on one side, the virtual sound card and PTT on the other"""
import array
import collections
import json
import logging
import math
import os
import socket
import sys
import threading
import time

from . import __version__, radio, usrp
from .config import state_path

log = logging.getLogger("rfsound")

HELLO_S = 10.0          # a keyup 0 frame this often: the radio (and a firewall) keep sending audio to us
CUSHION = 4             # captured frames kept while not transmitting: evens out the sound server's bursts
# The radio starts to play once it has 60 ms, and repeats samples (a jump for SSTV) when it has less than 50 on average.
# So one captured frame goes out early, from this tick of a transmission: after the radio's start, or it would only start
# sooner. And only while EARLY_SPARE frames wait, or a late sound server would leave a gap
EARLY_TICK = 10
EARLY_SPARE = 3
QUEUE_MAX = 25          # 0.5 s


def scale(pcm, gain):
    if gain == 1.0:
        return pcm
    a = array.array("h", pcm)
    return array.array("h", [max(-32768, min(32767, round(s * gain))) for s in a]).tobytes()


def level_db(pcm):
    a = array.array("h", pcm)
    e = sum(s * s for s in a) / len(a)
    return 10 * math.log10(e / 32768.0 ** 2) if e else -99.0


class Bridge:
    """link_finder() gives (radio ip, our ip) or None; card is the sound card (audio_pulse.PulseCard)"""

    def __init__(self, cfg, card, link_finder=None, radio_port=usrp.RADIO_PORT, host_port=usrp.HOST_PORT,
                 http_port=80, state_file=None):
        self.cfg = cfg
        self.card = card
        self.card_ok = False
        self.find = link_finder or self._find_link
        self.radio_port, self.host_port, self.http_port = radio_port, host_port, http_port
        self.state_file = state_file or state_path(cfg.get("audio", "name"))
        self.rx = usrp.RxBuffer(cfg.getfloat("audio", "rx_buffer_ms"))
        self.rx_gain = 10 ** (cfg.getfloat("audio", "rx_gain_db") / 20)
        self.tx_gain = 1.0
        self.tail = cfg.getfloat("ptt", "tail_ms") / 1000
        self.timeout = cfg.getfloat("ptt", "timeout_s")
        self.vox = cfg.getboolean("ptt", "vox")
        self.vox_db = cfg.getfloat("ptt", "vox_threshold_db")
        self.vox_hang = cfg.getfloat("ptt", "vox_hang_ms") / 1000

        self.stop_event = threading.Event()
        self.lock = threading.RLock()           # link, PTT owners and the transmit state
        self.sock = None
        self.link = None                        # (radio ip, our ip)
        self.radio = {}                         # the radio's /status, as last read
        self.radio_t = 0.0
        self.owners = set()
        self.keyed = False
        self.key_t = self.release_t = 0.0
        self.drain = self.ticks = 0
        self.early = False                      # the early frame of this transmission is sent
        self.tail_extra = 0.0                   # the sound card's own delay
        self.locked_out = False                 # after the time-out, until every PTT is released
        self.key_checked = True
        self.seq = 0
        self.txq = collections.deque()
        self.vox_t = -1e9
        self.last_rx = 0.0
        self.silent_frames = 0
        self.frames_in = self.frames_out = self.tx_empty = self.card_drops = 0
        self.warned = set()
        self.threads = []

    # --- life

    def start(self):
        for f in (self._card_loop, self._clock_loop, self._link_loop):
            t = threading.Thread(target=f, name=f.__name__, daemon=True)
            t.start()
            self.threads.append(t)

    def stop(self):
        with self.lock:
            self._unkey()
        self.stop_event.set()
        with self.lock:
            sock, self.sock, self.link = self.sock, None, None
        if sock:
            sock.close()
        if self.card_ok:
            self.card.close()                   # ends the card thread's read
        for t in self.threads:
            t.join(5)
        try:
            os.unlink(self.state_file)
        except OSError:
            pass

    def _warn_once(self, key, *msg):
        if key not in self.warned:
            self.warned.add(key)
            log.warning(*msg)

    # --- PTT

    def ptt(self, owner, on):
        """An application's PTT. False if the radio can't transmit now"""
        with self.lock:
            if not on:
                self.owners.discard(owner)
                if not self.owners:
                    self.locked_out = False
                    if self.keyed and not self.release_t:
                        self.release_t = time.perf_counter()
                        self.drain = len(self.txq)      # captured before the release: still to be sent
                return True
            if self.link is None or self.locked_out or not self.card_ok:
                return False
            self.owners.add(owner)
            self.release_t = 0.0
            if not self.keyed:
                self.keyed = True
                self.ticks = 0
                self.early = False
                self.key_t = time.perf_counter()
                self.key_checked = False
                self.rx.end()
                if getattr(self.card, "shared", False):
                    # Received audio, on a cable for both directions. Its length stays, as the cushion
                    self.txq = collections.deque([usrp.SILENCE] * len(self.txq))
                log.info("transmitting (%s)", owner)
            return True

    @property
    def ptt_on(self):
        return bool(self.owners)

    @property
    def squelch_open(self):
        return self.rx.active and not self.keyed

    def _send(self, keyup, pcm=usrp.SILENCE):
        if self.sock is None or self.link is None:
            return
        try:
            self.sock.sendto(usrp.pack(self.seq, keyup, pcm), (self.link[0], self.radio_port))
            self.seq += 1
            self.frames_out += 1
        except OSError as e:
            log.debug("send: %s", e)

    def _unkey(self):
        if self.keyed:
            self.keyed = False
            self.release_t = 0.0
            for _ in range(2):                  # the second in case the first is lost
                self._send(False)
            log.info("transmission ended after %.1f s", time.perf_counter() - self.key_t)

    # --- sound card

    def _card_loop(self):
        while not self.stop_event.is_set():
            try:
                self.card.open()
            except Exception as e:
                self.card.close()
                self._warn_once("card", "no sound card: %s (trying again)", e)
                self.stop_event.wait(3)
                continue
            self.warned.discard("card")
            self.card_ok = True
            log.info("sound card ready")
            problem = self._card_warning()
            if problem:
                self._warn_once("cable", "%s", problem)
            vox = self.vox
            self.tail_extra = getattr(self.card, "delay", 0)
            if vox and getattr(self.card, "shared", False):
                vox = False                     # it would hear, and transmit, what we receive
                self._warn_once("vox", "VOX needs a second audio cable for receive: it stays off")
            preroll = 15 if vox else getattr(self.card, "cushion", CUSHION)
            while True:
                pcm = self.card.read()
                if pcm is None:
                    break
                if vox:
                    self._run_vox(pcm)
                with self.lock:
                    self.txq.append(pcm)
                    limit = QUEUE_MAX if self.keyed else preroll
                    while len(self.txq) > limit:
                        self.txq.popleft()
            self.card_ok = False
            if not self.stop_event.is_set():
                log.warning("the sound server closed the card: opening it again")
                with self.lock:
                    self.owners.clear()
                    self._unkey()
                self.card.close()
                self.stop_event.wait(1)

    def _card_warning(self):
        return self.card.warning() if self.card_ok and hasattr(self.card, "warning") else None

    def _run_vox(self, pcm):
        now = time.perf_counter()
        if level_db(pcm) > self.vox_db:
            self.vox_t = now
            if "vox" not in self.owners:
                self.ptt("vox", True)
        elif now - self.vox_t > self.vox_hang and ("vox" in self.owners or self.locked_out):
            self.ptt("vox", False)

    # --- the 20 ms clock: both the virtual card and we run on the computer's clock, so nothing drifts here

    def _clock_loop(self):
        due = time.perf_counter()
        while not self.stop_event.is_set():
            due += usrp.FRAME_S
            delay = due - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            elif delay < -0.5:
                due = time.perf_counter()          # suspended, or stalled: don't catch up
            pcm = self.rx.pop()
            idle = pcm is usrp.SILENCE and not self.rx.active
            if self.card_ok and not self.card.write(pcm if idle else scale(pcm, self.rx_gain), idle):
                self.card_drops += 1
            self._tx_tick(time.perf_counter())

    def _tx_tick(self, now):
        with self.lock:
            if not self.keyed:
                return
            if now - self.key_t >= self.timeout:
                log.warning("transmit time-out")
                self.locked_out = bool(self.owners)
                self.owners.clear()
                self._unkey()
                return
            if self.release_t and now - self.release_t >= self.tail + self.tail_extra and self.drain <= 0:
                self._unkey()
                return
            self.ticks += 1
            if not self.early and self.ticks >= EARLY_TICK and len(self.txq) >= EARLY_SPARE:
                self.early = True
                self.drain -= 1
                self._send(True, scale(self.txq.popleft(), self.tx_gain))
            self.drain -= 1
            if self.txq:
                self._send(True, scale(self.txq.popleft(), self.tx_gain))
            else:
                self.tx_empty += 1
                self._send(True)

    # --- the radio

    def _find_link(self):
        address = self.cfg.get("radio", "address").strip()
        if address.lower() == "auto":
            return radio.find_usb()
        host = radio.local_address_for(address)
        if not host:
            return None
        # Another way there, for example the internet after unplugging, only if a radio answers on it
        if (address, host) != self.link and radio.status(address, self.http_port) is None:
            return None
        return address, host

    def _link_loop(self):
        hello_t = -1e9
        misses = 0
        while not self.stop_event.is_set():
            now = time.perf_counter()
            found = self.find()
            if found != self.link:
                self._disconnect()
                if found and self._connect(found):
                    hello_t, misses = -1e9, 0
            if self.link is None:
                self._warn_once("radio", "waiting for the radio: connect it by USB and choose Tools > USB network")
            else:
                self.warned.discard("radio")
                if now - hello_t >= HELLO_S:
                    hello_t = now
                    with self.lock:
                        if not self.keyed:
                            self._send(False)
                    # Not while receiving: on some radios an answer costs an audio frame (RadioFoundry #2117)
                    if not self.keyed and not self.rx.receiving:
                        misses = 0 if self.refresh(0) else misses + 1
                        if misses >= 3:
                            log.warning("the radio doesn't answer")
                            self._disconnect()
                self._check_keyed(now)
            if self.rx.receiving and now - self.last_rx > 1.0:
                self.rx.end()
            self._write_state()
            self.stop_event.wait(0.5 if self.link else 2)

    def _connect(self, link):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.bind((link[1], self.host_port))
        except OSError as e:
            sock.close()
            self._warn_once("bind", "UDP port %d: %s. Is another USRP program running?", self.host_port, e)
            return False
        self.warned.discard("bind")
        with self.lock:
            self.sock, self.link = sock, link
        t = threading.Thread(target=self._rx_loop, args=(sock, link[0]), daemon=True)
        t.start()
        s = self.refresh(0) or {}
        name = s.get("radio", "radio")
        peak = radio.full_scale(name, radio.view(link[0], "board", self.http_port).get("board.rev"))
        self.tx_gain = peak / 32767 * 10 ** (self.cfg.getfloat("audio", "tx_gain_db") / 20)
        log.info("connected to %s at %s", name, link[0])
        if s and "usrp.keyed" not in radio.view(link[0], "usrp", self.http_port):
            log.warning("this radio's firmware has no audio linking: build it in with the web installer's Custom "
                        "option \"Audio linking (USRP over UDP, port 34001)\"")
        return True

    def _disconnect(self):
        with self.lock:
            if self.link is None:
                return
            self.owners.clear()
            self._unkey()
            sock, self.sock, self.link, self.radio = self.sock, None, None, {}
        sock.close()
        self.rx.end()
        log.info("radio disconnected")

    def _rx_loop(self, sock, radio_ip):
        while True:
            try:
                data, addr = sock.recvfrom(2048)
            except OSError:
                if self.sock is not sock:
                    return
                time.sleep(0.05)
                continue
            if self.sock is not sock:
                return
            f = usrp.parse(data) if addr[0] == radio_ip else None
            if f is None:
                continue
            seq, keyup, typ, body = f
            if typ == usrp.TYPE_ADPCM:
                self._warn_once("adpcm", "this radio sends compressed audio (a radio on a serial cable): "
                                "not supported yet")
                continue
            if typ != usrp.TYPE_VOICE or len(body) != usrp.FRAME_BYTES:
                continue
            self.frames_in += 1
            self.last_rx = time.perf_counter()
            if keyup:
                self._check_silence(any(body))
            if not self.keyed:
                self.rx.push(seq, keyup, body)

    def _check_silence(self, sound):
        """An open squelch without any sound: the radio mutes itself"""
        self.silent_frames = 0 if sound else self.silent_frames + 1
        if sound:
            self.warned.discard("silent")
        elif self.silent_frames >= 10:
            self._warn_once("silent", "the radio receives but sends silence. On the APRS frequency: turn off "
                            "APRS > Mute APRS audio on the radio")

    def refresh(self, max_age=2.0):
        """The radio's /status, read again if older than max_age and the audio link is idle"""
        link = self.link
        if link is None:
            return None
        busy = self.keyed or self.rx.receiving
        if self.radio and (busy or time.perf_counter() - self.radio_t < max_age):
            return self.radio
        s = radio.status(link[0], self.http_port)
        if s is not None:
            if s["mode"] != "fm" and s["mode"] != self.radio.get("mode"):
                log.warning("the channel is %s: digital voice destroys data and SSTV signals, choose an FM channel",
                            s["mode"].upper())
            self.radio, self.radio_t = s, time.perf_counter()
        return s

    def _check_keyed(self, now):
        """Once per transmission: does the radio really transmit?"""
        if self.key_checked or not self.keyed or now - self.key_t < 0.7:
            return
        self.key_checked = True
        s = radio.status(self.link[0], self.http_port)
        if s and self.keyed and s.get("state") != "tx":
            log.warning("PTT is on but the radio doesn't transmit (state %s): is the channel receive-only, "
                        "or in hotspot mode?", s.get("state"))

    # --- state for "rfsound status"

    def state(self):
        return {
            "version": __version__, "pid": os.getpid(), "time": time.time(),
            "sound_card": self.card_ok, "card_warning": self._card_warning(),
            "devices": getattr(self.card, "names", {}),
            "radio_address": self.link[0] if self.link else None,
            "radio": {k: self.radio.get(k) for k in ("radio", "version", "channel", "rx_hz", "mode", "bw", "power")}
            if self.radio else None,
            "radio_muted": "silent" in self.warned, "transmitting": self.keyed, "receiving": self.squelch_open, "vox": self.vox,
            "frames_in": self.frames_in, "frames_out": self.frames_out, "rx_lost": self.rx.lost,
            "rx_underruns": self.rx.underruns, "rx_slips": self.rx.slips, "rx_overflows": self.rx.overflows,
            "tx_empty": self.tx_empty, "card_drops": self.card_drops,
        }

    def _write_state(self):
        try:
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            tmp = self.state_file + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.state(), f)
            os.replace(tmp, self.state_file)
        except OSError as e:
            self._warn_once("state", "status file: %s", e)


def default_card(cfg):
    if sys.platform == "win32":
        from .audio_winmm import CableCard
        return CableCard(cfg.get("audio", "tx_cable").strip(), cfg.get("audio", "rx_cable").strip())
    if sys.platform.startswith("linux"):
        from .audio_pulse import PulseCard
        return PulseCard(cfg.get("audio", "name"))
    raise SystemExit("rfsound runs on Linux and Windows")
