"""A Hamlib "NET rigctl" (model 2) server for the applications.

PTT goes to the bridge, not to the radio's own rigctld: that one transmits the radio's microphone. Frequency and mode
are read from the radio, and set through its rigctld where its firmware has one.
"""
import logging
import re
import socket
import socketserver
import sys
import threading

from . import radio

log = logging.getLogger("rfsound")

EINVAL, ENIMPL, EIO, ERJCTED, ENAVAIL = -1, -4, -6, -9, -11

LONG = {"get_freq": "f", "set_freq": "F", "get_mode": "m", "set_mode": "M", "get_ptt": "t", "set_ptt": "T",
        "get_vfo": "v", "set_vfo": "V", "get_split_vfo": "s", "set_split_vfo": "S", "get_split_freq": "i",
        "get_level": "l", "get_info": "_", "quit": "q", "get_dcd": "dcd", "dump_state": "dump_state",
        "chk_vfo": "chk_vfo", "get_powerstat": "get_powerstat"}
SHORT = set("fFmMtTvVsSil_qQ")

FM = 0x20
DUMP_STATE = [
    "0", "2", "2",                                              # protocol, model, ITU region
    "100000000.000000 1000000000.000000 0x%x -1 -1 0x1 0x0" % FM, "0 0 0 0 0 0 0",      # receive
    "100000000.000000 1000000000.000000 0x%x 1000 50000 0x1 0x0" % FM, "0 0 0 0 0 0 0",  # transmit
    "0x%x 12500" % FM, "0x%x 25000" % FM, "0 0",                # tuning steps
    "0x%x 25000" % FM, "0x%x 12500" % FM, "0 0",                # filters
    "0", "0", "0", "0",                                         # RIT, XIT, IF shift, announces
    "0", "0",                                                   # preamp, attenuator
    "0x0", "0x0", "0x40000000", "0x0", "0x0", "0x0",            # functions, levels (STRENGTH), parameters
]


class Session:
    """One client's commands. handle() gives the answer, None to close"""

    def __init__(self, bridge, name, rig_port=radio.RIGCTL_PORT):
        self.bridge, self.name, self.rig_port = bridge, name, rig_port

    def handle(self, line):
        line = line.strip()
        ext = line[:1] == "+"
        if ext:
            line = line[1:].lstrip()
        if not line:
            return ""
        if line[0] == "\\":
            word, _, rest = line[1:].partition(" ")
            cmd = LONG.get(word)
            args = rest.split()
        elif line[0] in SHORT:
            word, cmd, args = line[0], line[0], line[1:].split()
        else:
            return "RPRT %d\n" % ENIMPL
        if cmd is None:
            return "RPRT %d\n" % ENIMPL
        if cmd in "qQ":
            return None
        if args and cmd not in "vV" and re.fullmatch(r"VFO[ABC]|currVFO|Main|Sub|VFO", args[0]) and cmd != "S":
            args = args[1:]
        r = self.run(cmd, args)
        code, values = (r, []) if isinstance(r, int) else (0, r)
        if ext:
            return "".join(["%s: %s\n" % (word, " ".join(args))] + [v + "\n" for v in values]) + "RPRT %d\n" % code
        if values and code == 0:
            return "".join(v + "\n" for v in values)
        return "RPRT %d\n" % code

    def run(self, cmd, args):
        """A list of value lines, or a Hamlib result code"""
        b = self.bridge
        if cmd == "T":
            if len(args) != 1 or args[0] not in "0123":
                return EINVAL
            return 0 if b.ptt(self.name, args[0] != "0") else ERJCTED
        if cmd == "t":
            return ["1" if b.ptt_on else "0"]
        if cmd == "dcd":
            return ["1" if b.squelch_open else "0"]
        if cmd == "dump_state":
            return DUMP_STATE
        if cmd == "chk_vfo":
            return ["0"]
        if cmd == "get_powerstat":
            return ["1"]
        if cmd == "v":
            return ["VFOA"]
        if cmd == "V":
            return 0 if args and args[0] in ("VFOA", "VFO", "currVFO", "Main") else EINVAL
        if cmd == "s":
            return ["0", "VFOA"]
        if cmd == "S":
            return 0 if args and args[0] == "0" else ENAVAIL
        if cmd in ("F", "M"):
            return self.set(cmd, args)
        s = b.refresh()
        if not s:
            return EIO
        if cmd == "f":
            return [str(s.get("rx_hz", 0))]
        if cmd == "i":
            return [str(s.get("tx_hz", 0))]
        if cmd == "m":
            return ["FM", "25000" if str(s.get("bw")) == "25" else "12500"]
        if cmd == "_":
            return ["RadioFoundry %s" % s.get("radio", "")]
        if cmd == "l" and args == ["STRENGTH"]:
            return [str(int(s.get("rssi_dbm", -120)) + 93)]     # dB over S9 on VHF and UHF
        return ENAVAIL

    def set(self, cmd, args):
        b = self.bridge
        link = b.link
        if link is None:
            return EIO
        if b.keyed:
            return ERJCTED
        if cmd == "F":
            try:
                hz = int(float(args[0]))
            except (IndexError, ValueError, OverflowError):
                return EINVAL
            line = "F %d" % hz
        else:
            if not args or args[0] not in ("FM", "FMN", "PKTFM") or \
                    not all(re.fullmatch(r"-?\d+", a) for a in args[1:2]):
                return EINVAL
            if (b.refresh(0) or {}).get("mode") not in ("fm", "dmr"):
                return ERJCTED                  # the radio's rigctld answers 0 but leaves P25, NXDN and YSF as they are
            line = "M %s %s" % ("FM" if args[0] == "PKTFM" else args[0], args[1] if len(args) > 1 else "0")
        r = radio.rig_command(link[0], line, self.rig_port)
        b.radio_t = 0.0                         # read the radio again
        return r

    def close(self):
        self.bridge.ptt(self.name, False)


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        session = Session(self.server.bridge, "client %d" % self.client_address[1], self.server.rig_port)
        try:
            while True:
                line = self.rfile.readline(256)
                if not line:
                    break
                answer = session.handle(line.decode("ascii", "replace"))
                if answer is None:
                    break
                self.wfile.write(answer.encode())
        except OSError:
            pass
        finally:
            session.close()                     # a client that goes away never leaves the radio transmitting


class RigServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = sys.platform != "win32"       # there it would let two programs share the port
    daemon_threads = True

    def __init__(self, bridge, host, port, rig_port=radio.RIGCTL_PORT):
        self.bridge, self.rig_port = bridge, rig_port
        super().__init__((host, port), _Handler)

    def start(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
