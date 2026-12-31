"""The guard must reject everything except the exact shapes proven from the vendor app."""
import random
from datetime import datetime
from dataclasses import replace

import pytest
from pd75m import guard, macros, packets as P
from pd75m.guard import Blocked
from pd75m.layout import DELETE, INSERT, KEYS

SWAP = {INSERT: P.key_record(DELETE), DELETE: P.key_record(INSERT)}
COLORS = {k.hid: (255, 0, 255) for k in KEYS}
IMG = P.lcd_image([bytes(32768)] * 2, [100, 100])
MACRO = macros.table([macros.clean([[0x0B, 1, 20], [0xE1, 1, 260], [0x0B, 0, 20]])] * 3)
GOOD = {
    "wired keymap": P.wired_keymap(SWAP), "wired fn": P.wired_keymap({}, fn=True),
    "wired mode": P.wired_mode(4, (255, 0, 255), speed=2), "live frame": P.stream_frame(COLORS),
    "lcd": P.lcd_upload(IMG, 2), "wl keymap": P.wireless_keymap(SWAP), "wl fn": P.wireless_keymap({}, fn=True),
    "wl mode": P.wireless_mode(4, (255, 0, 255), speed=2), "wl static": P.wireless_static(COLORS),
    "settings": P.wired_settings(), "clock": P.wired_clock(datetime(2026, 12, 31, 17, 45, 30)), "macros": P.wired_macros(MACRO),
    "wl online": P.wireless_online(), "wl battery": P.wireless_battery(),
}


def cmd(op, sub=0):
    return P.Step("feature", bytes([4, op, sub]) + bytes(61), True)


def wl(op, *rest):
    p = bytearray(32)
    p[:1 + len(rest)] = bytes([op, *rest])
    p[31] = sum(p[:31]) & 255
    return P.Step("wireless", bytes(p), True)


@pytest.mark.parametrize("name", GOOD)
def test_known_good_accepted(name, supervised):
    assert guard.check(GOOD[name])


@pytest.mark.parametrize("op", range(256))
def test_no_single_wired_command_is_accepted(op):
    with pytest.raises(Blocked):
        guard.check([cmd(op)])


@pytest.mark.parametrize("op", sorted(set(range(256)) - {0x11, 0x27, 0x13, 0x72, 0x17, 0x28}))
def test_unapproved_wired_opcode_blocked_inside_a_valid_sequence(op):
    for name in ("wired keymap", "wired mode", "lcd"):
        s = list(GOOD[name])
        s[1] = replace(s[1], data=s[1].data[:1] + bytes([op]) + s[1].data[2:])
        with pytest.raises(Blocked):
            guard.check(s)


@pytest.mark.parametrize("op", sorted(set(range(256)) - {0x02, 0x20, 0x05}))
def test_unapproved_wireless_opcode_blocked(op):
    for rest in ((), (1,), (0x10, 0), (28, 0)):
        with pytest.raises(Blocked):
            guard.check([wl(op, *rest)])


@pytest.mark.parametrize("op", [0x0F, 0x1F])
def test_reset_opcodes_blocked_everywhere(op):
    for steps in (GOOD["wl keymap"], GOOD["wl static"], GOOD["wl mode"]):
        for i in range(len(steps)):
            s = list(steps)
            s[i] = wl(op, *s[i].data[1:31])
            with pytest.raises(Blocked):
                guard.check(s)


@pytest.mark.parametrize("name", GOOD)
def test_missing_extra_or_reordered_steps_blocked(name):
    s = GOOD[name]
    variants = [s + s[-1:], s[:1] + s]
    if len(s) > 1:
        variants += [s[:-1], s[1:], s[::-1], s[:1] + s[2:]]
    for v in variants:
        if v == s or v == s[:1] and name == "wl static":
            continue
        with pytest.raises(Blocked):
            guard.check(v)


