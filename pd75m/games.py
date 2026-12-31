"""Short light effects on top of the normal lighting while a game is in front.

Rules, so that a game account is never at risk: nothing here opens, reads or changes a game's process, files, network
or picture. The game is recognised by the title of the front window, and effects start when one of a few chosen keys
is pressed (Windows' own key state; no hook, nothing stored). `live.py` listens to Apex's official LiveAPI."""
import ctypes
import threading
import time
from ctypes import wintypes

from .layout import KEYS, WASD

CENTER = {k.hid: (k.x + k.w / 2, k.y + k.h / 2) for k in KEYS}
NUMBERS = [0x1E + i for i in range(10)]             # 1 to 0
BLUE, CYAN = (0, 70, 255), (0, 255, 255)
TITLES = {"Apex Legends"}

VK = {**{c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"},
      "Mouse 3": 0x04, "Mouse 4": 0x05, "Mouse 5": 0x06, "Tab": 0x09, "Caps": 0x14, "Space": 0x20,
      "Left Shift": 0xA0, "Left Ctrl": 0xA2, "Left Alt": 0xA4, **{f"F{i}": 0x6F + i for i in range(1, 13)}}
HID = {"Tab": 0x2B, "Caps": 0x39, "Space": 0x2C, "Left Shift": 0xE1, "Left Ctrl": 0xE0, "Left Alt": 0xE2}
HID.update({k.name: k.hid for k in KEYS if k.name in VK})
HID.update({c: 0x1E + i for i, c in enumerate("1234567890")})
HEALS = "4 to 9"
# event: (what it looks like, color, seconds, pause before the same event may start again)
EVENTS = {"ultimate": ("wave", BLUE, 1.2, 3.0), "tactical": ("ring", CYAN, 0.6, 1.0), "heal": ("fill", CYAN, 1.4, 1.5)}
MOUSE_SIDE = (max(x for x, _ in CENTER.values()) + 40, sum(y for _, y in CENTER.values()) / len(CENTER))


def key_names(event):
    return ["", *([HEALS] if event == "heal" else []), *VK]


def watched(games):
    """{virtual key: (event, where it starts)} for the chosen keys."""
    out = {}
    for event in EVENTS:
        name = games[event]
        for n in "456789" if name == HEALS else [name] if name in VK else []:
            out[VK[n]] = event, CENTER.get(HID.get(n), MOUSE_SIDE)
    return out


def strength(kind, hid, start, t, length):
    """0..1: how much of the effect's color this key shows, t seconds after the start. Always rises and falls softly."""
    end = min(1.0, max(0.0, (length - t) / (0.35 * length)))
    if kind == "fill":                                  # number row, left to right
        if hid not in NUMBERS:
            return 0.0
        return end * min(1.0, max(0.0, t / (0.45 * length) * 10 - NUMBERS.index(hid)))
    reach, width = (820, 260) if kind == "wave" else (210, 90)
    d = ((CENTER[hid][0] - start[0]) ** 2 + (CENTER[hid][1] - start[1]) ** 2) ** 0.5
    behind = reach * min(1.0, t / (0.75 * length)) - d  # distance since the front passed this key
    if behind < 0 or d > reach:
        return 0.0
    rise = min(1.0, behind / (0.2 * width))
    return end * rise * max(0.0, 1 - max(0.0, behind - 0.2 * width) / (1.6 * width))


class Overlay:
    def __init__(self, now=time.monotonic):
        self._now, self._on, self._last = now, [], {}

    def fire(self, event, start=None, force=False):
        """Starts an effect, unless the same one has only just run (never a strobe, however fast keys are pressed)."""
        kind, color, length, pause = EVENTS[event]
        t = self._now()
        if not force and t - self._last.get(event, -1e9) < pause or force and t - self._last.get(event, -1e9) < 1:
            return False
        self._last[event] = t
        self._on = [x for x in self._on if t - x[4] < x[3]] + [(kind, color, start or MOUSE_SIDE, length, t)]
        return True

    @property
    def busy(self):
        t = self._now()
        return any(t - x[4] < x[3] for x in self._on)

    def apply(self, colors, brightness=1.0):
        """The normal picture with the running effects mixed in. WASD keeps its color, so it can always be found."""
        t, on = self._now(), self._on
        on = [x for x in on if 0 <= t - x[4] < x[3]]
        if not on:
            return colors
        out = {}
        for hid, c in colors.items():
            if hid not in WASD:
                for kind, color, start, length, t0 in on:
                    s = strength(kind, hid, start, t - t0, length)
                    if s:
                        c = tuple(int(a + (b * brightness - a) * s) for a, b in zip(c, color))
            out[hid] = c
        return out


def front_title():
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    buf = ctypes.create_unicode_buffer(128)
    u.GetWindowTextW(u.GetForegroundWindow(), buf, 128)
    return buf.value.strip()


def is_down(vk):
    """Down now, or pressed since the last look."""
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8001)


class Watcher:
    """While a known game is in front, looks at the chosen keys 60 times a second. Otherwise it looks at no key at all."""

    def __init__(self, games, fire, title=front_title, down=is_down, look=0.25, poll=1 / 60):
        self._games, self._fire, self._title, self._down, self._look, self._poll = games, fire, title, down, look, poll
        self._stop = self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive() and not self._stop.is_set():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(self._stop,), name="pd75m-games", daemon=True)
        self._thread.start()

    def stop(self):
        if self._stop:
            self._stop.set()
            self._thread.join(2)

    def _loop(self, stop):
        held, front, look_at = {}, False, 0.0
        while not stop.is_set():
            now = time.monotonic()
            if now >= look_at:
                look_at = now + self._look
                was, front = front, self._title() in TITLES
                keys = watched(self._games())
                if front and not was:                   # what was pressed before the game came to the front does not count
                    held = {vk: self._down(vk) or True for vk in keys}
            if front:
                for vk, (event, start) in keys.items():
                    down = self._down(vk)
                    if down and not held.get(vk, True):
                        self._fire(event, start)
                    held[vk] = down
            stop.wait(self._poll if front else self._look)
