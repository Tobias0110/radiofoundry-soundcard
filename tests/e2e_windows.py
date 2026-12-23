#!/usr/bin/env python3
r"""The whole path on Windows with real virtual cables, against a simulated radio. Transmits nothing.

  python tests\e2e_windows.py C:\path\to\direwolf [vox]      the folder of the official Windows release

A tone each way, a packet keyed through Hamlib, Direwolf decodes it from the card.
vox: a beacon of Direwolf itself keys by VOX (its Windows version has no Hamlib). Nothing is received meanwhile, so
that one cable is enough here.
"""
import array
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
from fakes import FakeRadio, phase_steps, play_from_radio, tone, wait  # noqa: E402
from rfsound import audio_winmm, cli, config, usrp, windows  # noqa: E402
from rfsound.bridge import Bridge  # noqa: E402
from rfsound.rigserver import RigServer  # noqa: E402


class Recorder(threading.Thread):
    """An application that records"""

    def __init__(self, name):
        super().__init__(daemon=True)
        self.s = audio_winmm.Stream("In", audio_winmm.devices("In").index(name))
        self.done, self.pcm = False, b""
        while self.s.put():
            pass
        self.s.call("Start", self.s.h)
        self.start()

    def run(self):
        i = 0
        while not self.done:
            x = self.s.headers[i]
            if not x.flags & audio_winmm.WHDR_DONE:
                audio_winmm.kernel32.WaitForSingleObject(self.s.event, 200)
                continue
            self.pcm += audio_winmm.ctypes.string_at(x.data, x.recorded)
            self.s.put()
            i = (i + 1) % len(self.s.headers)

    def stop(self):
        self.done = True
        self.join()
        self.s.close()
        return self.pcm


