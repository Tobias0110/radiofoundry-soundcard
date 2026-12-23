import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from rfsound import audio_winmm, radio, windows  # noqa: E402

OUTS = ["Speakers (High Definition Audio", "CABLE-A Input (VB-Audio Cable A)", "Hi-Fi Cable Input (VB-Audio Hi-F",
        "CABLE Input (VB-Audio Virtual C"]
INS = ["Microphone", "CABLE Output (VB-Audio Virtual ", "CABLE-A Output (VB-Audio Cable ", "Hi-Fi Cable Output (VB-Audio Hi"]


def test_choosing_cables():
    c = audio_winmm.choose
    assert c(OUTS, INS) == ((3, 1), (2, 3))
    assert c(OUTS[:1] + OUTS[3:], INS[:2]) == ((1, 1), (1, 1))          # one cable for both
    assert c(OUTS, INS, "CABLE-A", "CABLE") == ((1, 2), (3, 1))
    assert c(OUTS, INS, rx="CABLE") == ((2, 3), (3, 1))
    assert c(["Line 1 (Virtual Audio Cable)"], ["Line 1 (Virtual Audio Cable)"], "Line 1") == ((0, 0), (0, 0))
    assert c(["CABLE In 16 Ch (VB-Audio Virtua", "Speakers (VB-Audio Virtual Cabl"], INS) == ((1, 1), (1, 1))
    for args in ((OUTS[:1], INS[:1]), (OUTS, INS, "Nothing")):
        with pytest.raises(audio_winmm.AudioError):
            c(*args)


def test_hifi_cable_at_the_wrong_rate():
    f = audio_winmm.rate_warning
    out, rec = "Hi-Fi Cable Input (VB-Audio Hi-", "Hi-Fi Cable Output (VB-Audio Hi"
    assert f([(out, 48000), (rec, 48000)]) is None
    assert f([(out, None), (rec, None)]) is None                        # unknown: say nothing
    assert f([("CABLE Input (VB-Audio Virtual C", 44100)]) is None      # converts by itself
    assert f([(out, 48000), (rec, 44100)]).startswith("Hi-Fi Cable Output is at 44100 Hz:")
    both = f([(out, 44100), ("Lautsprecher (VB-Audio Hi-Fi Ca", 44100)])
    assert "Hi-Fi Cable Input is at 44100 Hz, Lautsprecher is at" in both


def test_network_adapters():
    a = windows.adapters()
    assert any(windows.pnp_id(guid) for guid, _ in a), a
    assert radio.find_usb() is None


def test_processes():
    assert windows.running(os.getpid()) and not windows.running(4294967292)
