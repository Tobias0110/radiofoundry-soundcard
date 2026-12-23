"""The USRP voice-over-UDP framing, and the receive buffer that turns frames into a steady stream.

A frame is a 32-byte header of big endian words ("USRP", sequence, memory, keyup, talkgroup, type, mpxid, reserved) and
160 samples of 8 kHz 16-bit little endian PCM: 20 ms.
"""
import struct
import threading

RATE = 8000
FRAME_SAMPLES = 160
FRAME_BYTES = 2 * FRAME_SAMPLES
FRAME_S = FRAME_SAMPLES / RATE
SILENCE = bytes(FRAME_BYTES)

RADIO_PORT = 34001      # the radio listens here
HOST_PORT = 32001       # and sends here

TYPE_VOICE = 0
TYPE_ADPCM = 5

_HEADER = struct.Struct(">4sIIIIIII")


def pack(seq, keyup, pcm=SILENCE):
    if len(pcm) != FRAME_BYTES:
        raise ValueError("a voice frame is %d bytes, not %d" % (FRAME_BYTES, len(pcm)))
    return _HEADER.pack(b"USRP", seq & 0xFFFFFFFF, 0, int(bool(keyup)), 0, TYPE_VOICE, 0, 0) + pcm


def parse(data):
    """(seq, keyup, type, payload), or None if it isn't a USRP frame"""
    if len(data) < _HEADER.size or data[:4] != b"USRP":
        return None
    _, seq, _, keyup, _, typ, _, _ = _HEADER.unpack_from(data)
    return seq, bool(keyup), typ, data[_HEADER.size:]


class RxBuffer:
    """Received frames in, one 20 ms block out per call of pop(), silence while the squelch is closed.

    The samples pass unchanged. Lost frames are replaced by silence of the same length, because modes such as SSTV
    depend on the timing. The radio's clock and the computer's differ by some ppm: over a long reception the fill
    creeps, and single samples are then dropped or repeated.
    """

    WINDOW = 250        # blocks (5 s) over which the lowest fill is taken

    def __init__(self, prime_ms=80, max_ms=600):
        self._prime = max(3 * FRAME_BYTES, int(prime_ms * RATE / 1000) * 2)
        self._max = max(int(max_ms * RATE / 1000) * 2, 2 * self._prime)
        self._lock = threading.Lock()
        self._buf = bytearray()
        self._seq = None
        self._receiving = False         # the radio's squelch is open
        self._playing = False
        self._window_restart()
        self.lost = self.underruns = self.slips = self.overflows = 0

    def _window_restart(self):
        self._low = None
        self._blocks = 0

    @property
    def active(self):
        """Audio is being played out: the squelch state that matches what applications hear"""
        return self._playing

    @property
    def receiving(self):
        return self._receiving

    def push(self, seq, keyup, pcm):
        with self._lock:
            if not keyup:
                self._receiving = False
                self._seq = None
                return
            if not self._receiving:
                self._receiving = True
                self._seq = None
            if self._seq is not None:
                gap = (seq - self._seq) & 0xFFFFFFFF
                if gap >= 0xFFFFFFE0:
                    return              # late or repeated
                if 0 < gap <= 25:
                    self.lost += gap
                    self._buf += SILENCE * gap
            self._seq = (seq + 1) & 0xFFFFFFFF
            self._buf += pcm
            if len(self._buf) > self._max:
                self.overflows += 1
                del self._buf[:len(self._buf) - self._prime]

    def end(self):
        """The link went quiet without a closing frame"""
        with self._lock:
            self._receiving = False
            self._seq = None

    def pop(self):
        with self._lock:
            fill = len(self._buf)
            if not self._playing:
                if fill == 0 or (self._receiving and fill < self._prime):
                    return SILENCE
                self._playing = True
                self._window_restart()
            if fill < FRAME_BYTES:
                out = bytes(self._buf) + bytes(FRAME_BYTES - fill)
                self._buf.clear()
                if self._receiving:
                    self.underruns += 1
                self._playing = False
                return out
            take = FRAME_BYTES
            if self._receiving:
                take = self._slip(fill)
            out = bytes(self._buf[:min(take, FRAME_BYTES)])
            del self._buf[:take]
            if take < FRAME_BYTES:
                out += out[-2:]
            return out

    def _slip(self, fill):
        self._low = fill if self._low is None else min(self._low, fill)
        self._blocks += 1
        if self._blocks < self.WINDOW:
            return FRAME_BYTES
        low = self._low
        self._window_restart()
        # The middle is where a stream without jitter starts: the prime level
        if low > self._prime + FRAME_BYTES and fill >= FRAME_BYTES + 2:
            self.slips += 1
            self._blocks = self.WINDOW - 10     # look again soon: a slip moves the fill by one sample only
            return FRAME_BYTES + 2
        # Frames come whole, so the fill falls by a frame at a time: keep one in hand beside the one being played
        if low < 2 * FRAME_BYTES + 2 * 20:
            self.slips += 1
            self._blocks = self.WINDOW - 10
            return FRAME_BYTES - 2
        return FRAME_BYTES
