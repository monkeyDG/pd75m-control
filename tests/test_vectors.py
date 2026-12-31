"""Bytes must equal what the vendor app would send (derived separately; see docs/protocol)."""
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from pd75m import macros, packets as P
from pd75m.layout import DELETE, INSERT, KEYS

ROOT = Path(__file__).parent.parent
SWAP = {INSERT: P.key_record(DELETE), DELETE: P.key_record(INSERT)}


def test_layout():
    assert len(KEYS) == 80 and len({k.index for k in KEYS}) == 80
    assert all(k.index == k.light and 0 < k.index < 128 for k in KEYS)


def test_swap_table():
    t = P.key_table(SWAP)
    assert t[464:468] == bytes.fromhex("02004c00") and t[476:480] == bytes.fromhex("02004900")
    assert t[574:] == b"\xaa\x55" and sum(1 for b in t if b) == 6


def test_against_independent_reference():
    out = subprocess.run([sys.executable, "tests/vector_reference.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    ref = {int(n): bytes.fromhex(h) for n, h in re.findall(r"wireless pkt (\d+) ([0-9a-f ]+)", out)}
    mine = P.wireless_keymap(SWAP)
    assert set(ref) == {16, 17, 20} and all(b"\0" + mine[n].data == p for n, p in ref.items())
    star = bytes.fromhex(re.search(r"wireless starlight.*?s2 ([0-9a-f ]+)", out).group(1))
    assert b"\0" + P.wireless_mode(4, (255, 0, 255), speed=2)[0].data == star
    wired = bytes.fromhex(re.search(r"wired starlight ([0-9a-f ]+)", out).group(1))
    assert P.wired_mode(4, (255, 0, 255), speed=2)[2].data[:16] == wired


def test_wired_command_bytes():
    s = P.wired_keymap(SWAP)
    assert [x.data[:9].hex() for x in s[:2]] == ["041800000000000000", "041100000000000009"]
    assert [x.data[:2].hex() for x in s[-2:]] == ["0402", "04f0"]
    f = P.stream_frame({})
    assert f[0].data[:9].hex() == "042000000000000008" and f[-1].data[:2].hex() == "0402"


def test_settings_bytes():
    assert P.wired_settings()[2].data == bytes.fromhex("000100000000020002") + bytes(53) + b"\xaa\x55"
    assert P.wired_settings(lock_win=True)[2].data == bytes.fromhex("000100000100020002") + bytes(53) + b"\xaa\x55"
    assert [s.data[:9].hex() for s in P.wired_settings()[:2]] == ["041800000000000000", "041701000000000001"]
    assert [s.ack for s in P.wired_settings()] == [True, True, False, True]


def test_clock_bytes():
    s = P.wired_clock(datetime(2026, 12, 31, 17, 45, 30))
    assert s[2].data == bytes.fromhex("00015a1a0c1f112d1e0004") + bytes(51) + b"\xaa\x55" and s[2].ack


def test_macro_bytes():
    t = macros.table([macros.clean([[0x0B, 1, 20], [0x0B, 0, 20], [0x0C, 1, 20], [0x0C, 0, 20]])])
    assert t[:4].hex() == "90010000" and not any(t[4:0x190]) and len(t) == 512 and t[-2:] == b"\xaa\x55"
    assert t[0x190:0x190 + 40].hex(" ") == ("08 00 00 00 00 00 00 00 00 00 0b b0 14 00 00 50 00 00 0b 30 14 00 00 50 "
                                            "00 00 0c b0 14 00 00 50 00 00 0c 30 14 00 00 50")
    s = P.wired_macros(t)
    assert [x.data[:9].hex() for x in s[:2]] == ["041900000000000000", "041500000000000008"]


def test_lcd_bytes():
    img = P.lcd_image([bytes(32768)] * 172, [100] * 172)
    s = P.lcd_upload(img, 2)
    assert len(img) == 5636352 and len(s) == 1377 + 3
    assert s[1].data[:10].hex() == "04720200000000006105"
    assert img[:174].hex() == "ac" + "32" * 172 + "ff"
