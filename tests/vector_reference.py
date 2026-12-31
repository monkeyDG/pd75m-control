"""Builds a few expected packets without using any code from pd75m, to check pd75m/packets.py against.
Pure computation, no device access. The example swaps Insert and Delete. Evidence: docs/protocol/config.md."""
import json
from pathlib import Path

keys = json.loads((Path(__file__).parent.parent / "pd75m" / "layout.json").read_text("utf-8"))
index = {k["hid"]: k["index"] for k in keys}

table = bytearray(576)
for source, target in ((0x49, 0x4C), (0x4C, 0x49)):
    table[index[source] * 4:index[source] * 4 + 4] = bytes([2, 0, target, 0])
table[-2:] = b"\xaa\x55"


def key_packet(i, data):
    p = bytearray(33)
    p[1:4] = bytes([0x10, len(data), i])
    p[4:4 + len(data)] = data
    p[32] = sum(p) & 255
    return bytes(p)


for i in range(21):
    p = key_packet(i, table[i * 28:i * 28 + 28])
    if any(p[4:32]):
        print("wireless pkt", i, p.hex(" "))

s = bytearray(33)
s[1:8] = bytes([5, 0x10, 0, 4, 255, 0, 255])
s[12:16] = bytes([0, 5, 2, 0])
s[18:20] = b"\xaa\x55"
s[32] = sum(s) & 255
print("wireless starlight magenta b5 s2", s.hex(" "))

w = bytearray(16)
w[:4] = bytes([4, 255, 0, 255])
w[8:12] = bytes([0, 5, 2, 0])
w[14:16] = b"\xaa\x55"
print("wired starlight", w.hex(" "))
