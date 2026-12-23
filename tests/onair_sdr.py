#!/usr/bin/env python3
"""TRANSMITS on the radio's current channel and measures the signal with an RTL-SDR. Use a dummy load.

  python3 tests/onair_sdr.py [--gain 0.9] [--keep DIR] levels|sstv|packet|clicks ...
  With settings file, for a second radio: -c FILE

Needs numpy, scipy, rtl_sdr, gen_packets and atest (direwolf), and a running rfsound. Audio and PTT take the way an
application's do. levels: deviation, distortion, frequency response. sstv: a 60 s tone and its phase. packet: 20 packets
at 1200 baud, decoded by atest with the demodulator Direwolf uses. clicks: 5 transmissions of silence, and what isn't
silent in them (docs/radio.md, "Clicks")
"""
import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time

import numpy as np
from scipy import signal
from scipy.io import wavfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rfsound import config  # noqa: E402
from rfsound.cli import read_state  # noqa: E402

FS = 240000
OFFSET = 60000          # the carrier's place in the capture, away from the receiver's DC spike
AF = 48000
CFG = config.load()     # -c changes it
LEAD = 0.5              # carrier before the audio


def rig_address():
    return CFG.get("ptt", "rigctl_host"), CFG.getint("ptt", "rigctl_port")


def rig(line):
    with socket.create_connection(rig_address(), 3) as s:
        s.sendall(line.encode() + b"\n")
        return s.recv(256).decode().split()


