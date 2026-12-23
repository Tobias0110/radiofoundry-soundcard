#!/usr/bin/env python3
"""TRANSMITS. Two radios that hear each other, each with a running rfsound. Use dummy loads, close together.

  python3 tests/two_radios.py A.conf B.conf [packets] [singles] [connect] [clock]    the settings files of the two rfsound

packets: 20 packets of 1200 baud each way, decoded from the other radio's sound card
singles: 20 packets each way, each with its own PTT, as in real use: what goes wrong at the start of a transmission shows
only here. LEAD=1800 in the environment: ms of flags before each, like Direwolf's TXDELAY (300 if not set)
connect: two Direwolf make an AX.25 connection (what BBS and Winlink use) and send a text each way, with acknowledgements
clock: 40 s of a steady tone each way, its timing (SSTV). Needs numpy; only when asked for
"""
import array
import math
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from rfsound import config  # noqa: E402
from rfsound.audio_pulse import play  # noqa: E402
from rfsound.cli import read_state  # noqa: E402

TEXT = "".join("%03d The quick brown fox jumps over the lazy dog 0123456789\r" % i for i in range(1, 13)).encode()


class Side:
    def __init__(self, path, call, agw):
        self.cfg = config.load(path)
        self.name, self.call, self.agw = self.cfg.get("audio", "name"), call, agw
        self.rig = self.cfg.get("ptt", "rigctl_host"), self.cfg.getint("ptt", "rigctl_port")
        s = self.state()
        self.radio = s["radio"]["radio"]
        print("%s: %s on %.4f MHz, %s" % (self.name, self.radio, s["radio"]["rx_hz"] / 1e6, s["radio"]["mode"]))
        if s["radio"]["mode"] != "fm":
            raise SystemExit("choose an FM channel")

    def state(self):
        s = read_state(self.cfg)
        if not s or not s["radio"]:
            raise SystemExit("no rfsound with a radio for " + self.name)
        return s

    def counters(self):
        return {k: v for k, v in self.state().items() if k.startswith(("rx_", "tx_", "card_", "frames"))}


def changed(before, after):
    return {k: after[k] - before[k] for k in after if after[k] != before[k]}


def packets(a, b, d):
    txt, wav, raw = (os.path.join(d, x) for x in ("p.txt", "p.wav", "p.raw"))
    with open(txt, "w") as f:
        f.writelines("N0CALL-1>TEST:rfsound packet %02d, the quick brown fox jumps over the lazy dog\n" % i
                     for i in range(1, 21))
    subprocess.run(["gen_packets", "-r", "48000", "-o", wav, txt], check=True, stdout=subprocess.DEVNULL)
    time.sleep(1)
    before = a.counters(), b.counters()
    with open(raw, "wb") as f:
        rec = subprocess.Popen(["parec", "--device=" + b.name + "_rx", "--raw", "--format=s16le", "--rate=48000",
                                "--channels=1", "--latency-msec=40"], stdout=f)
        with socket.create_connection(a.rig, 3) as s, wave.open(wav) as w:
            s.sendall(b"T 1\n")
            if s.recv(64).strip() != b"RPRT 0":
                raise SystemExit("the radio can't transmit")
            time.sleep(0.5)
            play(w.readframes(w.getnframes()), 48000, a.name + "_tx")
            s.sendall(b"T 0\n")
            s.recv(64)
        time.sleep(1.5)
        rec.terminate()
        rec.wait()
    pcm = open(raw, "rb").read()
    out = os.path.join(d, "rx-%s.wav" % b.name)
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        w.writeframes(pcm)
    r = subprocess.run(["atest", "-P", "A+", out], capture_output=True, text=True, errors="replace").stdout
    got = len(set(re.findall(r"rfsound packet (\d\d), the quick brown fox jumps over the lazy dog", r)))
    print("%s %s -> %s: %d of 20 packets, peak %d" % ("ok    " if got == 20 else "FAILED", a.radio, b.radio, got,
                                                     max(map(abs, array.array("h", pcm)))))
    print("       sender %s\n       receiver %s" % (changed(before[0], a.counters()), changed(before[1], b.counters())))
    return got == 20


def flags(ms):
    bits, level = [], 1
    for bit in (0, 1, 1, 1, 1, 1, 1, 0) * int(ms * 1.2 / 8):
        level ^= not bit                        # NRZI
        bits.append(level)
    phase, out = 0.0, array.array("h")
    for bit in bits:
        for _ in range(40):
            phase += 2 * math.pi * (1200 if bit else 2200) / 48000
            out.append(int(8000 * math.sin(phase)))
    return out


