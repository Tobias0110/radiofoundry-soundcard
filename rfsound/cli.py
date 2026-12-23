"""rfsound: RadioFoundry radios as a sound card"""
import argparse
import json
import logging
import math
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

from . import __version__, config


def _state_path(cfg):
    return config.state_path(cfg.get("audio", "name")) if cfg else config.state_path()


def cmd_run(cfg):
    from .bridge import Bridge, default_card
    from .rigserver import RigServer
    server = None
    old = read_state(cfg)
    if old:
        print("rfsound already runs (process %d)" % old["pid"], file=sys.stderr)
        return 1
    bridge = Bridge(cfg, default_card(cfg))
    port = cfg.getint("ptt", "rigctl_port")
    if port:
        host = cfg.get("ptt", "rigctl_host")
        try:
            server = RigServer(bridge, host, port)
        except OSError as e:
            print("Hamlib port %s:%d: %s. Another rigctld? Choose another rigctl_port in %s"
                  % (host, port, e.strerror, config.user_path()), file=sys.stderr)
            return 1
        server.start()
    done = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        signal.signal(s, lambda *_: done.set())
    bridge.start()
    while not done.wait(1):                     # a wait without an end can't be interrupted on Windows
        pass
    if server:
        server.shutdown()
    bridge.stop()
    return 0


def read_state(cfg=None):
    """The running service's state, None if there is none"""
    try:
        with open(_state_path(cfg)) as f:
            s = json.load(f)
    except (OSError, ValueError):
        return None
    if time.time() - s.get("time", 0) > 10:
        return None
    if os.name == "posix":
        try:
            os.kill(s["pid"], 0)                # it may have crashed a moment ago
        except (OSError, KeyError):
            return None
    else:
        from .windows import running
        if not running(s.get("pid", 0)):
            return None
    return s


def cmd_status(cfg, as_json=False):
    s = read_state(cfg)
    if as_json:
        print(json.dumps(s))
        return 0 if s else 1
    if not s:
        print("rfsound isn't running. Start it: " + ("rfsoundw run, or from the Start menu" if sys.platform == "win32"
                                                    else "systemctl --user start rfsound"))
        return 1
    r = s["radio"] or {}
    print("Sound card  %s" % ("ready" if s["sound_card"] else "not available"))
    if s["sound_card"]:
        print("Your program plays to     %s" % s["devices"]["output"])
        print("Your program records from %s" % s["devices"]["input"])
    if s.get("card_warning"):
        print("Warning     %s" % s["card_warning"])
    if s["radio_address"]:
        print("Radio       %s at %s" % (r.get("radio") or "connected", s["radio_address"]))
        if r.get("rx_hz"):
            print("Channel     %s, %.4f MHz, %s" % (r["channel"], r["rx_hz"] / 1e6, r["mode"].upper() + ("" if r["mode"] == "fm" else
                                                                        " (not usable for data: choose an FM channel)")))
    else:
        print("Radio       not found: connect it by USB and choose Tools > USB network")
    print("State       %s" % ("transmitting" if s["transmitting"] else "receiving" if s["receiving"] else "idle"))
    if s.get("radio_muted"):
        print("Warning     the radio receives but sends silence: turn off APRS > Mute APRS audio on it")
    print("PTT         Hamlib NET rigctl %s:%s%s" % (cfg.get("ptt", "rigctl_host"), cfg.get("ptt", "rigctl_port"),
                                                    ", and VOX" if s["vox"] else ""))
    print("Received    %d frames, %d lost, %d underruns" % (s["frames_in"], s["rx_lost"], s["rx_underruns"]))
    print("Sent        %d frames" % s["frames_out"])
    return 0


def cmd_tone(cfg, hz, seconds):
    """Through the same path an application uses: the sound card and Hamlib PTT"""
    s = read_state(cfg)
    if sys.platform == "win32":
        from .audio_winmm import play
        device = {"name": s["devices"].get("output")} if s else {}
    else:
        from .audio_pulse import play
        device = {"name": cfg.get("audio", "name") + "_tx"}
    if not s:
        print("rfsound isn't running", file=sys.stderr)
        return 1
    n = int(48000 * seconds)
    pcm = struct.pack("<%dh" % n, *(int(16384 * math.sin(2 * math.pi * hz * i / 48000)) for i in range(n)))
    with socket.create_connection((cfg.get("ptt", "rigctl_host"), cfg.getint("ptt", "rigctl_port")), 5) as s:
        s.sendall(b"T 1\n")
        if s.recv(64).strip() != b"RPRT 0":
            print("the radio can't transmit now: see rfsound status", file=sys.stderr)
            return 1
        time.sleep(0.3)
        play(pcm, 48000, **device)
        s.sendall(b"T 0\n")
        s.recv(64)
    print("sent %g Hz for %g s" % (hz, seconds))
    return 0


def cmd_stop(cfg):
    s = read_state(cfg)
    if s:
        os.kill(s["pid"], signal.SIGTERM)
        if sys.platform == "win32":             # ended at once: the radio stops by itself when frames stop
            os.unlink(_state_path(cfg))
        for _ in range(50):                     # until it can be started again
            if read_state(cfg) is None:
                break
            time.sleep(0.1)
    print("stopped" if s else "rfsound isn't running")
    return 0


def cmd_config(edit=False):
    path = config.user_path()
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Remove the # before a setting to change it. Then restart rfsound: %s\n\n"
                    % ("Stop and Start in the Start menu" if sys.platform == "win32"
                       else "systemctl --user restart rfsound"))
            f.write("".join("#" + ln if ln.strip() and ln[0] not in "#[" else ln
                            for ln in config.DEFAULTS.splitlines(True)))
    print(path)
    if edit:
        subprocess.Popen(["notepad.exe", path])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rfsound", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("-c", "--config", help="use this settings file only")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="run the bridge (the service does this)")
    p = sub.add_parser("status", help="what the service is doing")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("tone", help="TRANSMIT a test tone through the sound card")
    p.add_argument("--hz", type=float, default=1000)
    p.add_argument("--seconds", type=float, default=3)
    p = sub.add_parser("config", help="create the settings file if there is none, and print its path")
    if sys.platform == "win32":
        p.add_argument("--edit", action="store_true", help="open it in Notepad too")
    sub.add_parser("stop", help="end a running rfsound")
    a = ap.parse_args(argv)
    if sys.platform == "win32":
        from . import windows
        if a.cmd == "run":                      # only this one: the others would empty the running one's log
            windows.redirect_output(os.path.join(os.path.dirname(config.state_path()), "rfsound.log"))
            windows.realtime()
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO, format="%(levelname)s: %(message)s")
    if a.cmd == "config":                       # before loading: a mistake in the file must not keep it closed
        return cmd_config(getattr(a, "edit", False))
    try:
        cfg = config.load(a.config)
    except config.ConfigError as e:
        print("settings: %s" % e, file=sys.stderr)
        return 2
    if a.cmd == "run":
        return cmd_run(cfg)
    if a.cmd == "status":
        return cmd_status(cfg, a.json)
    if a.cmd == "tone":
        return cmd_tone(cfg, a.hz, min(a.seconds, 60))
    return cmd_stop(cfg)
