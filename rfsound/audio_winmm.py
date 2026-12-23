"""The virtual sound card on Windows: virtual audio cables that the user has installed, through the WinMM API.

Applications play to a cable's input and we record its output; for received audio the other way round. With two cables
each direction has its own. With one (plain VB-CABLE) both share it, which works because the radio is half duplex:
what we capture while not transmitting, our own received audio, is thrown away. VOX can't work then.
"""
import ctypes
import logging
import struct
import threading
import winreg
from ctypes import wintypes as w

from .usrp import FRAME_BYTES, RATE, SILENCE

log = logging.getLogger("rfsound")

# In the order "auto" takes them: the first for transmit, the second for receive
CABLES = ("CABLE", "Hi-Fi Cable", "CABLE-A", "CABLE-B", "CABLE-C", "CABLE-D")
# Their drivers. Windows also shows a cable as "Speakers (VB-Audio Virtual Cable)", depending on how it was installed
DRIVERS = {"cable": "vb-audio virtual cable", "hi-fi cable": "vb-audio hi-fi cable", "cable-a": "vb-audio cable a",
           "cable-b": "vb-audio cable b", "cable-c": "vb-audio cable c", "cable-d": "vb-audio cable d"}
HELP = "no virtual audio cable found: install VB-CABLE from https://vb-audio.com/Cable/ and restart Windows"

BUFFERS = 16
PLAY_MAX = 12                       # 240 ms: more would only add delay
IDLE_MAX = 7
START = 5                           # silence in front when the player has run empty
DEAD = 3                            # seconds without captured audio

DWORD_PTR = ctypes.c_size_t
CALLBACK_EVENT = 0x50000
WHDR_DONE, WHDR_INQUEUE = 1, 0x10
MAPPER = 0xFFFFFFFF
DRVM_MAPPER_PREFERRED_GET = 0x2015
DRV_QUERYFUNCTIONINSTANCEID, DRV_QUERYFUNCTIONINSTANCEIDSIZE = 0x811, 0x812
ENDPOINTS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio"
DEVICE_FORMAT = "{f19f064d-082c-4e27-bc73-6882a1bb8e4c},0"      # PKEY_AudioEngine_DeviceFormat
HIFI_RATE = 48000                   # HiFi-CABLE clicks when one of its ends, or both, have 44100 Hz
WAIT_OBJECT_0 = 0


class AudioError(Exception):
    pass


class Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", w.WORD), ("channels", w.WORD), ("rate", w.DWORD), ("bytes_s", w.DWORD), ("align", w.WORD),
                ("bits", w.WORD), ("extra", w.WORD)]


class Header(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("length", w.DWORD), ("recorded", w.DWORD), ("user", DWORD_PTR),
                ("flags", w.DWORD), ("loops", w.DWORD), ("next", ctypes.c_void_p), ("reserved", DWORD_PTR)]


class Caps(ctypes.Structure):
    """WAVEOUTCAPSW; WAVEINCAPSW is its beginning"""
    _pack_ = 1
    _fields_ = [("mid", w.WORD), ("pid", w.WORD), ("version", w.DWORD), ("name", w.WCHAR * 32), ("formats", w.DWORD),
                ("channels", w.WORD), ("reserved", w.WORD), ("support", w.DWORD)]


CAPS_IN = ctypes.sizeof(Caps) - 4

winmm = ctypes.WinDLL("winmm")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
for _d in ("In", "Out"):
    _f = getattr(winmm, "wave%sGetDevCapsW" % _d)
    _f.argtypes = [DWORD_PTR, ctypes.c_void_p, w.UINT]
    _f = getattr(winmm, "wave%sOpen" % _d)
    _f.argtypes = [ctypes.POINTER(ctypes.c_void_p), w.UINT, ctypes.POINTER(Format), DWORD_PTR, DWORD_PTR, w.DWORD]
    for _n in ("PrepareHeader", "UnprepareHeader", "Write" if _d == "Out" else "AddBuffer"):
        _f = getattr(winmm, "wave" + _d + _n)
        _f.argtypes = [ctypes.c_void_p, ctypes.POINTER(Header), w.UINT]
    for _n in ("Reset", "Close"):
        getattr(winmm, "wave" + _d + _n).argtypes = [ctypes.c_void_p]
winmm.waveInStart.argtypes = [ctypes.c_void_p]
winmm.waveOutMessage.argtypes = winmm.waveInMessage.argtypes = [ctypes.c_void_p, w.UINT, DWORD_PTR, DWORD_PTR]
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR]
kernel32.CreateEventW.restype = w.HANDLE
kernel32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
kernel32.WaitForSingleObject.restype = w.DWORD
kernel32.SetEvent.argtypes = kernel32.CloseHandle.argtypes = [w.HANDLE]


def _check(code, what):
    if code:
        raise AudioError("%s: WinMM error %d" % (what, code))