def singles(a, b, d):
    n, lead = 20, flags(int(os.environ.get("LEAD", 300)))
    txt, wav, raw, out = (os.path.join(d, x) for x in ("s.txt", "s.wav", "s.raw", "singles-%s.wav" % b.name))
    with open(raw, "wb") as f:
        rec = subprocess.Popen(["parec", "--device=" + b.name + "_rx", "--raw", "--format=s16le", "--rate=48000",
                                "--channels=1", "--latency-msec=40"], stdout=f)
        for i in range(n):
            with open(txt, "w") as t:
                t.write("N0CALL-1>TEST:single %02d, the quick brown fox jumps over the lazy dog\n" % i)
            subprocess.run(["gen_packets", "-r", "48000", "-o", wav, txt], check=True, stdout=subprocess.DEVNULL)
            with wave.open(wav) as w:
                pcm = array.array("h", w.readframes(w.getnframes()))
            loud = [k for k, v in enumerate(pcm) if abs(v) > 200]
            with socket.create_connection(a.rig, 3) as s:
                s.sendall(b"T 1\n")
                if s.recv(64).strip() != b"RPRT 0":
                    raise SystemExit("the radio can't transmit")
                play((lead + pcm[loud[0]:loud[-1] + 1]).tobytes(), 48000, a.name + "_tx")
                s.sendall(b"T 0\n")
                s.recv(64)
            time.sleep(0.9)
        rec.terminate()
        rec.wait()
    with wave.open(out, "wb") as w, open(raw, "rb") as f:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        w.writeframes(f.read())
    got = []
    for fix in "0", "1":
        r = subprocess.run(["atest", "-P", "A+", "-F", fix, out], capture_output=True, text=True, errors="replace").stdout
        got.append(len(set(re.findall(r"single (\d\d), the quick brown fox jumps over the lazy dog", r))))
    print("%s %s -> %s: %d of %d single packets, %d with one wrong bit allowed"
          % ("ok    " if got[0] == n else "FAILED", a.radio, b.radio, got[0], n, got[1]))
    return got[0] == n


