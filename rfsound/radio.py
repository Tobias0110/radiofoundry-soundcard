"""Finding the radio, and asking it for its state over HTTP and rigctld.

Anything sent to an address other than the radio's own goes out on the air as DMR data, so an address is only ever
taken from the radio's own USB network adapter, or from the configuration after the radio there has answered.
"""
import json
import os
import re
import socket
import struct
import sys
import urllib.request

USB_ID = ("1fc9", "0096")       # RadioFoundry's USB network adapter
HTTP_TIMEOUT = 2.0
RIGCTL_PORT = 4532

# The sample peak that an application's full scale becomes. From the radio's board file (fm_tx_nominal_peak), except
# where it was measured: about 3 kHz deviation on a 25 kHz channel, 1.5 kHz on a 12.5 kHz one, below the limiter
NOMINAL_PEAK = {"MD-9600": 26000, "DM-1701": 13800, "MD-UV380": 13800}
MEASURED_PEAK = {("MD-9600", "V4A/V5"): 2080, ("DM-1701", None): 21000}
DEFAULT_PEAK = 13800


def full_scale(name, revision):
    return MEASURED_PEAK.get((name, revision)) or NOMINAL_PEAK.get(name, DEFAULT_PEAK)


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip().lower()
    except OSError:
        return ""


def _interface_address(name):
    import fcntl
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            r = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", name.encode()[:15]))    # SIOCGIFADDR
        except OSError:
            return None
    return socket.inet_ntoa(r[20:24])


def radio_from_host(host_ip):
    """The radio is 12.x.y.z and gives the computer 13.x.y.z"""
    m = re.fullmatch(r"13(\.\d+\.\d+\.\d+)", host_ip or "")
    return "12" + m.group(1) if m else None


def usb_adapters(root="/sys/class/net"):
    """Network interfaces that are a RadioFoundry radio on USB"""
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        dev = os.path.realpath(os.path.join(root, name, "device"))
        for d in (dev, os.path.dirname(dev)):
            if (_read(os.path.join(d, "idVendor")), _read(os.path.join(d, "idProduct"))) == USB_ID:
                out.append(name)
                break
    return out


def find_usb():
    """(radio ip, our ip) of the first radio on USB that has given us an address, or None"""
    if sys.platform == "win32":
        from . import windows
        for guid, host in windows.adapters():
            radio = radio_from_host(host)
            if radio and windows.pnp_id(guid).upper().startswith("USB\\VID_%s&PID_%s" % tuple(x.upper() for x in USB_ID)):
                return radio, host
        return None
    if not sys.platform.startswith("linux"):
        return None
    for name in usb_adapters():
        host = _interface_address(name)
        radio = radio_from_host(host)
        if radio:
            return radio, host
    return None


def local_address_for(ip):
    """Our address on the way to ip. Sends nothing"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((ip, 9))
            return s.getsockname()[0]
        except OSError:
            return None


def _get(ip, path, port=80):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://%s:%d%s" % (ip, port, path), timeout=HTTP_TIMEOUT) as r:
        return json.loads(r.read(65536))


def status(ip, port=80):
    """The radio's /status, or None if there's no RadioFoundry radio at ip"""
    try:
        s = _get(ip, "/status", port)
    except (OSError, ValueError):
        return None
    if not isinstance(s, dict) or "radio" not in s:
        return None
    # /status says "fm" on a P25, NXDN or YSF channel too
    s["mode"] = view(ip, "core", port).get("mode") or s.get("mode", "fm")
    return s


def view(ip, section, port=80):
    try:
        v = _get(ip, "/api/view?section=" + section, port)
    except (OSError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def rig_command(ip, line, port=RIGCTL_PORT):
    """A "set" command to the radio's own rigctld: its RPRT number, -11 (not available) if it has none"""
    try:
        with socket.create_connection((ip, port), HTTP_TIMEOUT) as s:
            s.sendall(line.encode() + b"\n")
            data = b""
            while b"\n" not in data:
                more = s.recv(256)
                if not more:
                    break
                data += more
    except OSError:
        return -11
    m = re.match(rb"RPRT (-?\d+)", data)
    return int(m.group(1)) if m else -8