def devices(direction):
    """Names of the "In" (recording) or "Out" (playback) devices, by number. Windows cuts them to 31 characters"""
    out = []
    for i in range(getattr(winmm, "wave%sGetNumDevs" % direction)()):
        c = Caps()
        size = ctypes.sizeof(Caps) if direction == "Out" else CAPS_IN
        failed = getattr(winmm, "wave%sGetDevCapsW" % direction)(i, ctypes.byref(c), size)
        out.append("" if failed else c.name)
    return out


def _match(names, cable, side):
    names, cable = [n.lower() for n in names], cable.lower()
    for start in (cable + " " + side, cable + " ("):    # some cables have the same name on both sides
        for i, n in enumerate(names):
            if n.startswith(start):
                return i
    for i, n in enumerate(names):
        driver = n.partition("(")[2].rstrip(")")        # possibly cut short
        if len(driver) >= 12 and DRIVERS.get(cable, "").startswith(driver) and "16 ch" not in n and "16ch" not in n:
            return i
    return None


def find_cable(cable, outs, ins):
    """(number to play to, number to record from) or None"""
    a, b = _match(outs, cable, "input"), _match(ins, cable, "output")
    return None if a is None or b is None else (a, b)


def choose(outs, ins, tx="auto", rx="auto"):
    """The cables for transmit and receive: ((play, record), (play, record))"""
    found = [c for c in CABLES if find_cable(c, outs, ins)]
    if tx.lower() == "auto":
        tx = next((c for c in found if c.lower() != rx.lower()), rx if rx.lower() != "auto" else None)
    if tx is None:
        raise AudioError(HELP)
    if rx.lower() == "auto":
        rx = next((c for c in found if c.lower() != tx.lower()), tx)
    pair = []
    for c in (tx, rx):
        f = find_cable(c, outs, ins)
        if f is None:
            raise AudioError("no virtual audio cable named %r" % c)
        pair.append(f)
    return tuple(pair)


def _default_output():
    dev, flags = w.DWORD(MAPPER), w.DWORD()
    winmm.waveOutMessage(ctypes.c_void_p(MAPPER), DRVM_MAPPER_PREFERRED_GET,
                         ctypes.addressof(dev), ctypes.addressof(flags))
    return dev.value