def transmit(audio, gain, hz, path):
    """Key, play audio (float, 48 kHz), unkey; the capture as audio in Hz of deviation at 48 kHz, with its carrier"""
    secs = len(audio) / AF + 4
    cap = subprocess.Popen(["rtl_sdr", "-f", str(hz - OFFSET), "-s", str(FS), "-g", str(gain), "-n",
                            str(int(secs * FS)), path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    with socket.create_connection(rig_address(), 3) as s:
        s.sendall(b"T 1\n")
        if s.recv(64).strip() != b"RPRT 0":
            raise SystemExit("the radio can't transmit")
        time.sleep(LEAD)
        subprocess.run(["pacat", "--playback", "--device=" + CFG.get("audio", "name") + "_tx", "--raw", "--format=s16le", "--rate=48000",
                        "--channels=1", "--latency-msec=60"],
                       input=(np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
        s.sendall(b"T 0\n")
        s.recv(64)
    cap.wait(secs + 5)
    return demodulate(path)


def demodulate(path):
    """A capture of rtl_sdr as audio in Hz of deviation at 48 kHz, from carrier on to carrier off"""
    raw = np.fromfile(path, np.uint8)
    clipped = np.mean((raw == 0) | (raw == 255))
    iq = (raw.astype(np.float32) - 127.5) / 127.5
    iq = iq[0::2] + 1j * iq[1::2]
    iq *= np.exp(-2j * np.pi * OFFSET * np.arange(len(iq)) / FS)
    wide = signal.fftconvolve(iq, signal.firwin(255, 20000, fs=FS), "same")
    strong = np.abs(wide) > np.percentile(np.abs(wide), 95) / 2
    off = np.median((np.angle(wide[1:] * np.conj(wide[:-1])) * FS / (2 * np.pi))[strong[1:]])
    iq = signal.fftconvolve(iq * np.exp(-2j * np.pi * off * np.arange(len(iq)) / FS),
                            signal.firwin(255, 16000, fs=FS), "same")
    print("  carrier offset %+.0f Hz (the SDR's error included)" % off)
    power = 10 * np.log10(signal.fftconvolve(np.abs(iq) ** 2, np.ones(2400) / 2400, "same") + 1e-12)
    on = np.flatnonzero(power > (np.percentile(power, 95) + np.percentile(power, 2)) / 2)
    floor, level = np.percentile(power, 2), np.percentile(power, 95)
    print("  signal %.0f dBFS, %.0f dB over noise, clipped samples %.3f %%, on air %.2f s"
          % (level, level - floor, 100 * clipped, (on[-1] - on[0]) / FS))
    if level - floor < 15:
        raise SystemExit("too weak to measure: more --gain")
    if clipped > 0.001:
        raise SystemExit("the receiver is overloaded: less --gain, or move its antenna away")
    f = np.angle(iq[1:] * np.conj(iq[:-1])) * FS / (2 * np.pi)
    f = f[on[0] + 2400:on[-1] - 2400]
    return signal.resample_poly(f, 1, FS // AF)


def tone_fit(x, hz):
    """(peak deviation of the tone, SINAD in dB over 300-3400 Hz)"""
    t = np.arange(len(x)) / AF
    x = signal.sosfiltfilt(signal.butter(4, [250, 3400], "band", fs=AF, output="sos"), x)
    n = len(x) // 10
    x, t = x[n:-n], t[n:-n]
    m = np.stack([np.cos(2 * np.pi * hz * t), np.sin(2 * np.pi * hz * t)], 1)
    c = np.linalg.lstsq(m, x, rcond=None)[0]
    rest = x - m @ c
    return np.hypot(*c), 10 * np.log10(np.mean(x ** 2) / np.mean(rest ** 2))


def find_start(x, hz):
    """Where a strong tone starts, in samples"""
    t = np.arange(len(x)) / AF
    e = np.abs(signal.fftconvolve(x * np.exp(-2j * np.pi * hz * t), np.ones(480) / 480, "same"))
    return int(np.flatnonzero(e > 0.5 * np.percentile(e[:AF * 3], 90))[0])


def levels(a, hz, d):
    """a.scale: the loudest tone. The frequency response is taken at a quarter of it, below the limiter"""
    seg = 0.6
    q = a.scale / 4
    plan = [(1000, a.scale)] + [(1000, a.scale * v) for v in (.05, .1, .25, .5, .75, 1.0)] + \
        [(f, q) for f in (400, 700, 1200, 1500, 1900, 2200, 2300, 2700, 3000)]
    t = np.arange(int(seg * AF)) / AF
    x = transmit(np.concatenate([v * np.sin(2 * np.pi * f * t) for f, v in plan]), a.gain, hz, d + "/levels.iq")
    s = find_start(x, 1000)
    for i, (f, v) in enumerate(plan[1:], 1):
        dev, sinad = tone_fit(x[s + int(i * seg * AF):s + int((i + 1) * seg * AF)], f)
        print("  %4d Hz at %5.1f %%: deviation %5.0f Hz, SINAD %4.1f dB" % (f, 100 * v, dev, sinad))


def sstv(a, hz, d):
    secs = 60
    x = transmit(.5 * np.sin(2 * np.pi * 1900 * np.arange(secs * AF) / AF), a.gain, hz, d + "/sstv.iq")
    s = find_start(x, 1900) + AF // 2
    x = x[s:s + (secs - 1) * AF]
    n = AF // 50
    blocks = x[:len(x) // n * n].reshape(-1, n)
    ph = np.unwrap(np.angle((blocks * np.exp(-2j * np.pi * 1900 * np.arange(blocks.size) / AF).reshape(-1, n)).mean(1)))
    k = np.arange(len(ph))
    p = np.polyfit(k, ph, 1)
    rest = np.degrees(ph - np.polyval(p, k))
    print("  %.0f s of tone, frequency error %+.1f ppm (SDR and radio clocks)"
          % (len(ph) / 50, p[0] * 50 / (2 * np.pi) / 1900 * 1e6))
    print("  timing around a straight line: +-%.3f ms, largest step in 20 ms %.3f ms"
          % (np.abs(rest).max() / 360 / 1900 * 1000, np.abs(np.diff(rest)).max() / 360 / 1900 * 1000))


def packet(a, hz, d):
    with open(d + "/packets.txt", "w") as f:
        f.writelines("N0CALL-1>TEST:rfsound packet %02d, the quick brown fox jumps over the lazy dog\n" % i
                     for i in range(1, a.packets + 1))
    out = subprocess.run(["gen_packets", "-r", "48000", "-a", str(a.level), "-o", d + "/tx.wav", d + "/packets.txt"],
                         capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(out.stdout + out.stderr)
    _, w = wavfile.read(d + "/tx.wav")
    want = decoded(d + "/tx.wav")
    x = transmit(w / 32768, a.gain, hz, d + "/packet.iq")
    x = signal.sosfiltfilt(signal.butter(2, 200, "high", fs=AF, output="sos"), x)
    print("  peak deviation (99.5 %%) %.0f Hz" % np.percentile(np.abs(x), 99.5))
    # A receiver's de-emphasis, and without it
    b, c = signal.bilinear([1], [530e-6 / 1, 1], AF)
    for name, y in (("flat (discriminator)", x), ("with de-emphasis", signal.lfilter(b, c, x))):
        p = d + "/rx.wav"
        wavfile.write(p, AF, (y / np.abs(y).max() * 16000).astype(np.int16))
        print("  decoded %-22s %d, from the file itself %d" % (name, decoded(p), want))
    os.replace(d + "/packet.iq", d + "/packet-last.iq")


def clicks(a, hz, d):
    total = 0
    for _ in range(5):
        x = transmit(np.zeros(int(3.5 * AF)), a.gain, hz, d + "/clicks.iq")
        x = np.abs(signal.sosfiltfilt(signal.butter(2, 200, "high", fs=AF, output="sos"), x))
        lead = int(0.15 * AF)                   # the carrier's own start
        loud = lead + np.flatnonzero(x[lead:-lead] > max(2000, 8 * np.median(x)))
        first = loud[np.diff(loud, prepend=-AF) > AF // 100]
        print("  s after the carrier: " + (" ".join("%.3f (%.0f Hz)" % (i / AF + .01, x[i:i + AF // 100].max())
                                                    for i in first) or "none"))
        total += len(first)
    print("  %d clicks in 5 transmissions" % total)


def decoded(path):
    out = subprocess.run(["atest", "-P", "A+", path], capture_output=True, text=True).stdout
    m = re.search(r"(\d+) packets decoded", out)
    return int(m.group(1)) if m else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gain", type=float, default=0.9, help="in dB; 0 is automatic")
    ap.add_argument("--level", type=int, default=50, help="packet audio level in %%")
    ap.add_argument("--packets", type=int, default=20)
    ap.add_argument("--scale", type=float, default=1.0, help="levels: the loudest tone, 1 = full scale")
    ap.add_argument("--keep", help="directory for the captures")
    ap.add_argument("tests", nargs="+", choices=("levels", "sstv", "packet", "clicks"))
    ap.add_argument("-c", "--config", help="the settings file rfsound runs with")
    a = ap.parse_args()
    global CFG
    CFG = config.load(a.config)
    if not read_state(CFG):
        raise SystemExit("rfsound isn't running")
    hz = int(rig("i")[0])
    print("channel %.4f MHz" % (hz / 1e6))
    d = a.keep or tempfile.mkdtemp(prefix="rfsound-onair-")
    os.makedirs(d, exist_ok=True)
    for t in a.tests:
        print(t, flush=True)
        globals()[t](a, hz, d)
    print(json.dumps({k: v for k, v in (read_state(CFG) or {}).items() if k.startswith(("tx_", "card_", "frames_out"))}))


if __name__ == "__main__":
    main()
