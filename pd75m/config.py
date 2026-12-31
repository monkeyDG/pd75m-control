"""Settings that really persist: atomic writes, a backup copy, and safe recovery from a damaged file."""
import copy
import json
import os
import threading
from pathlib import Path

from . import actions, effects, games, guard
from .layout import BY_HID, KEYS, WASD

DIR = Path(__file__).resolve().parent.parent / "config"
CYAN, MAGENTA = [0, 255, 255], [255, 0, 255]
VERSION = 2
_lock = threading.Lock()


def paint(main, accent=None, accent_keys=WASD):
    return {str(k.hid): dict(accent if accent and k.hid in accent_keys else main) for k in KEYS}


def spec(effect, color=MAGENTA, colorful=False):
    return {"effect": effect, "color": list(color), "colorful": colorful}


def defaults():
    return {
        "version": VERSION,
        "lighting": {"source": "live", "speed": 0.6, "brightness": 1.0,
                     "keys": paint(spec("starlight"), spec("static", CYAN))},
        "builtin": {"mode": 4, "color": MAGENTA, "colorful": False, "speed": 2, "brightness": 5, "direction": 0},
        "scenes": [
            {"name": "Cyan WASD, magenta stars", "speed": 0.6, "keys": paint(spec("starlight"), spec("static", CYAN))},
            {"name": "Rainbow", "speed": 0.35, "keys": paint(spec("wave"))},
            {"name": "Warm white", "speed": 0.5, "keys": paint(spec("static", [255, 170, 90]))},
            {"name": "Music", "speed": 0.5, "keys": paint(spec("music"), spec("static", CYAN))},
        ],
        "wireless": "keep",                 # keep | picture | builtin
        "actions": {"base": {}, "fn": {}},
        "screen": {"path": "", "fill": False, "speed": 1.0},
        "device": {"sleep": 2, "response": 2, "lock_win": False, "lock_alttab": False, "lock_altf4": False},
        "away": {"lock": True, "minutes": 0},
        "games": {"apex": False, "ultimate": "Z", "tactical": "Q", "heal": "4 to 9", "live_test": False},
        "applied": {},                      # fingerprints of what the keyboard has already stored
    }


def _upgrade(old):
    """Version 1 -> 2, keeping everything the user had set."""
    new = defaults()
    live = old.get("live", {})
    new["lighting"].update(speed={1: .37, 2: .49, 3: .6, 4: .72, 5: .86}.get(live.get("speed"), .6),
                           brightness=min(1.0, max(0.1, live.get("brightness", 100) / 100)),
                           keys=live.get("keys", new["lighting"]["keys"]))
    new["wireless"] = {"picture": "picture", "starlight": "builtin"}.get(old.get("wireless_lighting"), "keep")
    new["actions"]["base"] = {s: {"type": "key", "hid": t, "mods": 0} for s, t in old.get("remaps", {}).items()}
    new["screen"]["path"] = old.get("screen", "")
    new["applied"] = {k: v for k, v in old.get("applied", {}).items() if k == "keymap"}
    return new


def _num(lo, hi, whole=False):
    kinds = int if whole else (int, float)
    return lambda v: isinstance(v, kinds) and not isinstance(v, bool) and lo <= v <= hi


def _flag(v):
    return isinstance(v, bool)


def _color(v):
    return isinstance(v, list) and len(v) == 3 and all(map(_num(0, 255, True), v))


def _keys(v):
    return isinstance(v, dict) and set(v) == {str(k.hid) for k in KEYS} and all(
        isinstance(s, dict) and s.get("effect") in effects.EFFECTS and _color(s.get("color")) for s in v.values())


def _scene(v):
    return isinstance(v, dict) and isinstance(v.get("name"), str) and _num(0, 1)(v.get("speed")) and _keys(v.get("keys"))


def _layer(fn):
    def ok(v):
        for hid, a in v.items():
            if int(hid) not in BY_HID or (fn and not BY_HID[int(hid)].fn_ok) or not actions.describe(a):
                return False
            if a["type"] == "macro" and "macros" in guard.UNTESTED:
                return False
            if not guard._key_record(actions.record(a)):
                return False
        return True
    return ok


_FIELDS = {
    "lighting": {"source": lambda v: v in ("live", "builtin"), "speed": _num(0, 1), "brightness": _num(0, 1), "keys": _keys},
    "builtin": {"mode": _num(1, 19, True), "color": _color, "colorful": _flag, "speed": _num(1, 5, True),
                "brightness": _num(0, 5, True), "direction": _num(0, 3, True)},
    "actions": {"base": _layer(False), "fn": _layer(True)},
    "screen": {"path": lambda v: isinstance(v, str), "fill": _flag, "speed": _num(.25, 3)},
    "device": {"sleep": _num(0, 3, True), "response": _num(1, 5, True), "lock_win": _flag, "lock_alttab": _flag, "lock_altf4": _flag},
    "away": {"lock": _flag, "minutes": _num(0, 600, True)},
    "games": {"apex": _flag, "live_test": _flag, **{e: (lambda v, e=e: v in games.key_names(e)) for e in games.EVENTS}},
    "wireless": lambda v: v in ("keep", "picture", "builtin"),
    "scenes": lambda v: isinstance(v, list) and len(v) <= 100 and all(map(_scene, v)),
    "applied": lambda v: isinstance(v, dict) and all(isinstance(x, str) for x in v.values()),
}


def _checked(data, strict):
    """Every field is checked. A bad one falls back to its default, or refuses the file when strict (backups)."""
    def pick(ok, source, key, default):
        if key in source:
            try:
                if ok(source[key]):
                    return copy.deepcopy(source[key])
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                pass
            if strict:
                raise ValueError(f"bad value for {key}")
        return default
    out = defaults()
    for name, rule in _FIELDS.items():
        if callable(rule):
            out[name] = pick(rule, data, name, out[name])
        elif isinstance(data.get(name, {}), dict):
            for key, ok in rule.items():
                out[name][key] = pick(ok, data.get(name, {}), key, out[name][key])
        elif strict:
            raise ValueError(f"bad section {name}")
    return out


def parse(data, strict=False):
    if not isinstance(data, dict):
        raise ValueError("not a settings file")
    if data.get("version") == 1:
        return _checked(_upgrade(data), strict)
    if data.get("version") != VERSION or set(data.get("lighting", {}).get("keys", {})) != {str(k.hid) for k in KEYS}:
        raise ValueError("not a settings file for this app")
    return _checked(data, strict)


def load(path=None):
    path = path or DIR / "settings.json"
    for p in (path, path.with_suffix(".bak")):
        try:
            return parse(json.loads(p.read_text("utf-8")))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, RecursionError):
            continue
    return defaults()


def save(cfg, path=None):
    path = path or DIR / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with _lock:                             # the window and the worker thread both save
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.replace(path, path.with_suffix(".bak"))
        os.replace(tmp, path)