@pytest.mark.parametrize("name", GOOD)
def test_every_command_byte_mutation_is_blocked_or_still_in_range(name):
    """Flip bytes at random: whatever survives must still be one of the approved kinds with approved opcodes."""
    rnd, s = random.Random(1), GOOD[name]
    for _ in range(1500):
        i = rnd.choice([0, 1, len(s) - 1, rnd.randrange(len(s))]) % len(s)
        d = bytearray(s[i].data)
        d[rnd.choice([rnd.randrange(min(20, len(d))), rnd.randrange(len(d))])] = rnd.randrange(256)
        if s[i].channel == "wireless":
            d[31] = sum(d[:31]) & 255
        m = list(s)
        m[i] = replace(s[i], data=bytes(d))
        try:
            guard.check(m)
        except Blocked:
            continue
        if s[i].channel == "wireless":
            assert m[i].data[0] in (0x02, 0x05, 0x10, 0x12, 0x14, 0x20)
        elif s[i].channel == "feature" and s[i].ack:
            assert m[i].data[1] in (0x18, 0x11, 0x27, 0x13, 0x20, 0x72, 0x02, 0xF0, 0x17, 0x28, 0x19, 0x15) or m[i].data[:3] == b"\0\1\x5a"


def test_random_garbage_blocked():
    rnd = random.Random(2)
    for _ in range(3000):
        ch, size = rnd.choice([("feature", 64), ("wireless", 32), ("block", 4096)])
        with pytest.raises(Blocked):
            guard.check([P.Step(ch, rnd.randbytes(size), rnd.random() < .5) for _ in range(rnd.randint(1, 14))])


@pytest.mark.parametrize("slot", [s for s in range(256) if s != 2])
def test_other_screen_slots_blocked(slot):
    with pytest.raises(Blocked):
        guard.check(P.lcd_upload(IMG, slot))


def test_screen_count_mismatch_and_oversize_blocked():
    s = P.lcd_upload(IMG, 2)
    with pytest.raises(Blocked):
        guard.check(s[:2] + s[3:])
    with pytest.raises(Blocked):
        guard.check(P.lcd_upload(IMG + bytes(4096), 2))
    with pytest.raises(ValueError):
        P.lcd_image([bytes(32768)] * 256, [100] * 256)
    assert guard.check(P.lcd_upload(P.lcd_image([bytes(32768)] * 255, [100] * 255), 2)) == "lcd"


@pytest.mark.parametrize("rec", [b"\x05\x02\x01\x00", b"\x06\x10\x00\x00", b"\x06\x00\x04\x00", b"\x04\x02\x00\x00", b"\xff\xff\xff\xff",
                                 b"\x02\x00\xf0\x00", b"\x02\x00\x4c\x01"])
def test_unproven_key_records_blocked(rec):
    for steps in (P.wired_keymap({INSERT: rec}), P.wireless_keymap({INSERT: rec})):
        with pytest.raises(Blocked):
            guard.check(steps)


def test_no_live_or_table_chunk_can_look_like_a_command():
    for name in ("live frame", "wired keymap", "wired fn"):
        n = 1 if name == "live frame" else 2
        end = -1 if name == "live frame" else -2
        assert all(s.data[0] != 4 for s in GOOD[name][n:end])


def test_macro_keys_blocked_over_wireless(supervised):
    rec = b"\x06\x00\x00\x00"
    assert guard.check(P.wired_keymap({INSERT: rec})) == "keymap"
    with pytest.raises(Blocked):
        guard.check(P.wireless_keymap({INSERT: rec}))


def test_any_recording_becomes_a_safe_macro(supervised):
    rnd = random.Random(3)
    for _ in range(400):
        lists = [macros.clean([[rnd.randrange(256), rnd.random() < .5, rnd.randrange(0, 9000)] for _ in range(rnd.randrange(1, 40))])
                 for _ in range(rnd.randrange(1, 5))]
        try:
            t = macros.table([m for m in lists if m])
        except ValueError:
            continue
        assert guard.check(P.wired_macros(t)) == "macros"


def test_macro_that_would_hold_a_key_forever_is_blocked(supervised):
    t = bytearray(macros.table([macros.clean([[0x0B, 1, 20], [0x0B, 0, 20]])]))
    t[0x190 + 8 + 8 + 3] = 0x50
    t[0x190 + 8 + 8:0x190 + 8 + 11] = b"\x14\x00\x00"
    with pytest.raises(Blocked):
        guard.check(P.wired_macros(bytes(t)))
