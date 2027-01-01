"""What a key can do, as plain settings data, and its 4-byte keyboard record."""
from . import macros
from .layout import BY_HID
from .packets import DISABLED, key_record

CTRL, SHIFT, ALT, WIN = 1, 2, 4, 8
MODS = ((CTRL, "Ctrl"), (WIN, "Win"), (ALT, "Alt"), (SHIFT, "Shift"))
MEDIA = {0xCD: "Play / pause", 0xB6: "Previous track", 0xB5: "Next track", 0xB7: "Stop",
         0xE2: "Mute", 0xEA: "Volume down", 0xE9: "Volume up"}
MOUSE = {(1, 1): "Left click", (1, 2): "Right click", (1, 4): "Middle click", (1, 3): "Double click",
         (3, 1): "Scroll up", (3, 255): "Scroll down", (1, 8): "Mouse button 4", (1, 16): "Mouse button 5"}
SHORTCUTS = ((WIN, 0x07, "Show desktop"), (WIN, 0x0F, "Lock PC"), (WIN, 0x08, "File Explorer"),
             (WIN | SHIFT, 0x16, "Screenshot"), (ALT, 0x3D, "Close window"), (ALT, 0x2B, "Switch window"),
             (CTRL, 0x06, "Copy"), (CTRL, 0x19, "Paste"), (CTRL, 0x1D, "Undo"), (CTRL | SHIFT, 0x29, "Task Manager"))
# Keys that are not on this board but are useful targets.
EXTRA = {0x46: "Print Screen", 0x47: "Scroll Lock", 0x48: "Pause", 0x4A: "Home", 0x4D: "End", 0x65: "Menu",
         **{0x68 + i: f"F{13 + i}" for i in range(12)}}
NICE = {"insert": "Insert", "CapsLock": "Caps", "Shift_L": "Shift", "Shift_R": "Shift", "Ctrl_L": "Ctrl",
        "Win_L": "Win", "Alt_L": "Alt", "Alt_R": "Alt", "~`": "`", "_-": "-", "+=": "=", "{[": "[", "}]": "]",
        "|\\": "\\", ":;": ";", "\"'": "'", ",<": ",", ".>": ".", "/?": "/"}


def key_name(hid):
    if hid == 0x30:
        return "]"
    if hid in BY_HID:
        n = BY_HID[hid].name
        return NICE.get(n, n[1] if 0x1E <= hid <= 0x27 else n)
    return EXTRA.get(hid, f"Key {hid:02X}")


MODIFIERS = range(0xE0, 0xE8)               # left Ctrl, Shift, Alt, Win, then the right ones
TARGETS = [h for h in BY_HID if 4 <= h <= 0xA4] + [0xE0, 0xE1, 0xE2, 0xE3] + list(EXTRA)


def movable(hid):
    """Fn is handled inside the keyboard, so it is the one key that no other key can become."""
    return 4 <= hid <= 0xA4 or hid in MODIFIERS


def macro_list(cfg):
    """Every macro in use, in a stable order; its position is its number on the keyboard."""
    found = []
    for layer in ("base", "fn"):
        for _, a in sorted(cfg["actions"][layer].items(), key=lambda i: int(i[0])):
            if a["type"] == "macro" and a["events"] not in found:
                found.append(a["events"])
    return found


def record(a, numbers=()):
    t = a["type"]
    if t == "macro":
        events = macros.clean(a["events"])
        if not events or events != a["events"] or a["mode"] not in macros.MODES:
            raise ValueError("not a usable macro")
        return bytes([6, list(numbers).index(events) if numbers else 0, a["mode"],
                      min(255, max(1, a.get("loops", 2))) if a["mode"] == 1 else 0])
    if t == "key":
        if a["hid"] in MODIFIERS:               # the vendor stores a lone modifier as a mask without a key
            return key_record(0, a.get("mods", 0) | 1 << (a["hid"] - 0xE0))
        return key_record(a["hid"], a.get("mods", 0))
    if t == "off":
        return DISABLED
    if t == "media":
        return bytes([3, a["code"], 0, 0])
    if t == "mouse":
        return bytes([1, *a["code"], 0])
    raise ValueError(f"unknown action {t}")


def describe(a):
    t = a["type"]
    if t == "key":
        for m, h, name in SHORTCUTS:
            if (m, h) == (a.get("mods", 0), a["hid"]):
                return name
        return " + ".join([n for bit, n in MODS if a.get("mods", 0) & bit] + [key_name(a["hid"])])
    if t == "off":
        return "Off"
    if t == "macro":
        return "Macro"
    return MEDIA[a["code"]] if t == "media" else MOUSE[tuple(a["code"])]


def is_default(hid, a, layer):
    return layer == "base" and a["type"] == "key" and a["hid"] == hid and not a.get("mods")


def records(cfg, layer):
    numbers = macro_list(cfg)
    return {int(h): record(a, numbers) for h, a in cfg["actions"][layer].items()}
