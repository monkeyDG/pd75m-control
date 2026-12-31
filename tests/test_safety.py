"""Regression tests for the adversarial safety review: what happens AROUND an approved command sequence."""
import copy
import subprocess
import sys
import threading
import time

import pytest
from fake import FakeBoard, keyboard, swapped
from pd75m import config, device, guard, macros, packets as P, service
from pd75m.device import DeviceError, Interlock, Journal, Later
from pd75m.guard import Blocked
from pd75m.layout import DELETE, INSERT, KEYS

SWAP = {INSERT: P.key_record(DELETE), DELETE: P.key_record(INSERT)}
PINK = {k.hid: (255, 0, 255) for k in KEYS}
FRAME = P.stream_frame(PINK)
IMG = P.lcd_image([bytes(range(256)) * 128] * 2, [100, 50])
APPROVED = {0x18, 0x11, 0x13, 0x20, 0x02, 0xF0}


def run(cfg, board, secs, find=lambda: {"wired": {}}, **kw):
    s = service.Service(cfg, opener=lambda l: keyboard(board, l, aligned=False), finder=find, save=kw.pop("save", lambda c: None),
                        journal=board.journal, **kw)
    s.start()
    time.sleep(secs)
    return s


# 1. an interrupted save
@pytest.mark.parametrize("at", range(2, 14))
@pytest.mark.parametrize("mode", ["short", "raise"])
def test_restarting_the_app_after_an_interrupted_save_sends_nothing(at, mode):
    b = FakeBoard(fail_at=at, mode=mode)
    with pytest.raises(DeviceError):
        keyboard(b).run(P.wired_keymap(SWAP))
    n, stored = b.n, dict(b.stored)
    for steps in (P.wired_keymap(SWAP), FRAME, P.wired_mode(4), P.lcd_upload(IMG, 2)):
        with pytest.raises(Interlock):
            keyboard(b).run(steps)              # a new object, as after a restart
    assert b.n == n and b.stored == stored


def test_one_missed_scan_does_not_unlock():
    b, scans = FakeBoard(break_save=True), [0]

    def find():
        scans[0] += 1
        return {} if scans[0] == 2 else {"wired": {}}
    run(swapped(), b, 9, find).stop()
    assert scans[0] >= 3 and b.broke_at == b.n > 16 and not b.violations


def test_marker_is_on_disk_before_the_first_byte(tmp_path):
    j, seen = Journal(tmp_path / "interrupted"), []

    class Board(FakeBoard):
        def set_feature(self, d):
            seen.append(j.is_set())
            return super().set_feature(d)
    k = keyboard(Board())
    k.journal = j
    k.run(P.wired_keymap(SWAP))
    assert all(seen) and len(seen) == 13 and not j.is_set()
    assert not Journal(tmp_path / "interrupted").is_set()


def test_nothing_is_sent_if_the_marker_cannot_be_written():
    b = FakeBoard()
    b.journal.set = lambda text: (_ for _ in ()).throw(PermissionError("disk"))
    with pytest.raises(DeviceError):
        keyboard(b).run(P.wired_keymap(SWAP))
    assert b.n == 0


def test_recovery_after_the_user_restarted_the_keyboard():
    b = FakeBoard(break_save=True)
    s = run(swapped(), b, 4.5)
    assert s.interrupted
    b.want, b.op, b.break_save = 0, None, False     # power cycle
    s.confirm_restarted()
    time.sleep(5)
    s.stop()
    assert b.stored[0x11] == P.key_table(SWAP) and not b.violations and not s.interrupted and b.live


# 2. an interrupted live frame
@pytest.mark.parametrize("names", ["command", "input"])
@pytest.mark.parametrize("at", range(1, 11))
@pytest.mark.parametrize("red", [0xFF, 0x72, 0x11])
def test_after_a_broken_live_frame_no_data_runs_as_a_command(names, at, red):
    b = FakeBoard(fail_at=at, mode="short", names=names)
    with pytest.raises(DeviceError):
        keyboard(b).run(FRAME)
    b.ran.clear()
    save = P.wired_mode(4, (red, 0, 255))
    k = keyboard(b, aligned=False)
    with pytest.raises(Interlock):
        k.run(save)                             # refused until a live frame went through
    for _ in range(12):
        try:
            k.run(FRAME)
            break
        except DeviceError:
            assert not b.stored
    k.run(save)
    assert set(b.ran) <= APPROVED and b.stored[0x13][:4] == bytes([4, red, 0, 255])


