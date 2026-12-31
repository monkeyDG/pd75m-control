"""The last gate before USB.

Allowlist only: a COMPLETE command sequence must match one of the shapes below, byte for byte in every
position that is not an explicitly permitted value. Anything else raises Blocked before the first byte
is sent. Deliberately shares no builder code or constants with packets.py, so a bug there cannot
approve itself. There is no bypass switch.

Never allowed: firmware/bootloader entry, wireless 0x0F and 0x1F (resets), and any opcode whose purpose
was not proven from the vendor app.
"""
from .layout import KEYS

KEY_INDEXES = frozenset(k.index for k in KEYS)
LIGHT_INDEXES = frozenset(k.light for k in KEYS)
LCD_SLOTS = frozenset({2})      # the vendor app's second screen entry; never derived from a list
LCD_MAX_BLOCKS = 2041           # 255 frames
MODES = frozenset(range(0, 20))
CONSUMER = frozenset({0xCD, 0xB7, 0xB6, 0xB5, 0xE9, 0xEA, 0xE2})
MOUSE = frozenset({(1, 1), (1, 2), (1, 3), (1, 4), (1, 8), (1, 16), (3, 1), (3, 0xFF)})
ZERO4 = bytes(4)
SIDEWAYS, VERTICAL, NO_COLOR = frozenset({11, 12, 16, 18}), 10, frozenset({6, 8})
UNTESTED = {"macros", "clock"}  # proven bytes, but never tried on this keyboard: refused until a supervised test


class Blocked(Exception):
    """The guard refused a command. Nothing was sent."""


def _need(ok, why):
    if not ok:
        raise Blocked(why)


def _is_command(step, op, ack, free=()):
    d = step.data
    _need(step.channel == "feature" and len(d) == 64, f"expected command 04 {op:02X}")
    _need(d[0] == 0x04 and d[1] == op, f"expected command 04 {op:02X}, got {d[:2].hex(' ')}")
    _need(bool(step.ack) == ack, f"04 {op:02X}: wrong acknowledgement setting")
    _need(all(v == 0 for i, v in enumerate(d[2:], 2) if i not in free), f"04 {op:02X}: unexpected bytes")


def _data(steps, count):
    _need(len(steps) == count, f"expected {count} data chunks, got {len(steps)}")
    for s in steps:
        _need(s.channel == "feature" and len(s.data) == 64 and not s.ack, "malformed data chunk")
    return b"".join(s.data for s in steps)


def _no_command_lookalike(blob):
    # If the keyboard ever lost its place, a chunk starting with 04 could be read as a command.
    _need(all(blob[i] != 0x04 for i in range(0, len(blob), 64)), "data chunk could be mistaken for a command")


def _key_record(r, macros=True):
    if r == ZERO4 or r == b"\x05\x03\x00\x00":
        return True
    if r[0] == 2:
        return r[3] == 0 and ((4 <= r[2] <= 0xA4 and r[2] != 0x66) or (r[2] == 0 and r[1] != 0))
    if r[0] == 3:
        return r[1] in CONSUMER and r[2] == 0 and r[3] == 0
    if r[0] == 1:
        return (r[1], r[2]) in MOUSE and r[3] == 0
    if r[0] == 6 and macros and "macros" not in UNTESTED:   # cable only; sent after the macro table it refers to
        return r[1] < 16 and r[2] <= 3 and (r[3] >= 1 if r[2] == 1 else r[3] == 0)
    return False


def _key_table(t, macros=True):
    _need(len(t) == 576 and t[572:] == b"\x00\x00\xAA\x55", "key table: bad size or end marker")
    for i in range(143):
        r = t[i * 4:i * 4 + 4]
        _need(r == ZERO4 or i in KEY_INDEXES, f"key table: slot {i} is not a real key")
        _need(_key_record(r, macros), f"key table: record {r.hex(' ')} is not allowed")


def _light_table(t):
    _need(len(t) == 576 and t[572:] == b"\x00\x00\xAA\x55", "light table: bad size or end marker")
    for i in range(143):
        r = t[i * 4:i * 4 + 4]
        _need(r == ZERO4 or (r[0] == i and i in LIGHT_INDEXES), f"light table: bad record at {i}")


def _mode_fields(mode, rgb, colorful, brightness, speed, direction):
    _need(mode in MODES, f"lighting mode {mode} is not allowed")
    _need(colorful in (0, 1) and brightness <= 5 and speed <= 5, "lighting value out of range")
    _need(mode or not (any(rgb) or colorful or brightness or speed), "lighting off takes no options")
    _need(mode not in NO_COLOR or colorful == 1, "this effect has its own colors")
    _need(direction in ((0, 1) if mode in SIDEWAYS else (0, 2, 3) if mode == VERTICAL else (0,)), "wrong direction for this effect")


