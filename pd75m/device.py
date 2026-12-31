"""USB access. The raw HID handles are private; the only way to write is Keyboard.run(), which always
passes the whole sequence through guard.check() first and stops at the first sign of trouble."""
import ctypes
import hashlib
import os
import threading
import time
from ctypes import wintypes
from pathlib import Path

from . import guard
from .packets import BLOCK, FEATURE, WIRELESS

VID, PID = 0x05AC, 0x024F      # Apple's IDs, reused by SONiX: never trust these alone
WIRED_ID = ("Armoury PD75M", 0x0100)
DONGLE_ID = ("Armoury PD75M 2.4G", 0x0138)
VENDOR_EXE = "devicedriver.exe"


class DeviceError(Exception):
    """Communication failed; the sequence was stopped."""


class Interlock(Exception):
    """Writing is currently not allowed. Nothing was sent."""


class Later(Interlock):
    """Too many saves for now; live lighting may continue."""


INTERRUPTED = "A save to the keyboard was interrupted, so sending is paused to protect it."


class Journal:
    """Remembers, across restarts and crashes, that a stored write has begun but not finished. Until the user has
    power-cycled the keyboard nothing more may be sent: it could take our next command as the missing data."""
    MAX_PER_HOUR = 60

    def __init__(self, path=Path(__file__).resolve().parent.parent / "config" / "interrupted"):
        self.path, self.saves = path, []

    def is_set(self):
        return self.path.exists()

    def set(self, text):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
        except OSError as e:            # disk full: nothing will be sent, so leave no false alarm behind
            self.clear()
            raise Interlock(f"nothing was saved, because the safety marker could not be written: {e}") from e

    def clear(self):
        for left in range(9, -1, -1):
            try:
                return self.path.unlink(missing_ok=True)
            except PermissionError:     # a virus scanner may hold a new file for a moment
                if not left:
                    raise
                time.sleep(0.05)

    def count(self, now):
        self.saves = [t for t in self.saves if now - t < 3600]
        if len(self.saves) >= self.MAX_PER_HOUR:
            raise Later("many changes were saved this hour, so saving is paused for a while to spare the keyboard's memory")
        self.saves.append(now)


JOURNAL = Journal()
_writer = None


def claim_writer():
    """Only one program of ours may write. Held until this process ends; Windows frees it even after a crash."""
    global _writer
    if _writer:
        return
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateMutexW(None, False, "Global\\PD75M-writer")
    if not h or ctypes.get_last_error() == 183:         # ERROR_ALREADY_EXISTS
        if h:
            k.CloseHandle(h)
        raise Interlock("PD75M Control is already running")
    _writer = h


def keep_awake(on):
    """No automatic sleep in the middle of a save."""
    ctypes.WinDLL("kernel32").SetThreadExecutionState(0x80000001 if on else 0x80000000)