def test_a_failed_live_frame_withdraws_the_permission_to_save():
    b = FakeBoard(fail_at=5, mode="raise")
    k = keyboard(b)
    with pytest.raises(DeviceError):
        k.run(FRAME)
    with pytest.raises(Interlock):
        k.run(P.wired_keymap(SWAP))
    assert b.n == 5


def test_a_reply_to_another_command_stops_before_any_data():
    b = FakeBoard()
    b.want = 4                                  # still waiting for old data
    with pytest.raises(DeviceError):
        keyboard(b).run(P.wired_keymap(SWAP))
    assert b.n == 1 and not b.stored


# 3. two programs
def test_only_one_process_can_become_the_writer():
    code = "from pd75m import device; device.claim_writer(); device.claim_writer(); print('claimed', flush=True); input()"
    try:
        device.claim_writer()
    except Interlock:
        pytest.skip("PD75M Control is running and holds the claim")
    root = device.Path(device.__file__).parents[1]
    p = subprocess.run([sys.executable, "-c", code], cwd=root, input="\n", capture_output=True, text=True, timeout=20)
    assert "claimed" not in p.stdout and "already running" in p.stderr


# 4. quitting
def test_stop_waits_for_an_upload_to_finish():
    cfg, b = config.defaults(), FakeBoard()

    class Slow(FakeBoard):
        def write(self, d):
            time.sleep(.1)
            return super().write(d)
    b = Slow()
    s = run(cfg, b, 2)
    got = []
    s.upload(IMG, got.append)
    time.sleep(.6)
    assert s.saving
    s.stop()
    assert got == [None] and b.lcd[:len(IMG)] == IMG and b.blocks == 0 and not s.alive


# 5. vendor app started late
def test_vendor_app_started_during_the_wait_blocks_the_save():
    b, on = FakeBoard(), [False]
    k = keyboard(b, interlock=lambda: on[0])
    k.run(P.wired_mode(1))
    n, plain = b.n, k._sleep
    k._sleep = lambda s: (on.__setitem__(0, True), plain(s))
    with pytest.raises(Interlock):
        k.run(P.wired_mode(2))
    assert b.n == n and not b.journal.is_set()


def test_vendor_app_started_during_an_upload_stops_and_locks():
    b, on = FakeBoard(), [False]
    k = keyboard(b, interlock=lambda: on[0])
    big = P.lcd_image([bytes(32768)] * 40, [100] * 40)

    def progress(i, n):
        on[0] = on[0] or i == 100
        k._sleep(.05)
    with pytest.raises(Interlock):
        k.run(P.lcd_upload(big, 2), progress=progress)
    assert 100 <= b.n <= 125 and b.journal.is_set()


# 6. a loose cable
def test_a_save_that_drops_the_connection_is_not_retried():
    tries, gone = [], [False]

    class Loose(FakeBoard):
        def set_feature(self, d):
            if self.op == 0x11 and not self.want and d[:2] == b"\x04\x02":
                tries.append(1)
                gone[0] = True
                raise OSError("device gone")
            return super().set_feature(d)
    b = Loose()

    def find():
        if gone[0]:
            gone[0] = False
            return {}
        return {"wired": {}}
    run(swapped(), b, 11, find).stop()
    assert len(tries) == 1


# 7 and 11. untested or unproven values
@pytest.mark.parametrize("steps", [
    P.wired_macros(macros.table([macros.clean([[11, 1, 20]])])), P.wired_clock(__import__("datetime").datetime(2026, 12, 31)),
    P.wired_keymap({INSERT: b"\x06\0\0\0"}), P.wired_keymap({INSERT: P.key_record(0x66)})], ids=["macros", "clock", "macro key", "power key"])
def test_untested_features_are_refused(steps):
    with pytest.raises(Blocked):
        guard.check(steps)


def test_backup_with_a_macro_is_refused_while_macros_are_off():
    c = config.defaults()
    c["actions"]["base"]["69"] = {"type": "macro", "mode": 0, "events": macros.clean([[11, True, 20]])}
    with pytest.raises(ValueError):
        config.parse(c, strict=True)
    assert "69" not in config.parse(c)["actions"]["base"]


def test_every_builtin_option_combination_is_sent_only_as_proven():
    for mode in range(20):
        for direction in range(4):
            for colorful in (False, True):
                for steps in (P.wired_mode(mode, (1, 2, 3), colorful, 5, 3, direction), P.wireless_mode(mode, (1, 2, 3), colorful, 5, 3, direction)):
                    assert guard.check(steps) == "mode"


