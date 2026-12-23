import os
import shutil
import socket
import struct
import subprocess
import time

import pytest

from fakes import FakeCard, FakeRadio, wait
from rfsound import bridge as bridge_mod
from rfsound import config, radio, usrp
from rfsound.rigserver import RigServer, Session


def frame(n):
    return struct.pack("<160h", *([n] * 160))


class Rig:
    def __init__(self, tmp_path, **settings):
        self.cfg = config.load(os.devnull)
        for k, v in settings.items():
            self.cfg["audio" if k == "tx_gain_db" else "ptt"][k] = str(v)
        self.radio, self.card = FakeRadio(), FakeCard()
        self.link = ("127.0.0.1", "127.0.0.1")
        self.b = bridge_mod.Bridge(self.cfg, self.card, lambda: self.link, self.radio.port, 0, self.radio.http_port,
                                   str(tmp_path / "state" / "status.json"))
        self.b.start()
        assert wait(lambda: self.radio.peer and self.b.card_ok and self.b.radio)

    def keyed_frames(self):
        return [f for f in self.radio.frames if f[1]]

    def close(self):
        self.b.stop()
        self.radio.close()


@pytest.fixture
def make(tmp_path):
    rigs = []

    def f(**settings):
        rigs.append(Rig(tmp_path, **settings))
        return rigs[-1]
    yield f
    for r in rigs:
        r.close()


def test_connecting_never_keys(make):
    r = make()
    time.sleep(0.3)
    assert r.radio.frames and not r.keyed_frames()


def test_receive(make):
    r = make()
    for i in range(1, 21):
        r.radio.send(True, frame(i))
        time.sleep(0.02)
    assert r.b.squelch_open
    r.radio.send(False)
    assert wait(lambda: not r.b.squelch_open)
    got = [f for f in r.card.recorded if any(f)]
    assert got == [frame(i) for i in range(1, 21)]


def test_transmit_sends_the_applications_audio(make):
    r = make(tail_ms=100)
    assert r.b.ptt("app", True)
    r.card.play(*[frame(1000)] * 10)
    time.sleep(0.4)
    r.b.ptt("app", False)
    assert wait(lambda: not r.b.keyed)
    assert wait(lambda: not r.radio.frames[-1][1])
    loud = [f for f in r.keyed_frames() if any(f[3])]
    assert len(loud) == 10
    want = round(1000 * radio.NOMINAL_PEAK["MD-9600"] / 32767)
    assert struct.unpack_from("<h", loud[0][3])[0] == want
    seqs = [f[0] for f in r.radio.frames]
    assert seqs == list(range(seqs[0], seqs[0] + len(seqs)))


def test_two_clients_hold_ptt(make):
    r = make(tail_ms=0)
    r.b.ptt("a", True)
    r.b.ptt("b", True)
    r.b.ptt("a", False)
    time.sleep(0.1)
    assert r.b.keyed
    r.b.ptt("b", False)
    assert wait(lambda: not r.b.keyed)


def test_timeout_locks_out_until_release(make):
    r = make(timeout_s=0.3)
    r.b.ptt("app", True)
    assert wait(lambda: not r.b.keyed)
    assert not r.b.ptt("app", True)
    r.b.ptt("app", False)
    assert r.b.ptt("app", True)


def test_unplugging_ends_the_transmission(make):
    r = make()
    r.b.ptt("app", True)
    time.sleep(0.1)
    r.link = None
    assert wait(lambda: r.b.link is None)
    assert not r.b.keyed and not r.b.ptt("app", True)
    r.link = ("127.0.0.1", "127.0.0.1")
    assert wait(lambda: r.b.link is not None, 5)
    time.sleep(0.2)
    assert not r.radio.frames[-1][1]


def test_vox_is_off_by_default(make):
    r = make()
    r.card.play(*[frame(8000)] * 10)
    time.sleep(0.4)
    assert not r.keyed_frames()


