#!/usr/bin/env python3
"""The whole path with a real sound server and a real Direwolf, against a simulated radio. Transmits nothing.

  python3 tests/e2e_direwolf.py           needs direwolf, pacat / parec and the ALSA pulse plugin; takes about 40 s

1. a tone through each direction arrives without a break (what SSTV needs)
2. Direwolf sends a beacon through the ALSA device with Hamlib PTT; the simulated radio records the frames
3. the simulated radio plays those frames back as received audio, and Direwolf decodes its own beacon
"""
import array
import cmath
import math
import os
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
from fakes import FakeRadio, wait  # noqa: E402
from rfsound import config, usrp  # noqa: E402
from rfsound.audio_pulse import RX_SOURCE, TX_SINK, PulseCard  # noqa: E402
from rfsound.bridge import Bridge  # noqa: E402
from rfsound.rigserver import RigServer  # noqa: E402

HZ = 1900
RAW = ["--raw", "--format=s16le", "--channels=1"]


def tone(rate, seconds):
    return array.array("h", [int(12000 * math.sin(2 * math.pi * HZ * i / rate)) for i in range(int(rate * seconds))])


def phase_steps(pcm, rate=8000):
    """(seconds of tone, largest phase step between 20 ms blocks in degrees), without 0.2 s at each end"""
    a = array.array("h", pcm)
    n = rate // 50
    ph = []
    for k in range(len(a) // n):
        z = sum(a[k * n + i] * cmath.exp(-2j * math.pi * HZ * (k * n + i) / rate) for i in range(n)) / n
        ph.append(cmath.phase(z) if abs(z) > 2000 else None)
    on = [i for i, p in enumerate(ph) if p is not None]
    if not on:
        return 0, 999
    mid = ph[on[0] + 10:on[-1] - 9]
    if None in mid:
        return len(on) / 50, 999
    return len(on) / 50, max(abs(math.degrees(cmath.phase(cmath.exp(1j * (b - a))))) for a, b in zip(mid, mid[1:]))


def play_from_radio(radio, pcm):
    due = time.monotonic()
    for i in range(0, len(pcm) - len(pcm) % usrp.FRAME_BYTES, usrp.FRAME_BYTES):
        radio.send(True, pcm[i:i + usrp.FRAME_BYTES])
        due += usrp.FRAME_S
        time.sleep(max(0, due - time.monotonic()))
    radio.send(False)


def main():
    fails = []

    def check(name, ok, detail=""):
        print("%-6s %s  %s" % ("ok" if ok else "FAILED", name, detail), flush=True)
        if not ok:
            fails.append(name)

    tmp = tempfile.mkdtemp(prefix="rfsound-e2e-")
    cfg = config.load("/dev/null")
    radio = FakeRadio()
    b = Bridge(cfg, PulseCard(), lambda: ("127.0.0.1", "127.0.0.1"), radio.port, 0, radio.http_port,
               os.path.join(tmp, "status.json"))
    rig = RigServer(b, "127.0.0.1", 0)
    rig.start()
    b.start()
    dw = None
    try:
        check("sound card opens", wait(lambda: b.card_ok and radio.peer, 10))
        time.sleep(0.5)

        # 1. receive
        rec = subprocess.Popen(["parec", "--device=" + RX_SOURCE, "--rate=8000", "--latency-msec=40", *RAW],
                               stdout=subprocess.PIPE)
        out = []
        t = threading.Thread(target=lambda: out.append(rec.stdout.read()))
        t.start()
        time.sleep(0.7)
        play_from_radio(radio, tone(8000, 8).tobytes())
        time.sleep(0.7)
        rec.terminate()
        t.join()
        s, step = phase_steps(out[0])
        check("receive is continuous", s > 7.9 and step < 5, "%.2f s, largest phase step %.1f deg" % (s, step))

        # 1. transmit
        n = len(radio.frames)
        b.ptt("test", True)
        time.sleep(0.3)
        subprocess.run(["pacat", "--playback", "--device=" + TX_SINK, "--rate=48000", "--latency-msec=60", *RAW],
                       input=tone(48000, 8).tobytes())
        b.ptt("test", False)
        wait(lambda: not b.keyed)
        time.sleep(0.1)
        pcm = b"".join(f[3] for f in radio.frames[n:] if f[1])
        s, step = phase_steps(pcm)
        a = array.array("h", pcm)
        tail = next((i for i, v in enumerate(reversed(a)) if abs(v) > 500), len(a)) / 8
        check("transmit is continuous", s > 7.9 and step < 5, "%.2f s, largest phase step %.1f deg" % (s, step))
        check("the end isn't cut", tail > 60, "%.0f ms of silence before the unkey (the radio buffers 60)" % tail)

        # 2. Direwolf transmits
        with open(os.path.join(tmp, "asound.conf"), "w") as f:
            f.write("</usr/share/alsa/alsa.conf>\n" + open(os.path.join(ROOT, "packaging/60-rfsound.conf")).read())
        with open(os.path.join(tmp, "direwolf.conf"), "w") as f:
            f.write("ADEVICE radiofoundry\nARATE 48000\nCHANNEL 0\nMYCALL N0CALL-1\nMODEM 1200\n"
                    "PTT RIG 2 127.0.0.1:%d\nTXDELAY 30\nAGWPORT 0\nKISSPORT 0\n"
                    "PBEACON delay=0:02 every=30 symbol=\"car\" lat=48^00.00N long=16^00.00E comment=\"rfsound-e2e\"\n"
                    % rig.server_address[1])
        n = len(radio.frames)
        dw = subprocess.Popen(["direwolf", "-t", "0", "-c", os.path.join(tmp, "direwolf.conf")],
                              stdout=open(os.path.join(tmp, "direwolf.log"), "w"), stderr=subprocess.STDOUT,
                              env=dict(os.environ, ALSA_CONFIG_PATH=os.path.join(tmp, "asound.conf")))
        check("Direwolf keys the radio", wait(lambda: b.keyed, 15))
        wait(lambda: not b.keyed, 10)
        time.sleep(0.1)
        sent = b"".join(f[3] for f in radio.frames[n:] if f[1])
        a = array.array("h", sent)
        check("the beacon has audio", max(a, default=0) > 5000,
              "%.2f s, peak %d" % (len(a) / 8000, max(a, default=0)))

        # 3. and receives
        def heard():
            return sum("rfsound-e2e" in ln and ln.startswith("[0.") for ln in
                       open(os.path.join(tmp, "direwolf.log"), errors="replace"))
        before = heard()
        time.sleep(0.5)
        play_from_radio(radio, sent)
        check("Direwolf decodes it", wait(lambda: heard() > before, 5))
        check("no frame was lost", b.rx.lost == b.rx.underruns == b.rx.overflows == 0 and b.card_drops == 0,
              str({k: v for k, v in b.state().items() if k.startswith(("rx_", "tx_", "card"))}))
        if fails:
            print(open(os.path.join(tmp, "direwolf.log"), errors="replace").read())
    finally:
        if dw:
            dw.terminate()
            dw.wait()
        rig.shutdown()
        b.stop()
        radio.close()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
