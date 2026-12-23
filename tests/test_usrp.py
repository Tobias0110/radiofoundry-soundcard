import struct

from rfsound import usrp
from rfsound.usrp import FRAME_BYTES, SILENCE, RxBuffer


def frame(n):
    return struct.pack("<160h", *([n] * 160))


def drain(b):
    out = [b.pop()]
    while b.active:
        out.append(b.pop())
    return b"".join(out)


def test_frame_layout():
    f = usrp.pack(0x01020304, True, frame(258))
    assert len(f) == 352
    assert f[:16] == b"USRP\x01\x02\x03\x04\0\0\0\0\0\0\0\x01"
    assert f[32:34] == b"\x02\x01"              # samples are little endian
    assert usrp.parse(f) == (0x01020304, True, 0, frame(258))


def test_not_usrp():
    assert usrp.parse(b"") is None
    assert usrp.parse(b"XXXX" + bytes(348)) is None


def test_audio_is_unchanged():
    b = RxBuffer()
    for i in range(1, 11):
        b.push(i, True, frame(i))
    b.push(11, False, SILENCE)
    out = drain(b)
    assert out.startswith(b"".join(frame(i) for i in range(1, 11)))
    assert not any(out[10 * FRAME_BYTES:])


def test_waits_for_the_prime_level():
    b = RxBuffer(prime_ms=60)
    b.push(1, True, frame(1))
    b.push(2, True, frame(2))
    assert b.pop() == SILENCE and not b.active
    b.push(3, True, frame(3))
    assert b.pop() == frame(1) and b.active


def test_short_reception_is_played():
    b = RxBuffer()
    b.push(1, True, frame(1))
    b.push(2, False, SILENCE)
    assert b.pop() == frame(1)


def test_a_lost_frame_keeps_the_timing():
    b = RxBuffer()
    for i in (1, 2, 4, 5):
        b.push(i, True, frame(i))
    assert [b.pop() for _ in range(5)] == [frame(1), frame(2), SILENCE, frame(4), frame(5)]
    assert b.lost == 1


def test_late_and_repeated_frames_are_dropped():
    b = RxBuffer()
    for i in (1, 2, 3, 2, 3, 4):
        b.push(i, True, frame(i))
    assert [b.pop() for _ in range(4)] == [frame(i) for i in (1, 2, 3, 4)]


def run_with_clock(ppm, minutes):
    """The radio's clock off by ppm; returns the buffer"""
    b = RxBuffer()
    sent, seq = 0, 0
    for tick in range(int(minutes * 3000)):
        while sent <= tick * (1 + ppm / 1e6):
            b.push(seq, True, frame(1))
            seq += 1
            sent += 1
        b.pop()
    return b


def test_clock_difference():
    for ppm in (-200, 200):
        b = run_with_clock(ppm, 30)
        assert b.underruns == 0 and b.overflows == 0
        assert b.slips > 0


def test_two_minutes_without_a_slip():
    """An SSTV picture passes bit for bit at a usual crystal error"""
    for ppm in (-50, 50):
        b = run_with_clock(ppm, 2)
        assert b.slips == 0 and b.underruns == 0
