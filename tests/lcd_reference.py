"""A second, separately written encoder for the screen upload, to check pd75m/packets.py against.
It only builds bytes and imports no HID or USB module; keep it that way. Evidence: docs/protocol/lcd.md."""
import math

import numpy as np
from PIL import Image

W = H = 128
HEADER = 256
MAX_FRAMES = 255
CHUNK = 4096        # wired data block
DELAY_MIN, DELAY_MAX = 30, 500


def rgb565(im):
    """Little-endian RGB565, top row first, left to right."""
    if im.size != (W, H):
        raise ValueError(f"frame is {im.size}, need {(W, H)}")
    im = im.convert("RGBA")
    bg = Image.new("RGBA", im.size, (0, 0, 0, 255))
    a = np.asarray(Image.alpha_composite(bg, im).convert("RGB")).astype(np.uint16)
    v = ((a[..., 0] & 0xF8) << 8) | ((a[..., 1] & 0xFC) << 3) | (a[..., 2] >> 3)
    return v.astype("<u2").tobytes()


def build_image(frames, delays_ms):
    n = len(frames)
    if not 1 <= n <= MAX_FRAMES or len(delays_ms) != n:
        raise ValueError(f"1 to {MAX_FRAMES} frames, each with a delay")
    if any(not DELAY_MIN <= d <= DELAY_MAX for d in delays_ms):
        raise ValueError("delay outside 30..500 ms")
    head = bytearray(b"\xff" * HEADER)
    head[0] = n
    for i, d in enumerate(delays_ms):
        head[1 + i] = max(1, d // 2)
    return bytes(head) + b"".join(rgb565(f) for f in frames)


def _feature(**at):
    p = bytearray(64)
    for k, v in at.items():
        p[int(k[1:])] = v
    return b"\x00" + bytes(p)          # report ID 0 + 64 bytes


def wired_stream(image, slot):
    """Yields (kind, bytes): 'feature' = 65-byte feature report, 'data' = 4097-byte output report."""
    n = math.ceil(len(image) / CHUNK)
    body = image.ljust(n * CHUNK, b"\xff")
    yield "feature", _feature(b0=0x04, b1=0x18)
    yield "feature", _feature(b0=0x04, b1=0x72, b2=slot, b8=n & 0xFF, b9=n >> 8)
    for i in range(n):
        yield "data", b"\x00" + body[i * CHUNK:(i + 1) * CHUNK]
    yield "feature", _feature(b0=0x04, b1=0x02)