# ---- wired shapes ----
def _keymap(s):
    _need(len(s) == 13, "key map: wrong length")
    _is_command(s[0], 0x18, True)
    _is_command(s[1], s[1].data[1], True, free=(8,))
    _need(s[1].data[8] == 9, "key map: wrong chunk count")
    t = _data(s[2:11], 9)
    _no_command_lookalike(t)
    _key_table(t)
    _is_command(s[11], 0x02, True)
    _is_command(s[12], 0xF0, True)
    return "keymap"


def _mode(s):
    _need(len(s) == 5, "lighting mode: wrong length")
    _is_command(s[0], 0x18, True)
    _is_command(s[1], 0x13, True, free=(8,))
    _need(s[1].data[8] == 1, "lighting mode: wrong chunk count")
    d = _data(s[2:3], 1)
    _mode_fields(d[0], d[1:4], d[8], d[9], d[10], d[11])
    _need(not any(d[4:8]) and not any(d[12:14]) and d[14:16] == b"\xAA\x55" and not any(d[16:]),
          "lighting mode: unexpected bytes")
    _is_command(s[3], 0x02, True)
    _is_command(s[4], 0xF0, False)
    return "mode"


def _stream(s):
    _need(len(s) == 10, "live frame: wrong length")
    _is_command(s[0], 0x20, True, free=(8,))
    _need(s[0].data[8] == 8, "live frame: wrong chunk count")
    t = _data(s[1:9], 8)
    _no_command_lookalike(t)
    seen = set()
    for i in range(0, 512, 4):
        r = t[i:i + 4]
        if r != ZERO4:
            _need(r[0] in LIGHT_INDEXES and r[0] not in seen, f"live frame: bad light {r[0]}")
            seen.add(r[0])
    _is_command(s[9], 0x02, True)
    return "stream"