@pytest.mark.parametrize("at,value", [(0, 0), (11, 3), (11, 1), (8, 2)])
def test_mode_values_that_do_not_belong_together_are_refused(at, value):
    s = P.wired_mode(4, (255, 0, 255))
    d = bytearray(s[2].data)
    d[at] = value
    with pytest.raises(Blocked):
        guard.check(s[:2] + [P.Step("feature", bytes(d))] + s[3:])


# 8. 2.4G
def test_lost_first_echo_locks_wireless_saves():
    b = FakeBoard(fail_at=1)
    with pytest.raises(DeviceError):
        keyboard(b, "wireless").run(P.wireless_keymap(SWAP))
    with pytest.raises(Interlock):
        keyboard(b, "wireless").run(P.wireless_keymap(SWAP))
    assert b.n == 1


# 9. display errors
def test_a_display_error_does_not_cut_a_save_short():
    b = FakeBoard()

    def boom(i, n):
        raise RuntimeError("window is gone")
    keyboard(b).run(P.lcd_upload(IMG, 2), progress=boom)
    assert b.lcd[:len(IMG)] == IMG and not b.journal.is_set()


# 10. damaged settings
def damage(**at):
    def f(c):
        for path, v in at.items():
            d, keys = c, path.split("__")
            for k in keys[:-1]:
                d = d[k]
            d[keys[-1]] = v
    return f


BAD = [damage(lighting__brightness=9), damage(lighting__speed="x"), damage(lighting__speed=float("nan")), damage(lighting__keys__4={"effect": "zz", "color": [1, 2, 3]}),
       damage(lighting__keys__4={"effect": "static", "color": [-5, 0, 0]}), damage(actions__base={"999": {"type": "off"}}),
       damage(actions__base={"73": {"type": "key", "hid": 0x66, "mods": 0}}), damage(actions__base=[1]), damage(device__sleep=9), damage(device__lock_win=2),
       damage(builtin__mode=99), damage(builtin__color="red"), damage(applied=[]), damage(scenes=[{"name": 1}]), damage(lighting=5), damage(away=None), damage(wireless="x")]


@pytest.mark.parametrize("i", range(len(BAD)))
def test_damaged_settings_are_repaired_and_refused_as_a_backup(i):
    c = copy.deepcopy(config.defaults())
    BAD[i](c)
    try:
        fixed = config.parse(c)
    except (ValueError, KeyError, TypeError, AttributeError):
        fixed = config.defaults()               # what load() does
    for link in ("wired", "wireless"):
        for _, steps in service.stored_jobs(fixed, link).values():
            guard.check(steps)
    guard.check(P.stream_frame(service.effects.frame(service.live_keys(fixed), 1.0, fixed["lighting"]["brightness"])))
    with pytest.raises((ValueError, KeyError, TypeError, AttributeError)):
        config.parse(c, strict=True)


def test_worker_survives_an_unexpected_error():
    cfg, b, said = config.defaults(), FakeBoard(), []
    good, cfg["lighting"] = cfg["lighting"], cfg["lighting"]
    s = run(cfg, b, .5, on_status=lambda **k: said.append(k.get("message")))
    cfg["lighting"] = {**good, "keys": {"4": {"effect": "static", "color": None}}}
    time.sleep(.5)
    cfg["lighting"] = good
    n = len(b.live)
    time.sleep(3.5)
    alive = s.alive
    s.stop()
    assert alive and any(said) and len(b.live) > n and not b.violations


# wear
def test_saves_per_hour_are_limited_but_lighting_continues():
    b = FakeBoard()
    k = keyboard(b)
    for i in range(Journal.MAX_PER_HOUR):
        k.run(P.wired_mode(1 + i % 5))
    with pytest.raises(Later):
        k.run(P.wired_mode(9))
    k.run(FRAME)
    assert not b.journal.is_set() and b.live


def test_resend_writes_again_only_when_asked():
    b = FakeBoard()
    k = keyboard(b)
    k.run(P.wired_keymap(SWAP))
    n = b.n
    k.run(P.wired_keymap(SWAP))
    assert b.n == n
    k.forget()
    k.run(P.wired_keymap(SWAP))
    assert b.n == 2 * n


def test_wireless_layers_do_not_displace_each_other():
    b = FakeBoard()
    k = keyboard(b, "wireless")
    for _ in range(2):
        k.run(P.wireless_keymap(SWAP))
        k.run(P.wireless_keymap(SWAP, fn=True))
    assert b.n == 42