def vendor_app_running():
    """True if the vendor driver is running (two writers could corrupt each other's sequences)."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("mod", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("pri", ctypes.c_long), ("flags", wintypes.DWORD),
                    ("exe", ctypes.c_wchar * 260)]

    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    if snap in (None, wintypes.HANDLE(-1).value):
        return True             # cannot tell, so assume the unsafe answer
    try:
        e = Entry()
        e.dwSize = ctypes.sizeof(e)
        ok = k.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.exe.lower() == VENDOR_EXE:
                return True
            ok = k.Process32NextW(snap, ctypes.byref(e))
        return False
    finally:
        k.CloseHandle(snap)


def report_lengths(path):
    """(input, output, feature) report sizes, read from the descriptor with no read/write access."""
    k, h = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("hid")
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    h.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    h.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    f = k.CreateFileW(path.decode(), 0, 3, None, 3, 0, None)
    if f in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        p = ctypes.c_void_p()
        if not h.HidD_GetPreparsedData(f, ctypes.byref(p)):
            return None
        caps = (ctypes.c_ushort * 64)()
        h.HidP_GetCaps(p, caps)
        h.HidD_FreePreparsedData(p)
        return caps[2], caps[3], caps[4]
    finally:
        k.CloseHandle(f)


# (link, role) -> interface, usage page, usage, (input, output, feature) lengths
ROLES = {
    ("wired", FEATURE): (3, 0xFF13, 0x01, (65, 65, 65)),
    ("wired", BLOCK): (2, 0xFF68, 0x61, (65, 4097, 0)),
    ("wireless", WIRELESS): (3, 0xFF60, 0x61, (33, 33, 0)),
}


def find(enumerate_fn=None, lengths_fn=report_lengths):
    """{'wired': {role: path}, 'wireless': {role: path}} for interfaces that match EXACTLY."""
    if enumerate_fn is None:
        import hid
        enumerate_fn = lambda: hid.enumerate(VID, PID)
    found = {}
    for d in enumerate_fn():
        ident = (d["product_string"], d["release_number"])
        link = "wired" if ident == WIRED_ID else "wireless" if ident == DONGLE_ID else None
        if not link or (d["vendor_id"], d["product_id"]) != (VID, PID):
            continue
        if link == "wired" and d["manufacturer_string"] != "SONiX":
            continue
        for (l, role), (itf, page, usage, lens) in ROLES.items():
            if (l == link and (d["interface_number"], d["usage_page"], d["usage"]) == (itf, page, usage)
                    and lengths_fn(d["path"]) == lens):
                found.setdefault(link, {}).setdefault(role, []).append(d["path"])
    need = {"wired": {FEATURE, BLOCK}, "wireless": {WIRELESS}}
    # Two identical matches would be ambiguous, so that counts as not found.
    return {l: {r: p[0] for r, p in roles.items()} for l, roles in found.items()
            if set(roles) == need[l] and all(len(p) == 1 for p in roles.values())}


class HidPort:
    """Thin wrapper over hidapi for one collection."""

    def __init__(self, path):
        import hid
        self._d = hid.device()
        self._d.open_path(path)

    def set_feature(self, data):
        return self._d.send_feature_report(b"\x00" + data) == len(data) + 1

    def get_feature(self):
        r = bytes(self._d.get_feature_report(0, 65))
        return r[1:] if len(r) == 65 else None

    def write(self, data):
        return self._d.write(b"\x00" + data) == len(data) + 1

    def read(self, size, timeout_ms):
        # hidapi treats 0 as "wait forever", so never pass less than 1 ms.
        return bytes(self._d.read(size, max(1, timeout_ms)))

    def close(self):
        self._d.close()


class Keyboard:
    MIN_SAVE_INTERVAL = 2.0     # seconds between writes that are stored in the keyboard
    # Another program may have left the keyboard waiting for data: at most 255 packets, as the count is one byte. It
    # would take our next packets as that data. Live frames are harmless there, and 26 of them (10 packets each,
    # without a pause in which someone else could write) use up any such debt before a save.
    PROOF, PAUSE = 26, 3.0

    def __init__(self, link, ports, sleep=time.sleep, clock=time.monotonic, interlock=vendor_app_running,
                 journal=JOURNAL):
        self.link, self._ports = link, ports
        self._sleep, self._clock, self._interlock = sleep, clock, interlock
        self._lock = threading.RLock()
        self._last_save = -1e9
        self._last_hash = {}
        self._checked = -1e9
        self.journal = journal
        self.aligned = link == "wireless"   # by cable, one complete live frame must come before any save
        self._frame = None                  # the last live frame
        self._proof, self._proof_at = 0, -1e9
        self.saving = False

    @classmethod
    def open(cls, link):
        claim_writer()
        paths = find().get(link)
        if not paths:
            raise DeviceError(f"PD75M not found ({link})")
        ports = {}
        try:
            for role, path in paths.items():
                ports[role] = HidPort(path)
        except Exception as e:
            for p in ports.values():
                p.close()
            raise DeviceError(f"could not open the keyboard: {e}") from e
        return cls(link, ports)

    def close(self):
        with self._lock:
            for p in self._ports.values():
                p.close()
            self._ports = {}

    def forget(self):
        """Allow identical settings to be stored again (the user asked to resend)."""
        with self._lock:
            self._last_hash = {}

    def run(self, steps, progress=None):
        """Validate, then send. Returns the last reply."""
        steps = tuple(steps)
        kind = guard.check(steps)
        with self._lock:
            stored = kind in guard.PERSISTENT
            if kind != "query" and self.journal.is_set():
                raise Interlock(INTERRUPTED)
            if not self._ports:
                raise DeviceError("keyboard is closed")
            if any(s.channel not in self._ports for s in steps):
                raise guard.Blocked(f"this command does not belong on the {self.link} connection")
            digest = None
            if stored:
                if not self.aligned:
                    raise Interlock("the keyboard must confirm a live frame before anything is saved")
                digest = hashlib.sha256(b"".join(s.data for s in steps)).digest()
                slot = (kind, steps[0].data[0] if self.link == "wireless" else steps[1].data[1])
                if self._last_hash.get(slot) == digest:
                    return None                     # already stored: spare the flash
                wait = self._last_save + self.MIN_SAVE_INTERVAL - self._clock()
                if wait > 0:
                    self._sleep(wait)
            if stored or kind == "query" or self._clock() - self._checked > 1.0:
                self._no_vendor_app()               # last thing before the first byte
            if stored:
                self.journal.count(self._clock())
                if self.link == "wired" and self._frame:
                    while self._proof < self.PROOF or self._clock() - self._proof_at > self.PAUSE:
                        self.run(self._frame)
                    self.run(self._frame)
            sent = 0
            try:
                reply = None
                if stored:
                    self.saving = True              # first, so that "interrupted" never shows during a normal save
                    keep_awake(True)
                    self.journal.set(kind)          # if this fails, nothing is sent
                for i, s in enumerate(steps):
                    if i and stored and self._clock() - self._checked > 1.0:
                        self._no_vendor_app()       # it was started halfway: stop rather than mix two writers
                    reply = self._send(s, kind, i) or reply
                    sent = i + 1
                    if progress:
                        try:
                            progress(sent, len(steps))
                        except Exception:
                            pass                    # a display problem must never cut a save short
            except BaseException as e:
                # Nothing more is sent after a failure. The journal stays set if data may be half-delivered;
                # by cable, a first step (04 18) that failed leaves the keyboard waiting for nothing.
                self.aligned, self._proof = self.link == "wireless", 0
                # A single wireless packet arrives whole or not at all.
                if stored and sent == 0 and (self.link == "wired" or len(steps) == 1):
                    self.journal.clear()
                if isinstance(e, (DeviceError, Interlock)) or not isinstance(e, Exception):
                    raise
                raise DeviceError(f"USB error: {e}") from e
            else:
                if stored:
                    self.journal.clear()
            finally:
                if stored:
                    self.saving = False
                    keep_awake(False)
            if kind == "stream":
                now = self._clock()
                self._proof = self._proof + 1 if now - self._proof_at <= self.PAUSE else 1
                self.aligned, self._frame, self._proof_at = True, steps, now
            if digest:
                if kind == "mode" or kind == "static":
                    self._last_hash = {k: v for k, v in self._last_hash.items() if k[0] not in ("mode", "static")}
                self._last_hash[slot] = digest
                self._last_save = self._clock()
            return reply

    def _no_vendor_app(self):
        if self._interlock():
            self.aligned, self._proof = self.link == "wireless", 0      # it may leave the keyboard waiting for its data
            raise Interlock("the ARMOURY PD75M vendor app is running. Close it first (also in the tray).")
        self._checked = self._clock()

    def _send(self, step, kind, position):
        port = self._ports[step.channel]
        live = kind == "stream"
        if step.channel == FEATURE:
            self._sleep(0.002 if live and not step.ack else 0.005 if live else 0.035)
            if not port.set_feature(step.data):
                raise DeviceError("the keyboard did not accept a report")
            if not step.ack:
                return None
            resent = False
            # The reply names the command it answers. A wrong name on the first step means the keyboard is still
            # waiting for data from an interrupted live frame. (Not enforced where no real reply was ever logged.)
            named = position == 0 or step.data[1] in (0x02, 0xF0)
            for attempt in range(4 if live else 10):
                self._sleep(0.005 if live else 0.035)
                r = port.get_feature()
                if r and r[3] == 1 and (not named or r[:2] == step.data[:2]):
                    return r
                if live and r and r[3] == 0xFF and not resent:
                    # "Busy": the vendor app resends the live-frame command once (0x44eb1b). Live only.
                    resent = True
                    if not port.set_feature(step.data):
                        raise DeviceError("the keyboard did not accept a report")
            raise DeviceError(f"no acknowledgement for {step.data[:2].hex(' ')} (reply {r[:4].hex(' ') if r else 'none'})")
        if step.channel == BLOCK:
            if not port.write(step.data):
                raise DeviceError("a screen block was not fully sent")
            port.read(65, 300)      # the vendor app waits up to 300 ms here and ignores the content
            return None
        while port.read(33, 1):     # drop stale replies so an old echo cannot pass for a new one
            pass
        if not port.write(step.data):
            raise DeviceError("the dongle did not accept a packet")
        for _ in range(40):
            r = port.read(33, 15)
            if r and r[:3] == step.data[:3]:
                return r
        raise DeviceError(f"no reply over 2.4G for {step.data[:3].hex(' ')}")
