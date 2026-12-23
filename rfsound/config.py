"""Settings: built-in defaults, then /etc/rfsound/rfsound.conf, then the user's rfsound.conf"""
import configparser
import os
import re
import sys

DEFAULTS = """\
[radio]
# auto finds a radio connected by USB. Or its address, 12.x.y.z (Tools > USB network on the radio)
address = auto

[audio]
# For a second radio: another name gives a second sound card, so that two rfsound can run (Linux). Each needs its own
# settings file (rfsound -c FILE run) with address, name and rigctl_port
name = rfsound
# Transmit level in dB. 0: an application playing at full scale gives about 3 kHz deviation (1.5 kHz on a narrow
# channel) on radios whose level was measured, the firmware's nominal level on others
tx_gain_db = 0
rx_gain_db = 0
# Receive buffer in ms. Raise it if status shows underruns
rx_buffer_ms = 80
# Windows: the virtual audio cables, by the beginning of their name ("CABLE" for "CABLE Input"). auto takes VB-CABLE for
# transmit and, if there is a second one such as Hi-Fi Cable, that for receive
tx_cable = auto
rx_cable = auto

[ptt]
# Hamlib "NET rigctl" (model 2) server for the applications' PTT and frequency. port = 0 turns it off
rigctl_host = 127.0.0.1
rigctl_port = 4532
# Keep transmitting this long after an application releases PTT, so the end of its audio isn't cut
tail_ms = 200
# Longest transmission in seconds. The radio itself stops at 180
timeout_s = 180
# Transmit whenever an application plays sound, for programs without Hamlib. Any sound played to the card is sent!
vox = no
vox_threshold_db = -45
vox_hang_ms = 600
"""


def user_path():
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "rfsound", "rfsound.conf")


def state_path(name="rfsound"):
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.cache")
    return os.path.join(base, "rfsound", "status.json" if name == "rfsound" else "status-%s.json" % name)


class ConfigError(Exception):
    pass


def load(path=None):
    cfg = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=("#", ";"))
    cfg.read_string(DEFAULTS)
    known = {s: set(cfg[s]) for s in cfg.sections()}
    try:
        if path:
            with open(path, encoding="utf-8-sig") as f:
                cfg.read_file(f)
        else:
            cfg.read(["/etc/rfsound/rfsound.conf", user_path()], encoding="utf-8-sig")
        for s in cfg.sections():
            for k in cfg[s]:
                if k not in known.get(s, ()):
                    raise ConfigError("unknown setting [%s] %s" % (s, k))
        for s, k in (("audio", "tx_gain_db"), ("audio", "rx_gain_db"), ("audio", "rx_buffer_ms"),
                     ("ptt", "tail_ms"), ("ptt", "timeout_s"), ("ptt", "vox_threshold_db"), ("ptt", "vox_hang_ms")):
            cfg.getfloat(s, k)
        cfg.getint("ptt", "rigctl_port")
        if not re.fullmatch(r"[A-Za-z0-9-]{1,30}", cfg.get("audio", "name")):
            raise ConfigError("[audio] name: letters, digits and - only")
        cfg.getboolean("ptt", "vox")
    except (OSError, ValueError, configparser.Error) as e:
        raise ConfigError(str(e))
    return cfg