def breaks(pcm):
    """Where a tone breaks off: (seconds, length in ms)"""
    a = array.array("h", pcm)
    loud = [i for i in range(0, len(a) - 8, 8) if max(map(abs, a[i:i + 8])) > 2000]
    return [(round(x / 8000, 2), (y - x) // 8) for x, y in zip(loud, loud[1:]) if y - x > 8]


class Watch:
    """How punctual the card is"""

    def __init__(self, card):
        self.reset()
        read, write = card.read, card.write
        last = {"read": 0, "write": 0}

        def timed(name, f, *a):
            r = f(*a)
            t = time.perf_counter()
            self.late[name].append(t - last[name])
            last[name] = t
            return r
        card.read = lambda: timed("read", read)

        def w(*a):
            if card._out:
                self.queue.append(card._out.queued())
            return timed("write", write, *a)
        card.write = w

    def reset(self):
        self.late, self.queue = {"read": [], "write": []}, []

    def __str__(self):
        s = " ".join("%s every %.0f..%.0f ms" % (k, min(v) * 1e3, max(v) * 1e3) for k, v in self.late.items() if v)
        s += ", play queue %d..%d" % (min(self.queue), max(self.queue))
        self.reset()
        return s


class Kiss(threading.Thread):
    """What Direwolf decodes. Its log comes too late: it buffers when writing to a file"""

    def __init__(self, port):
        super().__init__(daemon=True)
        self.s = socket.create_connection(("127.0.0.1", port), 5)
        self.data = b""
        self.start()

    def run(self):
        try:
            while True:
                more = self.s.recv(4096)
                if not more:
                    return
                self.data += more
        except OSError:
            pass


def direwolf(dwdir, tmp, card, extra=""):
    conf = os.path.join(tmp, "direwolf.conf")
    with open(conf, "w") as f:
        f.write('ADEVICE "%s" "%s"\nARATE 48000\nCHANNEL 0\nMYCALL N0CALL-1\nMODEM 1200\nTXDELAY 30\nAGWPORT 0\n'
                "KISSPORT 18001\n%s" % (card.names["input"], card.names["output"], extra))
    return subprocess.Popen([os.path.join(dwdir, "direwolf.exe"), "-t", "0", "-c", conf], cwd=dwdir,
                            stdout=open(os.path.join(tmp, "direwolf.log"), "w"), stderr=subprocess.STDOUT)


def main(dwdir, vox=False):
    fails = []

    def check(name, ok, detail=""):
        print("%-6s %s  %s" % ("ok" if ok else "FAILED", name, detail), flush=True)
        if not ok:
            fails.append(name)

    windows.realtime()
    print("playback:", audio_winmm.devices("Out"), "\nrecording:", audio_winmm.devices("In"), flush=True)
    tmp = tempfile.mkdtemp(prefix="rfsound-e2e-")
    log = os.path.join(tmp, "direwolf.log")
    cfg = config.load(os.devnull)
    os.environ["LOCALAPPDATA"] = tmp            # for the state file
    cfg["ptt"]["vox"] = "yes"                   # off by itself with one cable
    radio = FakeRadio()
    card = audio_winmm.CableCard()
    if vox:
        type(card).shared = property(lambda self: False, lambda self, v: None)
    watch = Watch(card)
    b = Bridge(cfg, card, lambda: ("127.0.0.1", "127.0.0.1"), radio.port, 0, radio.http_port,
               config.state_path())
    rig = RigServer(b, "127.0.0.1", 0)
    rig.start()
    b.start()
    dw = None
    try:
        check("sound card opens", wait(lambda: b.card_ok and radio.peer, 15), str(card.names))
        if fails:
            return 1
        print("cables:", "one" if card.shared else "two", flush=True)
        rates = [(name, audio_winmm.sample_rate(d, e)) for d, name, e in card._ends]
        check("sample rates are found", rates and all(r in (44100, 48000, 88200, 96000, 192000) for _, r in rates), str(rates))
        time.sleep(1)
        print("  idle:", watch)

        if vox:
            n = len(radio.frames)
            dw = direwolf(dwdir, tmp, card, 'PBEACON delay=0:03 every=30 symbol="car" lat=48^00.00N long=16^00.00E '
                                            'comment="rfsound-vox"\n')
            check("Direwolf keys the radio by VOX", wait(lambda: b.keyed, 20))
            check("and lets it go", wait(lambda: not b.keyed, 10))
            time.sleep(0.1)
            wav = os.path.join(tmp, "sent.wav")
            with wave.open(wav, "wb") as f:
                f.setparams((1, 2, 8000, 0, "NONE", ""))
                f.writeframes(b"".join(x[3] for x in radio.frames[n:] if x[1]))
            r = subprocess.run([os.path.join(dwdir, "atest.exe"), "-P", "A+", wav], capture_output=True, text=True,
                               errors="replace")
            check("the beacon decodes", "rfsound-vox" in r.stdout, "" if "rfsound-vox" in r.stdout else r.stdout)
            return 1 if fails else 0

        r = Recorder(card.names["input"])
        time.sleep(0.7)
        play_from_radio(radio, tone(8000, 8).tobytes())
        time.sleep(0.7)
        pcm = r.stop()
        s, step = phase_steps(pcm)
        check("receive is continuous", s > 7.9 and step < 5, "%.2f s, step %.1f deg, peak %d of 12000"
              % (s, step, max(array.array("h", pcm), default=0)))
        print("  breaks:", breaks(pcm), watch)

        def transmit(pcm, rate):
            n = len(radio.frames)
            with socket.create_connection(rig.server_address) as c:
                c.sendall(b"T 1\n")
                assert c.recv(64) == b"RPRT 0\n"
                time.sleep(0.3)
                audio_winmm.play(pcm, rate, card.names["output"])
                c.sendall(b"T 0\n")
                c.recv(64)
            wait(lambda: not b.keyed)
            time.sleep(0.1)
            return b"".join(f[3] for f in radio.frames[n:] if f[1])

        pcm = transmit(tone(48000, 8).tobytes(), 48000)
        s, step = phase_steps(pcm)
        print("  breaks:", breaks(pcm), watch)
        a = array.array("h", pcm)
        tail = next((i for i, v in enumerate(reversed(a)) if abs(v) > 500), len(a)) / 8
        check("transmit is continuous", s > 7.9 and step < 5, "%.2f s, step %.1f deg, peak %d" % (s, step, max(a, default=0)))
        check("the end isn't cut", tail > 60, "%.0f ms of silence before the unkey" % tail)

        n = len(radio.frames)
        cfg["ptt"]["rigctl_port"] = str(rig.server_address[1])
        r = cli.cmd_tone(cfg, 1000, 1)
        wait(lambda: not b.keyed)
        check("rfsound tone", r == 0 and max(array.array("h", b"".join(f[3] for f in radio.frames[n:]))) > 10000)

        # a packet through Hamlib PTT, then back to Direwolf
        txt, wav = os.path.join(tmp, "p.txt"), os.path.join(tmp, "p.wav")
        with open(txt, "w") as f:
            f.write("N0CALL-1>TEST:rfsound-hamlib\n")
        subprocess.run([os.path.join(dwdir, "gen_packets.exe"), "-r", "48000", "-o", wav, txt], check=True,
                       stdout=subprocess.DEVNULL)
        with wave.open(wav) as f:
            sent = transmit(f.readframes(f.getnframes()), 48000)
        dw = direwolf(dwdir, tmp, card)
        time.sleep(4)
        kiss = Kiss(18001)

        def heard(what):
            return what.encode() in kiss.data
        play_from_radio(radio, sent)
        check("Direwolf decodes the packet", wait(lambda: heard("rfsound-hamlib"), 5))
        check("no frame was lost", b.rx.lost == b.rx.underruns == b.rx.overflows == 0 and b.card_drops == 0,
              str({k: v for k, v in b.state().items() if k.startswith(("rx_", "tx_", "card"))}))
        if fails:
            print(open(log, errors="replace").read())
    finally:
        if dw:
            dw.terminate()
            dw.wait()
        rig.shutdown()
        b.stop()
        radio.close()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], "vox" in sys.argv[2:]))