def _lcd(s):
    _is_command(s[0], 0x18, True)
    _is_command(s[1], 0x72, True, free=(2, 8, 9))
    d = s[1].data
    n = d[8] | d[9] << 8
    blocks = s[2:-1]
    _need(d[2] in LCD_SLOTS, f"screen: slot {d[2]} is not allowed")
    _need(1 <= n <= LCD_MAX_BLOCKS and n == len(blocks), "screen: block count does not match the data")
    _need(all(b.channel == "block" and len(b.data) == 4096 and not b.ack for b in blocks), "screen: malformed block")
    head = blocks[0].data[:256]
    frames = head[0]
    _need(1 <= frames <= 255 and n == -(-(256 + frames * 32768) // 4096), "screen: size does not match frame count")
    _need(all(15 <= v <= 250 for v in head[1:1 + frames]), "screen: frame delay out of range")
    _need(all(v == 0xFF for v in head[1 + frames:]), "screen: unexpected header bytes")
    _is_command(s[-1], 0x02, True)
    return "lcd"


def _settings(s):
    _need(len(s) == 4, "settings: wrong length")
    _is_command(s[0], 0x18, True)
    _is_command(s[1], 0x17, True, free=(2, 8))
    _need(s[1].data[2] == 1 and s[1].data[8] == 1, "settings: bad header")
    d = _data(s[2:3], 1)
    _need(d[0] == 0 and d[1] == 1 and all(v <= 1 for v in d[2:5]), "settings: bad lock flags")
    _need(d[5] == 0 and d[6] <= 3 and d[7] == 0 and 1 <= d[8] <= 5, "settings: value out of range")
    _need(not any(d[9:62]) and d[62:] == b"\xAA\x55", "settings: unexpected bytes")
    _is_command(s[3], 0x02, True)
    return "settings"


def _clock(s):
    _need(len(s) == 4, "clock: wrong length")
    _is_command(s[0], 0x18, True)
    _is_command(s[1], 0x28, True, free=(8,))
    d = s[2].data
    _need(s[1].data[8] == 1 and s[2].channel == "feature" and len(d) == 64 and s[2].ack, "clock: malformed")
    _need(d[0] == 0 and d[1] == 1 and d[2] == 0x5A and d[3] <= 99, "clock: bad header")
    _need(1 <= d[4] <= 12 and 1 <= d[5] <= 31 and d[6] <= 23 and d[7] <= 59 and d[8] <= 59, "clock: impossible time")
    _need(d[9] == 0 and d[10] <= 6 and not any(d[11:62]) and d[62:] == b"\xAA\x55", "clock: unexpected bytes")
    _is_command(s[3], 0x02, True)
    return "clock"


def _macros(s):
    _need(10 <= len(s) <= 3 + 42, "macros: wrong length")
    _is_command(s[0], 0x19, True)
    _is_command(s[1], 0x15, True, free=(8,))
    n = s[1].data[8]
    _need(n == len(s) - 3, "macros: chunk count does not match the data")
    t = _data(s[2:-1], n)
    _no_command_lookalike(t)
    _need(t[-2:] == b"\xAA\x55", "macros: missing end marker")
    at, slots = 400, [t[i:i + 4] for i in range(0, 400, 4)]
    used = [r for r in slots if r != ZERO4]
    _need(len(used) <= 16 and slots[:len(used)] == used, "macros: bad directory")
    for r in used:                      # bodies must follow each other exactly, with every key released
        _need(r[0] | r[1] << 8 == at and r[2:] == b"\0\0", "macros: bad offset")
        _need(at + 8 <= len(t) - 2, "macros: runs past the end")
        count = t[at] | t[at + 1] << 8
        _need(not any(t[at + 2:at + 8]) and at + 8 + count * 4 <= len(t) - 2, "macros: bad length")
        held = set()
        for e in range(at + 8, at + 8 + count * 4, 4):
            a, b, key, kind = t[e:e + 4]
            if kind == 0x50:
                _need(key == 0 and 10 <= (a | b << 8) <= 5001, "macros: bad delay")
                continue
            _need(a == b == 0 and kind in (0xB0, 0x30), "macros: unknown event")
            _need(4 <= key <= 0xA4 or 0xE0 <= key <= 0xE7, "macros: bad key")
            _need((key in held) == (kind == 0x30), "macros: key pressed or released twice")
            held.symmetric_difference_update({key})
        _need(not held, "macros: a key would stay held down")
        at += 8 + count * 4
    _need(n == at // 64 + (2 if at % 64 else 1), "macros: size differs from the vendor's")
    _need(not any(t[at:-2]), "macros: unexpected bytes")
    _is_command(s[-1], 0x02, True)
    return "macros"


# ---- wireless shapes ----
def _wl_basic(s):
    d = s.data
    _need(s.channel == "wireless" and len(d) == 32 and s.ack, "malformed wireless packet")
    _need(d[31] == sum(d[:31]) & 0xFF, "wireless checksum is wrong")
    return d


def _wl_table(steps, op):
    _need(len(steps) == 21, "wireless table: wrong packet count")
    out = b""
    for i, s in enumerate(steps):
        d = _wl_basic(s)
        size = 28 if i < 20 else 16
        _need(d[0] == op and d[1] == size and d[2] == i, "wireless table: bad packet header")
        _need(not any(d[3 + size:31]), "wireless table: unexpected bytes")
        out += d[3:3 + size]
    return out


def _wireless(s):
    first = _wl_basic(s[0])
    op = first[0]
    if op == 0x02 and len(s) == 1:
        _need(not any(first[1:31]), "online query: unexpected bytes")
        return "query"
    if op == 0x20 and len(s) == 1:
        _need(first[1] == 1 and not any(first[2:31]), "battery query: unexpected bytes")
        return "query"
    if op in (0x10, 0x12):
        _key_table(_wl_table(s, op), macros=False)
        return "keymap"
    if op == 0x05:
        _need(first[1:3] == b"\x10\x00" and first[17:19] == b"\xAA\x55", "wireless lighting: bad header")
        _need(not any(first[7:11]) and not any(first[15:17]) and not any(first[19:31]),
              "wireless lighting: unexpected bytes")
        if first[3] == 0x80:
            _need(not any(first[4:12]) and first[12] <= 5 and not any(first[13:17]), "wireless picture: bad header")
            _light_table(_wl_table(s[1:], 0x14))
            return "static"
        _need(len(s) == 1, "wireless lighting: too many packets")
        _mode_fields(first[3], first[4:7], first[11], first[12], first[13], first[14])
        return "mode"
    raise Blocked(f"wireless opcode {op:02X} is not on the approved list")


_WIRED = {0x11: _keymap, 0x27: _keymap, 0x13: _mode, 0x72: _lcd, 0x17: _settings, 0x28: _clock}


def check(steps):
    """Validate a complete sequence. Returns its kind, or raises Blocked."""
    kind = _check(steps)
    _need(kind not in UNTESTED, f"{kind} is switched off until it has been tested")
    return kind


def _check(steps):
    steps = list(steps)
    _need(steps, "empty command")
    _need(all(isinstance(s.data, bytes) for s in steps), "packet data must be immutable bytes")
    if steps[0].channel == "wireless":
        return _wireless(steps)
    first = steps[0].data
    _need(steps[0].channel == "feature" and len(first) == 64 and first[0] == 0x04, "not a known command")
    if first[1] == 0x20:
        return _stream(steps)
    if first[1] == 0x19 and len(steps) > 2 and len(steps[1].data) == 64 and steps[1].data[1] == 0x15:
        return _macros(steps)
    _need(first[1] == 0x18 and len(steps) > 2 and len(steps[1].data) == 64, f"04 {first[1]:02X} is not on the approved list")
    shape = _WIRED.get(steps[1].data[1])
    _need(shape is not None and steps[1].data[0] == 0x04, f"04 {steps[1].data[1]:02X} is not on the approved list")
    return shape(steps)


PERSISTENT = frozenset({"keymap", "mode", "static", "lcd", "settings", "macros", "clock"})
