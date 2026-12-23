"""A simulated radio (USRP over UDP and /status) and a simulated sound card"""
import http.server
import json
import queue
import socket
import threading
import time

from rfsound import usrp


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
        self.due = time.monotonic()

    def play(self, *frames):
        for f in frames:
            self.q.put(f)

    def read(self):
        self.due += usrp.FRAME_S
        time.sleep(max(0, self.due - time.monotonic()))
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
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False