def test_vox(make):
    r = make(vox="yes", vox_hang_ms=100, tail_ms=0)
    r.card.play(*[frame(8000)] * 10)
    assert wait(lambda: r.b.keyed)
    assert wait(lambda: not r.b.keyed)
    assert len([f for f in r.keyed_frames() if any(f[3])]) == 10


def test_ptt_ends_with_the_connection(make):
    r = make(tail_ms=0)
    s = RigServer(r.b, "127.0.0.1", 0)
    s.start()
    c = socket.create_connection(s.server_address)
    c.sendall(b"T 1\n")
    assert c.recv(64) == b"RPRT 0\n"
    assert r.b.keyed
    c.close()
    assert wait(lambda: not r.b.keyed)
    s.shutdown()
    s.server_close()


def test_rig_commands(make):
    r = make()
    s = Session(r.b, "t", 1)                    # port 1: a radio without rigctld
    assert s.handle("f\n") == "144637500\n"
    assert s.handle("\\get_freq") == "144637500\n"
    assert s.handle("f VFOA") == "144637500\n"
    assert s.handle("+\\get_freq") == "get_freq: \n144637500\nRPRT 0\n"
    assert s.handle("m") == "FM\n25000\n"
    assert s.handle("l STRENGTH") == "10\n"
    assert s.handle("T 7") == "RPRT -1\n"
    assert s.handle("T") == "RPRT -1\n"
    assert s.handle("F 145500000") == "RPRT -11\n"
    assert s.handle("F x") == "RPRT -1\n"
    assert s.handle("M USB 0") == "RPRT -1\n"
    assert s.handle("\\nonsense") == "RPRT -4\n"
    assert s.handle("?") == "RPRT -4\n"
    assert s.handle("") == ""
    assert s.handle("q") is None


@pytest.mark.skipif(not shutil.which("rigctl"), reason="needs libhamlib-utils")
def test_with_hamlib(make):
    r = make(tail_ms=100)
    s = RigServer(r.b, "127.0.0.1", 0)
    s.start()
    cmd = ["rigctl", "-m", "2", "-r", "127.0.0.1:%d" % s.server_address[1]]
    out = subprocess.run(cmd + ["f", "m", "t", "T", "1", "t", "T", "0", "t"], capture_output=True, text=True,
                         timeout=20)
    assert out.stdout.split() == ["144637500", "FM", "25000", "0", "1", "0"], out
    assert wait(r.keyed_frames)
    s.shutdown()
    s.server_close()


def test_radio_address():
    assert radio.radio_from_host("13.152.116.66") == "12.152.116.66"
    assert radio.radio_from_host("192.168.1.2") is None
    assert radio.radio_from_host(None) is None


def test_usb_adapter_is_found_by_its_id(tmp_path):
    for name, ids in (("eth0", ("0bda", "8153")), ("enx1", ("1fc9", "0096"))):
        usb = tmp_path / "devices" / name
        (usb / "1.0").mkdir(parents=True)
        (usb / "idVendor").write_text(ids[0] + "\n")
        (usb / "idProduct").write_text(ids[1] + "\n")
        (tmp_path / "net" / name).mkdir(parents=True)
        (tmp_path / "net" / name / "device").symlink_to(usb / "1.0")
    (tmp_path / "net" / "lo").mkdir()
    assert radio.usb_adapters(str(tmp_path / "net")) == ["enx1"]


def test_unknown_setting(tmp_path):
    p = tmp_path / "c"
    p.write_text("[ptt]\nvoxx = yes\n")
    with pytest.raises(config.ConfigError):
        config.load(str(p))


def test_a_crashed_service_is_not_running(tmp_path, monkeypatch):
    import json
    import os

    from rfsound import cli
    p = tmp_path / "status.json"
    monkeypatch.setattr(config, "state_path", lambda: str(p))
    gone = subprocess.Popen(["true"])
    gone.wait()
    p.write_text(json.dumps({"pid": gone.pid, "time": time.time()}))
    assert cli.read_state() is None
    p.write_text(json.dumps({"pid": os.getpid(), "time": time.time()}))
    assert cli.read_state()


