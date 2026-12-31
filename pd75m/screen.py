"""GIF -> screen image conversion."""
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageSequence

from .packets import LCD_H, LCD_W, lcd_image

MAX_FRAMES = 255
MAX_LOAD = 3000


def fit(img, fill=False):
    """128x128 RGB; whole picture on black, or cropped to fill."""
    img = img.convert("RGBA")
    if img.size != (LCD_W, LCD_H):
        if fill and max(img.size) > 32 * min(img.size):     # extreme strips: crop first, or scaling explodes
            side = min(img.size)
            x, y = (img.width - side) // 2, (img.height - side) // 2
            img = img.crop((x, y, x + side, y + side))
        pick = max if fill else min
        s = pick(LCD_W / img.width, LCD_H / img.height)
        img = img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS)
    out = Image.new("RGBA", (LCD_W, LCD_H), (0, 0, 0, 255))
    out.alpha_composite(img, (max(0, (LCD_W - img.width) // 2), max(0, (LCD_H - img.height) // 2)),
                        (max(0, (img.width - LCD_W) // 2), max(0, (img.height - LCD_H) // 2)))
    return out.convert("RGB")


def _too_many(n, limit):
    if n > limit:
        raise ValueError(f"this GIF has {n} frames; " +
                         ("the screen holds" if limit == MAX_FRAMES else "the limit is") + f" {limit}")


def load_all(path, fill=False, limit=MAX_LOAD):
    """Returns (frames, delays_ms) with the file's real timing. Pass the result through plan() before build()."""
    path = Path(path)
    if path.is_dir():
        files = sorted(path.glob("*.png"), key=lambda p: int(p.stem))
        _too_many(len(files), limit)
        frames, delays = [fit(Image.open(f), fill) for f in files], [100] * len(files)
    else:
        frames, delays = [], []
        try:
            with Image.open(path) as im:
                _too_many(getattr(im, "n_frames", 1), limit)
                hidden = bool(im.info.get("default_image"))     # APNG cover picture that is not in the animation
                for i, f in enumerate(ImageSequence.Iterator(im)):
                    if i == 0 and hidden:
                        continue
                    frames.append(fit(f, fill))                 # decodes the frame, which also sets its duration
                    ms = round(f.info.get("duration", 100) or 0)
                    delays.append(ms if ms > 10 else 100)       # browsers show 0 and 10 ms frames for 100 ms
        except (SyntaxError, EOFError, Image.DecompressionBombError) as e:
            raise ValueError(f"the file is damaged or too large ({e})") from e
    if not frames:
        raise ValueError("no frames found")
    return frames, delays


def load(path, fill=False):
    """Returns (frames, delays_ms). Raises ValueError if there are too many frames."""
    frames, delays = load_all(path, fill, MAX_FRAMES)
    return frames, [min(500, max(30, d)) for d in delays]


def plan(frames, delays, start=0, end=None, speed=1.0, max_frames=MAX_FRAMES):
    """Trim to frames[start:end], change speed, and fit the screen's limits (frame count, 30 to 500 ms each).

    Too many or too short frames are thinned evenly and long ones repeated, so the total length is kept."""
    if len(frames) != len(delays):
        raise ValueError("each frame needs a delay")
    if not speed > 0:
        raise ValueError("speed must be above 0")
    frames, times = list(frames[start:end]), [d / speed for d in delays[start:end]]
    if not frames:
        raise ValueError("no frames selected")
    limit = min(max_frames, MAX_FRAMES)
    count = min(limit, len(frames))
    if min(times) < 30:
        count = max(1, min(count, int(sum(times) / 30)))
    if count < len(frames):
        at = [i * len(frames) // count for i in range(count)] + [len(frames)]
        frames, times = [frames[i] for i in at[:-1]], [sum(times[a:b]) for a, b in zip(at, at[1:])]
    room = limit - len(frames)
    out, ms, due, spent = [], [], 0.0, 0
    for f, t in zip(frames, times):
        parts = 1 + min(room, max(0, math.ceil(t / 500) - 1))
        room -= parts - 1
        for _ in range(parts):
            due += t / parts
            d = min(500, max(30, 2 * round((due - spent) / 2)))     # the screen counts in 2 ms units
            out.append(f)
            ms.append(d)
            spent += d
    return out, ms


def rgb565(img):
    a = np.asarray(img, dtype=np.uint16)
    v = (a[..., 0] & 0xF8) << 8 | (a[..., 1] & 0xFC) << 3 | a[..., 2] >> 3
    return v.astype("<u2").tobytes()


def build(frames, delays):
    return lcd_image([rgb565(f) for f in frames], delays)
