"""Failure handling: after any error, not one more byte may be sent."""
import pytest
from fake import FakeBoard, keyboard
from pd75m import device, packets as P
from pd75m.device import DeviceError, Interlock
from pd75m.guard import Blocked
from pd75m.layout import DELETE, INSERT, KEYS

SWAP = {INSERT: P.key_record(DELETE), DELETE: P.key_record(INSERT)}
PINK = {k.hid: (255, 0, 255) for k in KEYS}
IMG = P.lcd_image([bytes(range(256)) * 128] * 2, [100, 50])


def test_happy_paths_store_exact_data():
    b = FakeBoard()
    k = keyboard(b)
    k.run(P.wired_keymap(SWAP))
    k.run(P.wired_mode(4, (255, 0, 255)))
    k.run(P.lcd_upload(IMG, 2))
    k.run(P.stream_frame(PINK))
    assert not b.violations
    assert b.stored[0x11] == P.key_table(SWAP) and b.lcd[:len(IMG)] == IMG and len(b.live) == 1


@pytest.mark.parametrize("mode", ["nack", "short", "raise"])
@pytest.mark.parametrize("steps", [P.wired_keymap(SWAP), P.wired_mode(4), P.lcd_upload(IMG, 2)], ids=["keymap", "mode", "lcd"])
def test_stops_at_every_possible_failure_point(steps, mode):
    for at in range(1, len(steps) + 1):
        if mode == "nack" and not steps[at - 1].ack:
            continue
        b = FakeBoard(fail_at=at, mode=mode)
        k = keyboard(b)
        with pytest.raises(DeviceError):
            k.run(steps)
        assert b.n == at, "something was sent after the failure"
        assert not b.violations
        if at > 1:
            with pytest.raises(Interlock):
                k.run(steps)
            assert b.n == at, "a locked keyboard must stay untouched"


@pytest.mark.parametrize("at", range(1, 22))
def test_wireless_stops_without_echo(at):
    b = FakeBoard(fail_at=at)
    with pytest.raises(DeviceError):
        keyboard(b, "wireless").run(P.wireless_keymap(SWAP))
    assert b.n == at


def test_blocked_command_sends_nothing():
    b = FakeBoard()
    with pytest.raises(Blocked):
        keyboard(b).run([P.Step("feature", bytes([4, 0x99]) + bytes(62), True)])
    assert b.n == 0


def test_wrong_link_blocked():
    b = FakeBoard()
    with pytest.raises(Blocked):
        keyboard(b).run(P.wireless_keymap(SWAP))
    with pytest.raises(Blocked):
        keyboard(b, "wireless").run(P.lcd_upload(IMG, 2))
    assert b.n == 0


def test_vendor_app_interlock():
    b = FakeBoard()
    for s in (P.wired_keymap(SWAP), P.stream_frame(PINK)):
        with pytest.raises(Interlock):
            keyboard(b, interlock=lambda: True).run(s)
    assert b.n == 0


def test_identical_settings_are_not_rewritten():
    b = FakeBoard()
    k = keyboard(b)
    k.run(P.wired_keymap(SWAP))
    n = b.n
    k.run(P.wired_keymap(SWAP))
    assert b.n == n
    k.run(P.wired_keymap({}))
    assert b.n == 2 * n


def test_saves_are_spaced_out():
    b = FakeBoard()
    k = keyboard(b)
    k.run(P.wired_mode(1))
    t = k._clock()
    k.run(P.wired_mode(2))
    assert k._clock() - t >= k.MIN_SAVE_INTERVAL


# ---- identity ----
def entry(**kw):
    d = dict(vendor_id=0x05AC, product_id=0x024F, product_string="Armoury PD75M", manufacturer_string="SONiX",
             release_number=0x0100, interface_number=3, usage_page=0xFF13, usage=1, path=b"cmd")
    return {**d, **kw}


LENS = {b"cmd": (65, 65, 65), b"lcd": (65, 4097, 0), b"rf": (33, 33, 0)}
LCD = entry(interface_number=2, usage_page=0xFF68, usage=0x61, path=b"lcd")
RF = entry(product_string="Armoury PD75M 2.4G", manufacturer_string="(Standard system devices)", release_number=0x138,
           usage_page=0xFF60, usage=0x61, path=b"rf")


def test_finds_both_links():
    assert device.find(lambda: [entry(), LCD, RF], LENS.get) == {
        "wired": {"feature": b"cmd", "block": b"lcd"}, "wireless": {"wireless": b"rf"}}


@pytest.mark.parametrize("bad", [dict(product_string="Apple Keyboard"), dict(manufacturer_string="Apple"),
                                 dict(release_number=0x0101), dict(interface_number=1), dict(usage_page=0xFF59),
                                 dict(path=b"rf")])
def test_lookalikes_ignored(bad):
    assert device.find(lambda: [entry(**bad), LCD], LENS.get) == {}


def test_ambiguous_match_ignored():
    assert device.find(lambda: [entry(), entry(), LCD], LENS.get) == {}


@pytest.mark.parametrize("asked", [0, 1, 300])
def test_real_port_never_waits_forever(asked):
    seen = []

    class Raw:
        def read(self, size, timeout_ms=0):
            seen.append(timeout_ms)
            return []
    port = device.HidPort.__new__(device.HidPort)
    port._d = Raw()
    port.read(33, asked)
    assert seen == [max(1, asked)]


def test_busy_reply_resends_live_command_once_only():
    b = FakeBoard()
    b.busy = 1
    keyboard(b).run(P.stream_frame(PINK))
    assert len(b.live) == 1 and not b.violations and b.n == 11
    b = FakeBoard()
    b.busy = 99
    with pytest.raises(DeviceError):
        keyboard(b).run(P.stream_frame(PINK))
    assert b.n == 2, "no colour data may follow a refused command"


def test_busy_reply_never_resends_a_stored_write():
    b = FakeBoard()
    b.busy = 1
    with pytest.raises(DeviceError):
        keyboard(b).run(P.wired_keymap(SWAP))
    assert b.n == 1
