"""Pure packet builders. Nothing here touches a device; guard.py judges the result independently."""
from dataclasses import dataclass

from .layout import BY_HID, KEYS

FEATURE, BLOCK, WIRELESS = "feature", "block", "wireless"
LCD_W = LCD_H = 128
LCD_HEADER = 256
BLOCK_SIZE = 4096


@dataclass(frozen=True)
class Step:
    channel: str
    data: bytes          # payload WITHOUT the leading report id 0
    ack: bool = False    # a positive reply is required before the next step


def _cmd(op, ack=True, **at):
    p = bytearray(64)
    p[0], p[1] = 0x04, op
    for k, v in at.items():
        p[int(k[1:])] = v
    return Step(FEATURE, bytes(p), ack)


def _chunks(table):
    return [Step(FEATURE, bytes(table[i:i + 64])) for i in range(0, len(table), 64)]


BEGIN, COMMIT, APPLY = _cmd(0x18), _cmd(0x02), _cmd(0xF0)


# ---- key remap ----
def key_record(target_hid, modifiers=0):
    return bytes([0x02, modifiers, target_hid, 0x00])


DISABLED = bytes([0x05, 0x03, 0x00, 0x00])


def key_table(remaps):
    """remaps: {source HID code: 4-byte record}. Keys not listed are factory default (all zero)."""
    t = bytearray(576)
    for hid, rec in remaps.items():
        o = BY_HID[hid].index * 4
        t[o:o + 4] = rec
    t[574:] = b"\xAA\x55"
    return bytes(t)


def wired_keymap(remaps, fn=False):
    return [BEGIN, _cmd(0x27 if fn else 0x11, _8=9), *_chunks(key_table(remaps)), COMMIT, APPLY]


def _wl(*head, data=b"", at=None):
    p = bytearray(32)
    p[:len(head)] = bytes(head)
    if data:
        p[3:3 + len(data)] = data
    for k, v in (at or {}).items():
        p[k] = v
    p[31] = sum(p[:31]) & 0xFF
    return Step(WIRELESS, bytes(p), True)


def _wl_table(op, table):
    parts = [table[i:i + 28] for i in range(0, len(table), 28)]
    return [_wl(op, len(d), i, data=d) for i, d in enumerate(parts)]


def wireless_keymap(remaps, fn=False):
    return _wl_table(0x12 if fn else 0x10, key_table(remaps))


# ---- lighting ----
def light_table(colors):
    """colors: {HID code: (r, g, b)} -> 576-byte static picture."""
    t = bytearray(576)
    for hid, (r, g, b) in colors.items():
        i = BY_HID[hid].light
        t[i * 4:i * 4 + 4] = bytes([i, r, g, b])
    t[574:] = b"\xAA\x55"
    return bytes(t)


def stream_frame(colors):
    """One live lighting frame (RAM only, never stored). Same record order as the vendor app."""
    t = bytearray(512)
    for n, k in enumerate(KEYS):
        r, g, b = colors.get(k.hid, (0, 0, 0))
        t[n * 4:n * 4 + 4] = bytes([k.light, r, g, b])
    return [_cmd(0x20, _8=8), *_chunks(t), COMMIT]


def _mode_options(mode, rgb, colorful, brightness, speed, direction):
    """Only what each effect really has (docs/protocol/features.md, section 4)."""
    if mode == 0:
        return (0, 0, 0), 0, 0, 0, 0
    if mode in (11, 12, 16, 18):
        direction = direction if direction in (0, 1) else 0
    elif mode == 10:
        direction = direction if direction in (2, 3) else 0
    else:
        direction = 0
    return tuple(rgb), int(colorful or mode in (6, 8)), brightness, speed, direction


def wired_mode(mode, rgb=(255, 255, 255), colorful=False, brightness=5, speed=3, direction=0):
    rgb, *rest = _mode_options(mode, rgb, colorful, brightness, speed, direction)
    p = bytearray(64)
    p[0], p[1:4] = mode, bytes(rgb)
    p[8:12] = bytes(rest)
    p[14:16] = b"\xAA\x55"
    return [BEGIN, _cmd(0x13, _8=1), Step(FEATURE, bytes(p)), COMMIT, _cmd(0xF0, ack=False)]


def wireless_mode(mode, rgb=(255, 255, 255), colorful=False, brightness=5, speed=3, direction=0):
    rgb, colorful, brightness, speed, direction = _mode_options(mode, rgb, colorful, brightness, speed, direction)
    return [_wl(0x05, 0x10, 0x00, mode, *rgb, at={11: colorful, 12: brightness, 13: speed,
                                                  14: direction, 17: 0xAA, 18: 0x55})]


def wireless_static(colors, brightness=5):
    return [_wl(0x05, 0x10, 0x00, 0x80, at={12: brightness, 17: 0xAA, 18: 0x55}),
            *_wl_table(0x14, light_table(colors))]


# ---- keyboard settings, macros, clock (cable only) ----
def wired_settings(sleep=2, response=2, lock_win=False, lock_alttab=False, lock_altf4=False):
    """sleep: 0 never, 1/2/3 = 1/5/30 min. response: 1..5. Every field is always sent: there is no read-back."""
    p = bytearray(64)
    p[1] = 1
    p[2:5] = bytes([int(lock_alttab), int(lock_altf4), int(lock_win)])
    p[6], p[8] = sleep, response
    p[62:] = b"\xAA\x55"
    return [BEGIN, _cmd(0x17, _2=1, _8=1), Step(FEATURE, bytes(p)), COMMIT]


def wired_macros(table):
    return [_cmd(0x19), _cmd(0x15, _8=len(table) // 64), *_chunks(table), COMMIT]


def wired_clock(t):
    """t: datetime. Same bytes as the vendor's time sync for the first screen layer."""
    p = bytearray(64)
    p[1:11] = bytes([1, 0x5A, t.year % 100, t.month, t.day, t.hour, t.minute, t.second, 0, t.isoweekday() % 7])
    p[62:] = b"\xAA\x55"
    return [BEGIN, _cmd(0x28, _8=1), Step(FEATURE, bytes(p), True), COMMIT]


# ---- harmless queries ----
def wireless_online():
    return [_wl(0x02)]


def wireless_battery():
    return [_wl(0x20, 0x01)]


# ---- screen ----
def lcd_image(frames, delays_ms):
    """frames: RGB565 little-endian buffers of 32768 bytes each."""
    n = len(frames)
    if not 1 <= n <= 255 or len(delays_ms) != n:
        raise ValueError("the screen takes 1 to 255 frames, each with a delay")
    if any(len(f) != LCD_W * LCD_H * 2 for f in frames):
        raise ValueError("every frame must be 128x128 RGB565")
    if any(not 30 <= d <= 500 for d in delays_ms):
        raise ValueError("frame delays must be 30 to 500 ms")
    head = bytearray(b"\xFF" * LCD_HEADER)
    head[0] = n
    head[1:1 + n] = bytes(d // 2 for d in delays_ms)
    return bytes(head) + b"".join(frames)


def lcd_upload(image, slot):
    blocks = [image[i:i + BLOCK_SIZE].ljust(BLOCK_SIZE, b"\xFF") for i in range(0, len(image), BLOCK_SIZE)]
    n = len(blocks)
    return [BEGIN, _cmd(0x72, _2=slot, _8=n & 0xFF, _9=n >> 8),
            *[Step(BLOCK, b) for b in blocks], COMMIT]
