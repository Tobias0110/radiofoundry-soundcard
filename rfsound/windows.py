"""What else is different on Windows: the radio's network adapter, processes, timer"""
import ctypes
import logging
import os
import socket
import sys
import winreg
from ctypes import wintypes as w

NETWORK_CLASS = r"SYSTEM\CurrentControlSet\Control\Network\{4D36E972-E325-11CE-BFC1-08002BE10318}"
UP = 1
STILL_ACTIVE = 259


class SocketAddress(ctypes.Structure):
    _fields_ = [("address", ctypes.c_void_p), ("length", ctypes.c_int)]


class Unicast(ctypes.Structure):
    pass


Unicast._fields_ = [("length", w.ULONG), ("flags", w.DWORD), ("next", ctypes.POINTER(Unicast)),
                    ("address", SocketAddress)]


class Adapter(ctypes.Structure):
    """The beginning of IP_ADAPTER_ADDRESSES"""


Adapter._fields_ = [("length", w.ULONG), ("index", w.DWORD), ("next", ctypes.POINTER(Adapter)),
                    ("guid", ctypes.c_char_p), ("unicast", ctypes.POINTER(Unicast)), ("anycast", ctypes.c_void_p),
                    ("multicast", ctypes.c_void_p), ("dns", ctypes.c_void_p), ("suffix", w.LPWSTR),
                    ("description", w.LPWSTR), ("name", w.LPWSTR), ("mac", ctypes.c_ubyte * 8), ("mac_length", w.ULONG),
                    ("adapter_flags", w.ULONG), ("mtu", w.ULONG), ("type", w.DWORD), ("status", ctypes.c_int)]


def adapters():
    """[(guid, IPv4 address)] of the network adapters that are up"""
    get = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
    get.argtypes = [w.ULONG, w.ULONG, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(w.ULONG)]
    get.restype = w.ULONG
    size = w.ULONG(16384)
    for _ in range(3):
        buf = ctypes.create_string_buffer(size.value)
        r = get(socket.AF_INET, 0x0E, None, buf, ctypes.byref(size))    # no anycast, multicast, DNS
        if r != 111:                                                    # ERROR_BUFFER_OVERFLOW
            break
    if r:
        return []
    out = []
    a = ctypes.cast(buf, ctypes.POINTER(Adapter))
    while a:
        u = a.contents.unicast
        while u and a.contents.status == UP:
            raw = ctypes.string_at(u.contents.address.address, 8)
            out.append((a.contents.guid.decode(), socket.inet_ntoa(raw[4:8])))
            u = u.contents.next
        a = a.contents.next
    return out


def pnp_id(guid):
    """The device behind an adapter: USB\\VID_1FC9&PID_0096\\..."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"%s\%s\Connection" % (NETWORK_CLASS, guid)) as k:
            return winreg.QueryValueEx(k, "PnPInstanceId")[0]
    except OSError:
        return ""


def running(pid):
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = w.HANDLE
    k.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    k.CloseHandle.argtypes = [w.HANDLE]
    h = k.OpenProcess(0x1000, False, pid)       # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = w.DWORD()
    k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return code.value == STILL_ACTIVE


def realtime():
    """time.sleep() to 1 ms, not 16, and before ordinary programs"""
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = w.HANDLE
    k.SetPriorityClass.argtypes = [w.HANDLE, w.DWORD]
    k.SetPriorityClass(k.GetCurrentProcess(), 0x80)         # HIGH_PRIORITY_CLASS
    ctypes.WinDLL("winmm").timeBeginPeriod(1)


def redirect_output(path):
    """rfsoundw.exe has no console: everything goes to a file"""
    if sys.stderr is not None and sys.stdout is not None:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sys.stdout = sys.stderr = open(path, "w", encoding="utf-8", buffering=1)
    logging.raiseExceptions = False
