"""A simulated radio (USRP over UDP and /status) and a simulated sound card"""
import array
import cmath
import http.server
import json
import math
import queue
import socket
import threading
import time

from rfsound import usrp

HZ = 1900


class FakeRadio:
    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.frames = []
        self.peer = None
        self.state = "idle"
        self.mode = "fm"
        self.seq = 0
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"radio": "MD-9600", "state": outer.state, "rx_hz": 144637500, "tx_hz": 144637500,
                                   "channel": "Test", "mode": "fm", "bw": "25", "rssi_dbm": -83}
                                  if self.path == "/status" else {"mode": outer.mode, "usrp.keyed": 0, "board.rev": "V1-V3"}).encode()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.http_port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(2048)
            except OSError:
                return
            self.peer = addr
            f = usrp.parse(data)
            self.state = "tx" if f[1] else "idle"
            self.frames.append(f)

    def send(self, keyup, pcm=usrp.SILENCE, skip=0):
        self.seq += skip
        self.sock.sendto(usrp.pack(self.seq, keyup, pcm), self.peer)
        self.seq += 1

    def close(self):
        self.sock.close()
        self.http.shutdown()
        self.http.server_close()


class FakeCard:
    """Applications' audio: play(). What they record: recorded"""

    def __init__(self):
        self.q = queue.Queue()
        self.recorded = []
        self.closed = True

    def open(self):
        self.closed = False
        self.due = time.perf_counter()

    def play(self, *frames):
        for f in frames:
            self.q.put(f)

    def read(self):
        self.due += usrp.FRAME_S
        time.sleep(max(0, self.due - time.perf_counter()))
        if self.closed:
            return None
        try:
            return self.q.get_nowait()
        except queue.Empty:
            return usrp.SILENCE

    def write(self, pcm, idle=False):
        self.recorded.append(pcm)
        return True

    def close(self):
        self.closed = True


def wait(cond, timeout=3.0):
    end = time.perf_counter() + timeout
    while time.perf_counter() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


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
    due = time.perf_counter()
    for i in range(0, len(pcm) - len(pcm) % usrp.FRAME_BYTES, usrp.FRAME_BYTES):
        radio.send(True, pcm[i:i + usrp.FRAME_BYTES])
        due += usrp.FRAME_S
        time.sleep(max(0, due - time.perf_counter()))
    radio.send(False)
