"""Live lighting, computed on the PC. Every effect is a pure function of a running phase, so changing
the speed bends the animation smoothly instead of making it jump."""
import colorsys
import math
import random
import time

from .layout import KEYS

EFFECTS = {"static": "Solid", "starlight": "Starlight", "breathing": "Breathe", "flutter": "Shimmer",
           "wave": "Rainbow", "music": "Music", "off": "Off"}
SLOWEST, FASTEST = 24.0, 0.6        # seconds per cycle at speed 0 and speed 1

_rnd = random.Random(75)
PHASE = {k.hid: _rnd.random() for k in KEYS}
RATE = {k.hid: _rnd.uniform(0.8, 1.25) for k in KEYS}   # keeps the twinkle from visibly repeating
POS = {k.hid: (k.x + k.w / 2) / 720 for k in KEYS}
_rows = sorted({k.y for k in KEYS})
HEIGHT = {k.hid: 1 - _rows.index(k.y) / len(_rows) for k in KEYS}      # 1 = top row


def period(speed):
    """Seconds per cycle. Even steps of the dial feel even, with plenty of room at the slow end."""
    return SLOWEST * (FASTEST / SLOWEST) ** min(1.0, max(0.0, speed))


class Clock:
    """Phase that keeps its place when the speed changes. Shared by the keyboard and the preview."""

    def __init__(self, speed=0.6, now=time.monotonic):
        self._now, self._speed = now, speed
        self._base, self._t0 = 0.0, now()

    def phase(self, speed=None):
        t = self._now()
        p = self._base + (t - self._t0) / period(self._speed)
        if speed is not None and speed != self._speed:
            self._base, self._t0, self._speed = p, t, speed
        return p


def _hue(h):
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h % 1, 1, 1))


def color_at(hid, spec, phase, bands=None):
    """spec: {'effect', 'color': [r,g,b], 'colorful': bool} -> (r, g, b)."""
    effect, rgb = spec.get("effect", "static"), tuple(spec.get("color", (255, 255, 255)))
    if effect == "off":
        return 0, 0, 0
    if effect == "wave":
        return _hue(POS[hid] - phase)
    cycle = phase * (RATE[hid] if effect in ("starlight", "flutter") else 1) + PHASE[hid]
    if spec.get("colorful"):
        moving = effect in ("starlight", "flutter")
        rgb = _hue(PHASE[hid] + (math.floor(cycle) * 0.381966 if moving else 0))
    if effect == "starlight":       # flash to full, then fade out, each key on its own clock
        level = (1 - cycle % 1) ** 1.4
    elif effect == "breathing":
        level = (0.5 - 0.5 * math.cos(2 * math.pi * phase)) ** 1.4
    elif effect == "flutter":
        level = 0.55 + 0.45 * math.sin(4 * math.pi * cycle)
    elif effect == "music":         # a spectrum: columns are pitch, rows are loudness
        b = bands or (0.0,)
        v = b[min(len(b) - 1, int(POS[hid] * len(b)))]
        level = min(1.0, max(0.0, (v * 1.15 - HEIGHT[hid]) * 5 + 1)) if v > 0.01 else 0.0
    else:
        level = 1.0
    return tuple(int(c * level) for c in rgb)


def frame(keys, phase, brightness=1.0, bands=None):
    return {hid: tuple(int(c * brightness) for c in color_at(hid, spec, phase, bands)) for hid, spec in keys.items()}


def still(keys):
    """The closest static picture of a live setup."""
    def one(hid, s):
        if s.get("effect") == "off":
            return 0, 0, 0
        if s.get("effect") == "wave" or s.get("colorful"):
            return _hue(POS[hid])
        return tuple(s["color"])
    return {hid: one(hid, s) for hid, s in keys.items()}