def test_a_p25_channel_is_noticed(make, caplog):
    """/status says fm there, and the radio's rigctld doesn't leave it"""
    r = make()
    r.radio.mode = "p25"
    assert r.b.refresh(0)["mode"] == "p25"
    assert "the channel is P25" in caplog.text
    assert Session(r.b, "t", 1).handle("M FM 25000") == "RPRT -9\n"


def test_transmit_level_follows_the_board():
    assert radio.full_scale("MD-9600", "V4A/V5") == 2080
    assert radio.full_scale("MD-9600", "V1-V3") == radio.full_scale("MD-9600", None) == 26000
    assert radio.full_scale("something new", None) == radio.DEFAULT_PEAK


def test_a_muted_radio_is_noticed(make, caplog):
    r = make()
    for i in range(12):
        r.radio.send(True)
    assert wait(lambda: r.b.state()["radio_muted"])
    assert "Mute APRS audio" in caplog.text
    r.radio.send(True, frame(5))
    assert wait(lambda: not r.b.state()["radio_muted"])


def test_a_cable_for_both_directions(make):
    """Received audio comes back as captured audio: it must never be transmitted"""
    r = make(vox="yes")
    r.card.shared = True
    r.card.close()                              # opened again, now as shared
    assert wait(lambda: not r.b.card_ok) and wait(lambda: r.b.card_ok, 5)
    r.card.play(*[frame(9000)] * 40)
    time.sleep(0.4)
    assert not r.keyed_frames()                 # no VOX
    r.b.ptt("a", True)
    r.card.q.queue.clear()
    assert wait(lambda: len(r.keyed_frames()) > 10)
    assert sum(any(f[3]) for f in r.keyed_frames()) <= 1        # at most a frame captured during the change


def test_a_configured_address_after_unplugging(make, monkeypatch):
    """The way to the radio's address then leads to the internet: nothing may be sent there"""
    r = make()
    b = r.b
    b.cfg["radio"]["address"] = "12.152.116.66"
    host = {"now": "13.152.116.66"}
    monkeypatch.setattr(radio, "local_address_for", lambda ip: host["now"])
    monkeypatch.setattr(radio, "status", lambda ip, port=80: {"radio": "x"} if host["now"].startswith("13.") else None)
    assert b._find_link() == ("12.152.116.66", "13.152.116.66")
    b.link = b._find_link()
    host["now"] = "192.168.1.2"
    assert b._find_link() is None
    b.link = r.link


def test_a_second_card_has_its_own_state():
    assert config.state_path() != config.state_path("second")


def early(waiting, late=()):
    """The frames sent on each of 40 ticks. One is captured per tick, none on the late ones, which follow later"""
    b = bridge_mod.Bridge(config.load(os.devnull), FakeCard())
    sent, ticks, n = [], [], 0
    b._send = lambda key, pcm=usrp.SILENCE: sent.append(pcm)
    b.keyed, b.key_t = True, time.perf_counter()
    b.tx_gain = 1.0
    b.txq.extend(frame(k + 1) for k in range(waiting))
    n = waiting
    for tick in range(1, 41):
        before = len(sent)
        b._tx_tick(b.key_t)
        ticks.append(len(sent) - before)
        for _ in range(0 if tick in late else 1 + (tick - 1 in late) * len(late)):
            n += 1
            b.txq.append(frame(n))
    return ticks, [struct.unpack("<h", p[:2])[0] for p in sent], b.tx_empty


def test_one_frame_goes_out_early_without_a_gap():
    ticks, peaks, empty = early(4)
    assert ticks == [1] * (bridge_mod.EARLY_TICK - 1) + [2] + [1] * (40 - bridge_mod.EARLY_TICK)
    assert peaks == list(range(1, 42)) and empty == 0       # every frame once, in order


def test_the_early_frame_waits_for_a_late_sound_server():
    ticks, peaks, empty = early(4, late=(8, 9, 10))         # two frames are left on tick 10
    assert ticks[bridge_mod.EARLY_TICK - 1] == 1 and ticks.count(2) == 1
    assert peaks == list(range(1, 42)) and empty == 0