def clock(a, b, d):
    import numpy as np
    secs, hz = 40, 1900
    raw = os.path.join(d, "clock.raw")
    tone = (16000 * np.sin(2 * np.pi * hz * np.arange(secs * 48000) / 48000)).astype("<i2").tobytes()
    before = b.counters()
    with open(raw, "wb") as f:
        rec = subprocess.Popen(["parec", "--device=" + b.name + "_rx", "--raw", "--format=s16le", "--rate=8000",
                                "--channels=1", "--latency-msec=40"], stdout=f)
        with socket.create_connection(a.rig, 3) as s:
            s.sendall(b"T 1\n")
            if s.recv(64).strip() != b"RPRT 0":
                raise SystemExit("the radio can't transmit")
            time.sleep(0.5)
            play(tone, 48000, a.name + "_tx")
            s.sendall(b"T 0\n")
            s.recv(64)
        time.sleep(1)
        rec.terminate()
        rec.wait()
    x = np.fromfile(raw, "<i2").astype(float)
    x = x[:len(x) // 160 * 160].reshape(-1, 160)
    z = (x * np.exp(-2j * np.pi * hz * np.arange(x.size) / 8000).reshape(-1, 160)).mean(1)
    on = np.flatnonzero(abs(z) > 0.5 * np.percentile(abs(z), 90))
    z = z[on[0] + 15:on[-1] - 15]
    good = abs(z) > 0.7 * np.median(abs(z))
    k, ph = np.flatnonzero(good), np.unwrap(np.angle(z[good]))
    p = np.polyfit(k, ph, 1)
    rest = np.abs(ph - np.polyval(p, k)).max() / (2 * np.pi * hz) * 1000
    ok = len(z) > (secs - 2) * 50 and rest < 0.05
    print("%s %s -> %s: %.0f s, clock %+.1f ppm, within %.3f ms of a straight line, %d blocks with a gap"
          % ("ok    " if ok else "FAILED", a.radio, b.radio, len(z) / 50, p[0] * 50 / (2 * np.pi * hz) * 1e6, rest,
             (~good).sum()))
    print("       receiver %s" % changed(before, b.counters()))
    return ok


class Agw(threading.Thread):
    """A program that uses Direwolf's AGW port"""

    def __init__(self, side):
        super().__init__(daemon=True)
        self.call, self.connected, self.data, self.log = side.call, None, b"", []
        self.s = socket.create_connection(("127.0.0.1", side.agw), 5)
        self.s.settimeout(None)
        self.send(b"X")                         # register the callsign
        self.start()

    def send(self, kind, to="", data=b""):
        self.s.sendall(struct.pack("<BxxxcxBx10s10sII", 0, kind, 0xF0, self.call.encode(), to.encode(), len(data), 0)
                       + data)

    def _exactly(self, n):
        b = b""
        while len(b) < n:
            more = self.s.recv(n - len(b))
            if not more:
                raise OSError
            b += more
        return b

    def run(self):
        try:
            while True:
                h = self._exactly(36)
                kind, other, n = h[4:5], h[8:18].split(b"\0")[0].decode(), struct.unpack("<I", h[28:32])[0]
                data = self._exactly(n)
                if kind == b"C":
                    self.connected = other
                elif kind == b"d":
                    self.connected = None
                elif kind == b"D":
                    self.data += data
        except OSError:
            pass


def wait(cond, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not cond():
        time.sleep(0.05)
    return cond()


def connect(a, b, d):
    procs, ok = [], True

    def check(name, good, detail=""):
        nonlocal ok
        ok = ok and bool(good)
        print("%s %s  %s" % ("ok    " if good else "FAILED", name, detail), flush=True)
        return good
    with open(os.path.join(d, "asound.conf"), "w") as f:
        f.write("</usr/share/alsa/alsa.conf>\n" + "".join(
            'pcm.%s { type asym playback.pcm { type plug slave.pcm { type pulse device "%s_tx" } } '
            'capture.pcm { type plug slave.pcm { type pulse device "%s_rx" } } }\n' % (s.name, s.name, s.name)
            for s in (a, b)))
    before = a.counters(), b.counters()
    try:
        for s in (a, b):
            conf = os.path.join(d, s.name + ".conf")
            with open(conf, "w") as f:
                f.write("ADEVICE %s\nARATE 48000\nCHANNEL 0\nMYCALL %s\nMODEM 1200\nPTT RIG 2 %s:%d\nTXDELAY 40\n"
                        "AGWPORT %d\nKISSPORT 0\n" % (s.name, s.call, *s.rig, s.agw))
            procs.append(subprocess.Popen(["direwolf", "-t", "0", "-c", conf], stderr=subprocess.STDOUT,
                                          stdout=open(os.path.join(d, s.name + ".log"), "w"),
                                          env=dict(os.environ, ALSA_CONFIG_PATH=os.path.join(d, "asound.conf"))))
        time.sleep(3)
        p, q = Agw(a), Agw(b)
        time.sleep(0.5)
        t = time.monotonic()
        p.send(b"C", b.call)
        if check("connection", wait(lambda: p.connected and q.connected, 30), "%.1f s" % (time.monotonic() - t)):
            for name, x, y, to in ((a.radio + " -> " + b.radio, p, q, b.call), (b.radio + " -> " + a.radio, q, p, a.call)):
                t = time.monotonic()
                x.send(b"D", to, TEXT)
                wait(lambda: len(y.data) >= len(TEXT), 60)
                s = time.monotonic() - t
                check("text " + name, y.data == TEXT, "%d of %d bytes in %.1f s" % (len(y.data), len(TEXT), s))
            time.sleep(3)
            p.send(b"d", b.call)
            check("disconnection", wait(lambda: not p.connected and not q.connected, 20))
        for s, x in zip((a, b), before):
            print("       %s %s" % (s.radio, changed(x, s.counters())))
    finally:
        for x in procs:
            x.terminate()
            x.wait()
    for s in (a, b):
        text = open(os.path.join(d, s.name + ".log"), errors="replace").read()
        print("       %s: %d frames sent, %d heard, %d REJ" % (s.radio, len(re.findall(r"(?m)^\[0[LH]\]", text)),
              len(re.findall(r"(?m)^\[0\.\d", text)), text.count("(REJ")))
    return ok


def main():
    a, b = Side(sys.argv[1], "N0CALL-1", 18101), Side(sys.argv[2], "N0CALL-2", 18102)
    d = tempfile.mkdtemp(prefix="rf2-")
    ok = True
    for t in sys.argv[3:] or ("packets", "connect"):
        if t in ("packets", "singles", "clock"):
            ok = globals()[t](a, b, d) and ok
            ok = globals()[t](b, a, d) and ok
        else:
            ok = connect(a, b, d) and ok
    print("files in", d)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
