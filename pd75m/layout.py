"""Physical key table (positions, HID codes, table indexes)."""
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Key:
    hid: int
    name: str
    index: int
    light: int
    x: int
    y: int
    w: int
    h: int
    fn_ok: bool


KEYS = [Key(**k) for k in json.loads((Path(__file__).parent / "layout.json").read_text("utf-8"))]
BY_HID = {k.hid: k for k in KEYS}
W, A, S, D, INSERT, DELETE = 0x1A, 0x04, 0x16, 0x07, 0x49, 0x4C
WASD = (W, A, S, D)
