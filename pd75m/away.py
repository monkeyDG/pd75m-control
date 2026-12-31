"""Is anyone at the PC? Reads only the time of the last input and the lock state, never any keystrokes."""
import ctypes
from ctypes import wintypes


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class _SessionInfo(ctypes.Structure):       # start of WTSINFOEXW; its union is 8-byte aligned
    _fields_ = [("level", wintypes.DWORD), ("pad", wintypes.DWORD), ("session", wintypes.ULONG),
                ("state", ctypes.c_int), ("flags", wintypes.ULONG)]


def elapsed(now, then):
    """Milliseconds between two 32-bit tick counts, which wrap to 0 every 49.7 days."""
    return (now - then) & 0xFFFFFFFF


def idle_seconds():
    """Seconds since the last keyboard or mouse input; 0 if Windows cannot say."""
    k, u = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    k.GetTickCount.restype = wintypes.DWORD
    u.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInput)]
    info = _LastInput(ctypes.sizeof(_LastInput), 0)
    if not u.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    ms = elapsed(k.GetTickCount(), info.dwTime)
    return 0.0 if ms > 0xFFFFFF00 else ms / 1000        # input arrived between the two calls


def is_locked():
    """True while the Windows lock screen is up; False if Windows cannot say."""
    w = ctypes.WinDLL("wtsapi32")
    w.WTSQuerySessionInformationW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                                              ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    w.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    buf, size = ctypes.c_void_p(), wintypes.DWORD()
    if not w.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(buf), ctypes.byref(size)):
        return False
    try:
        if size.value < ctypes.sizeof(_SessionInfo):
            return False
        info = _SessionInfo.from_address(buf.value)
        return info.level == 1 and info.flags == 0      # 0 locked, 1 unlocked, FFFFFFFF unknown
    finally:
        w.WTSFreeMemory(buf)