def endpoint(direction, device):
    """Windows' id of a device, "{0.0.0.00000000}.{guid}", "" if it doesn't tell"""
    ask = getattr(winmm, "wave%sMessage" % direction)
    size = w.ULONG()
    if ask(device, DRV_QUERYFUNCTIONINSTANCEIDSIZE, ctypes.addressof(size), 0) or not size.value:
        return ""
    name = ctypes.create_unicode_buffer(size.value // 2 + 1)
    return "" if ask(device, DRV_QUERYFUNCTIONINSTANCEID, ctypes.addressof(name), size.value) else name.value


def sample_rate(direction, endpoint_id):
    """The Default Format's rate in Windows' sound settings, None if unknown"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"%s\%s\%s\Properties" % (
                ENDPOINTS, "Render" if direction == "Out" else "Capture", endpoint_id.rpartition(".")[2])) as k:
            blob = winreg.QueryValueEx(k, DEVICE_FORMAT)[0]
        return struct.unpack_from("<I", blob, 16)[0]        # 12 bytes of header, then WAVEFORMATEX
    except (OSError, TypeError, struct.error):
        return None


def is_hifi(name):
    name = name.lower()
    return name.startswith("hi-fi cable") or "(vb-audio hi" in name


def rate_warning(ends):
    """ends: (name, rate) of the devices in use"""
    wrong = ["%s is at %d Hz" % (name.partition(" (")[0], rate) for name, rate in ends
             if is_hifi(name) and rate not in (None, HIFI_RATE)]
    if not wrong:
        return None
    return ("%s: received sound may click. Set both ends of Hi-Fi Cable to %d Hz (Windows+R, mmsys.cpl, Advanced)"
            % (", ".join(wrong), HIFI_RATE))


class Stream:
    """An open device with its buffers. The caller locks"""

    def __init__(self, direction, device, rate=RATE, block=FRAME_BYTES, count=BUFFERS):
        self.d, self.block = direction, block
        self.event = kernel32.CreateEventW(None, False, False, None)
        self.h = ctypes.c_void_p()
        self.next = 0
        fmt = Format(1, 1, rate, rate * 2, 2, 16, 0)
        code = self.call("Open", ctypes.byref(self.h), device, ctypes.byref(fmt), self.event, 0, CALLBACK_EVENT, raw=True)
        if code:
            kernel32.CloseHandle(self.event)
            hint = ". Allow desktop apps to use the microphone in Windows' privacy settings" if direction == "In" else ""
            raise AudioError("can't open the audio cable (WinMM error %d)%s" % (code, hint))
        self.memory = [ctypes.create_string_buffer(block) for _ in range(count)]
        self.headers = [Header(ctypes.addressof(m), block) for m in self.memory]
        for x in self.headers:
            self.call("PrepareHeader", self.h, ctypes.byref(x), ctypes.sizeof(Header))

    def call(self, name, *args, raw=False):
        code = getattr(winmm, "wave%s%s" % (self.d, name))(*args)
        if not raw:
            _check(code, "wave" + self.d + name)
        return code

    def queued(self):
        return sum(bool(x.flags & WHDR_INQUEUE) for x in self.headers)

    def put(self, pcm=None):
        """Hand the next buffer to Windows: pcm to play, or room to record into"""
        x = self.headers[self.next]
        if x.flags & WHDR_INQUEUE:
            return False
        if pcm is not None:
            ctypes.memmove(x.data, pcm, len(pcm))
            x.length = len(pcm)
        self.call("Write" if self.d == "Out" else "AddBuffer", self.h, ctypes.byref(x), ctypes.sizeof(Header))
        self.next = (self.next + 1) % len(self.headers)
        return True

    def close(self):
        self.call("Reset", self.h, raw=True)
        for x in self.headers:
            self.call("UnprepareHeader", self.h, ctypes.byref(x), ctypes.sizeof(Header), raw=True)
        self.call("Close", self.h, raw=True)
        kernel32.CloseHandle(self.event)


class CableCard:
    delay = 0.15                        # from "played", as Windows tells the application, until we have recorded it
    cushion = 7                         # captured frames kept: Windows is less punctual than Linux

    def __init__(self, tx="auto", rx="auto"):
        self.want = tx, rx
        self.shared = False                 # one cable for both directions
        self.names = {}                     # what applications choose
        self._ends = []                     # (direction, name, endpoint) of all devices in use
        self._in = self._out = None
        self._closing = self._warned = False
        self._in_lock, self._out_lock = threading.Lock(), threading.Lock()
        self._pending = b""

    def open(self):
        outs, ins = devices("Out"), devices("In")
        (tx_play, tx_rec), (rx_play, rx_rec) = choose(outs, ins, *self.want)
        self.shared = tx_play == rx_play
        self.names = {"output": outs[tx_play], "input": ins[rx_rec]}
        if _default_output() == tx_play and not self._warned:
            self._warned = True
            log.warning("%s is Windows' default output: system sounds go to the radio too. Choose your speakers as "
                        "the default in Windows' sound settings", outs[tx_play])
        self._ends = [(d, names[i], endpoint(d, i)) for d, names, used in
                      (("Out", outs, {tx_play, rx_play}), ("In", ins, {tx_rec, rx_rec})) for i in sorted(used)]
        self._closing = False
        with self._out_lock:
            self._out = Stream("Out", rx_play)
        with self._in_lock:
            self._in = Stream("In", tx_rec)
            while self._in.put():
                pass
            self._read = 0
            self._in.call("Start", self._in.h)

    def warning(self):
        """What is wrong with the cables' settings now, or None"""
        return rate_warning([(name, sample_rate(d, e)) for d, name, e in self._ends if is_hifi(name)])

    def read(self):
        """20 ms of what applications play; blocks. None once the stream has ended"""
        with self._in_lock:
            s = self._in
            quiet = 0
            while s is not None and not self._closing:
                x = s.headers[self._read]
                if x.flags & WHDR_DONE:
                    pcm = ctypes.string_at(x.data, x.recorded)
                    self._read = (self._read + 1) % len(s.headers)
                    try:
                        s.put()
                    except AudioError as e:
                        log.debug("%s", e)
                        return None
                    self._pending += pcm
                    if len(self._pending) < FRAME_BYTES:
                        continue
                    pcm, self._pending = self._pending[:FRAME_BYTES], self._pending[FRAME_BYTES:]
                    return pcm
                if kernel32.WaitForSingleObject(s.event, 1000) != WAIT_OBJECT_0:
                    quiet += 1
                    if quiet >= DEAD:
                        return None                 # the cable or Windows' audio service has gone
        return None

    def write(self, pcm, idle=False):
        """20 ms for the applications to record; idle: only silence between receptions. False if it was dropped"""
        with self._out_lock:
            if self._out is None:
                return False
            try:
                n = self._out.queued()
                if idle and n > IDLE_MAX:
                    return True                     # catch up now, so that a reception finds room
                if n > PLAY_MAX:
                    return False
                if n == 0:
                    for _ in range(START):
                        self._out.put(SILENCE)
                return self._out.put(pcm)
            except AudioError as e:
                log.debug("%s", e)
                return False

    def close(self):
        self._closing = True
        s = self._in
        if s is not None:
            kernel32.SetEvent(s.event)
        with self._in_lock:
            if self._in is not None:
                self._in.close()
            self._in, self._pending = None, b""
        with self._out_lock:
            if self._out is not None:
                self._out.close()
            self._out = None


def play(pcm, rate, name):
    """Play as an application would; returns when it has been played"""
    s = Stream("Out", devices("Out").index(name), rate, rate // 10 * 2, 6)
    try:
        for i in range(0, len(pcm), s.block):
            while not s.put(pcm[i:i + s.block]):
                kernel32.WaitForSingleObject(s.event, 1000)
        while s.queued():
            kernel32.WaitForSingleObject(s.event, 1000)
    finally:
        s.close()
