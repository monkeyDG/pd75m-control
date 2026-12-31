"""Macros: recorded key events -> the keyboard's macro table. Layout proven in docs/protocol/features.md."""
MAX_MACROS, MAX_EVENTS = 16, 120
MODES = {0: "Play once", 1: "Repeat", 2: "Until pressed again", 3: "While held"}


def clean(events):
    """events: [[hid, down, delay_ms]]. Every key pressed is released, delays are sane, order is kept."""
    out, held = [], []
    for hid, down, delay in events[:MAX_EVENTS]:
        hid, delay = int(hid), min(5000, max(10, int(delay)))
        if not (4 <= hid <= 0xA4 or 0xE0 <= hid <= 0xE7) or bool(down) == (hid in held):
            continue
        held.append(hid) if down else held.remove(hid)
        out.append([hid, bool(down), delay])
    return out + [[h, False, 20] for h in reversed(held)]


def _body(events):
    ev = []
    for hid, down, delay in events:
        if delay & 0xFF == 0x04:        # keeps any 64-byte chunk from starting with a command byte
            delay += 1
        ev += [bytes([0, 0, hid, 0xB0 if down else 0x30]), bytes([delay & 0xFF, delay >> 8, 0, 0x50])]
    if len(ev) & 0xFF == 0x04:
        ev.append(bytes([10, 0, 0, 0x50]))
    return len(ev).to_bytes(2, "little") + bytes(6) + b"".join(ev)


def table(macros):
    """macros: list of cleaned event lists -> padded table ending in AA 55."""
    if len(macros) > MAX_MACROS:
        raise ValueError(f"the keyboard app supports {MAX_MACROS} macros")
    head, body = bytearray(400), b""
    for i, events in enumerate(macros):
        head[i * 4:i * 4 + 2] = (400 + len(body)).to_bytes(2, "little")
        body += _body(events)
    end = 400 + len(body)
    size = (end // 64 + (2 if end % 64 else 1)) * 64     # the vendor always leaves a spare chunk
    if size > 2688:
        raise ValueError("these macros are too long for the keyboard")
    return (bytes(head) + body).ljust(size - 2, b"\0") + b"\xAA\x55"
