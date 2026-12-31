"""Regression tests for the second safety review."""
import copy
import json
import time

import pytest
from fake import FakeBoard, keyboard
from pd75m import config, device, guard, packets as P, service
from pd75m.device import DeviceError, Interlock, Journal
from pd75m.layout import DELETE, INSERT, KEYS

A = {str(INSERT): {"type": "key", "hid": DELETE, "mods": 0}}
FRAME = P.stream_frame({k.hid: (255, 0, 255) for k in KEYS})
IMG = P.lcd_image([bytes(range(256)) * 128] * 2, [100, 50])
APPROVED = {0x18, 0x11, 0x13, 0x20, 0x02, 0xF0, 0x72}


def cfg(**kw):
    c = config.defaults()
    c["actions"]["base"] = copy.deepcopy(A)
    c.update(kw)
    return c


def make(board, c=None, find=lambda: {"wired": {}}, opener=None, **kw):
    kw.setdefault("save", lambda c: None)
    return service.Service(c or cfg(), opener=opener or (lambda l: keyboard(board, l, aligned=False)), finder=find, journal=board.journal, **kw)


def until(test, secs=8):
    end = time.time() + secs
    while time.time() < end:
        if test():
            return True
        time.sleep(.005)
    return False


def test_a_normal_save_or_upload_never_shows_the_interrupted_warning():
    b, seen = FakeBoard(), []
    s = make(b)
    real = b.set_feature, b.write
    b.set_feature = lambda d: (seen.append((s.saving, s.interrupted)), real[0](d))[1]
    b.write = lambda d: (seen.append((s.saving, s.interrupted)), real[1](d))[1]
    done = []
    s.upload(IMG, done.append)
    s.start()
    assert until(lambda: done and 0x11 in b.stored)
    s.stop()
    assert done == [None] and any(x for x, _ in seen) and not any(y for _, y in seen) and not b.journal.is_set()


def test_the_warning_stays_off_between_the_last_byte_and_the_cleared_marker():
    b = FakeBoard()
    k, seen = keyboard(b), []
    clear = b.journal.clear
    b.journal.clear = lambda: (seen.append(k.saving), clear())
    k.run(P.wired_keymap({}))
    assert seen == [True] and not k.saving


def test_i_did_that_during_an_upload_does_not_unlock_a_later_failure():
    b = FakeBoard()
    s = make(b, config.defaults())
    real = b.write

    def write(d):
        s.confirm_restarted()           # pressed at every single block
        if b.blocks == 3:
            raise OSError("unplugged")
        return real(d)
    b.write = write
    done = []
    s.upload(IMG, done.append)
    s.start()
    assert until(lambda: done)
    n = b.n
    time.sleep(2.5)
    s.stop()
    assert done[0] and b.journal.is_set() and b.n == n


@pytest.mark.parametrize("names", ["command", "input"])
@pytest.mark.parametrize("red", [0x17, 0xFF, 0x18])
def test_a_save_after_another_program_left_data_owed(names, red):
    for owed in range(0, 256):
        b = FakeBoard(names=names)
        k = keyboard(b, aligned=False)
        k.run(FRAME)                    # aligned; then another writer dies in the middle of something
        b.want, b.op = owed, 0x20 if owed else None
        b.ran.clear()
        try:
            k.run(P.wired_mode(4, rgb=(red, 0, 255)))
        except (DeviceError, Interlock):
            pass
        assert set(b.ran) <= APPROVED, (owed, [hex(x) for x in b.ran])
        b.ran.clear()


def test_seeing_the_vendor_app_withdraws_the_proof():
    b, on = FakeBoard(), [False]
    k = keyboard(b, interlock=lambda: on[0], aligned=False)
    k.run(FRAME)
    on[0] = True
    with pytest.raises(Interlock):
        k.run(P.wired_mode(4))
    on[0] = False
    with pytest.raises(Interlock):
        k.run(P.wired_mode(4))
    assert not b.stored and not b.journal.is_set()


def test_every_cable_save_starts_with_a_fresh_live_frame():
    b = FakeBoard()
    k = keyboard(b, aligned=False)
    k.run(FRAME)
    for mode in (4, 7):
        b.ran.clear()
        k.run(P.wired_mode(mode))
        assert b.ran[:2] == [0x20, 0x02] and b.ran.index(0x18) >= 2


def test_going_back_after_a_broken_save_stores_it_again():
    b, c = FakeBoard(), cfg()
    c["applied"] = {"keymap": service.stored_jobs(c, "wired")["keymap"][0]}
    s = make(b, c)
    s.start()
    assert until(lambda: b.live)
    real, armed = b.set_feature, [True]

    def fail(d):
        if armed[0] and b.op == 0x11 and b.want == 4:
            raise OSError("unplugged")
        return real(d)
    b.set_feature = fail
    s.changed({**c, "actions": {"base": {}, "fn": {}}})
    assert until(lambda: s.interrupted)
    b.want, b.op, armed[0] = 0, None, False         # the user power-cycles
    s.changed({**s.cfg, "actions": c["actions"]})
    s.confirm_restarted()
    assert until(lambda: 0x11 in b.stored)
    s.stop()
    assert s.cfg["applied"] == c["applied"] and not b.violations


def test_what_one_link_stored_is_forgotten_by_the_other():
    b, boards = FakeBoard(), {}
    c = cfg()
    s = make(b, c)
    s._boards = {l: keyboard(b, l) for l in ("wired", "wireless")}
    s._changed_at = -1e9
    first, other = c["actions"], {"base": {}, "fn": {}}
    b.read = (lambda real: lambda n, t: (lambda r: r[:3] + b"\x50" + r[4:] if r and r[0] == 0x20 else r)(real(n, t)))(b.read)
    s._apply_stored("wireless")
    c["actions"] = other
    s._apply_stored("wired")
    c["actions"] = first
    n = len(b.log)
    s._apply_stored("wireless")
    assert len(b.log) - n >= 21


def test_a_sleeping_24g_keyboard_does_not_lock_anything():
    b, awake = FakeBoard(), [True]
    real = b.write

    def write(d):
        if not awake[0]:
            b.log.append(("lost", d))
            return True
        return real(d[:3] + b"\x50" + d[4:] if d[0] == 0x20 else d)
    b.write = write
    s = make(b, cfg(applied={"keymap": "x"}), lambda: {"wireless": {}})
    s._changed_at = time.monotonic() + 1.5
    s.start()
    assert until(lambda: s._level is not None)
    awake[0] = False
    time.sleep(4)
    assert not b.journal.is_set() and not any(d[0] == 0x10 for _, d in b.log)
    s._stop.set()
    s.stop()


def test_one_lost_wireless_packet_does_not_lock_but_a_broken_table_does():
    for steps, locked in ((P.wireless_mode(4), False), (P.wireless_keymap({}), True)):
        b = FakeBoard()
        b.write = lambda d: True
        with pytest.raises(DeviceError):
            keyboard(b, "wireless").run(steps)
        assert b.journal.is_set() is locked


def test_live_lighting_comes_back_after_a_long_silence(monkeypatch):
    monkeypatch.setattr(service, "RETRY", 2)
    monkeypatch.setattr(service, "MAX_FAULTS", 2)
    b = FakeBoard(fail_at=None)
    real, dead = b.set_feature, [True]
    b.set_feature = lambda d: False if dead[0] else real(d)
    s = make(b, config.defaults())
    s.start()
    assert until(lambda: s._faults >= 2)
    dead[0] = False
    assert until(lambda: len(b.live) > 5) and s._faults == 0
    s.stop()


def test_resend_never_waits_for_an_upload():
    b = FakeBoard()
    s = make(b)
    s._boards = {"wired": keyboard(b)}
    import threading
    go, held = threading.Event(), threading.Event()

    def hold():
        with s._boards["wired"]._lock:
            held.set()
            go.wait(5)
    t = threading.Thread(target=hold)
    t.start()
    held.wait()
    t0 = time.monotonic()
    s.resend()
    assert time.monotonic() - t0 < .2
    go.set()
    t.join()


def test_the_hourly_limit_does_not_scan_thirty_times_a_second():
    b, scans = FakeBoard(), [0]
    b.journal.saves = [0.0] * 60

    def lock():
        scans[0] += 1
        return False
    s = make(b, opener=lambda l: keyboard(b, l, interlock=lock, aligned=False))
    said = []
    s.on_status = lambda **k: said.append(k)
    s.start()
    time.sleep(3)
    s.stop()
    assert len(b.live) > 20 and not b.stored and sum("saving" in x for x in said) == 1 and scans[0] < 12


def test_a_full_disk_leaves_no_false_alarm(tmp_path, monkeypatch):
    j = Journal(tmp_path / "interrupted")
    monkeypatch.setattr(device.os, "fsync", lambda f: (_ for _ in ()).throw(OSError("disk full")))
    b = FakeBoard()
    k = keyboard(b)
    k.journal = j
    with pytest.raises(Interlock):
        k.run(P.wired_mode(4))
    assert not j.is_set() and b.n == 0 and not k.saving


def test_clearing_the_marker_is_retried(tmp_path, monkeypatch):
    j, n, real = Journal(tmp_path / "interrupted"), [0], device.Path.unlink
    j.set("x")

    def unlink(self, **k):
        n[0] += 1
        if n[0] < 4:
            raise PermissionError
        return real(self, **k)
    monkeypatch.setattr(device.Path, "unlink", unlink)
    j.clear()
    assert not j.is_set()


def test_a_dongle_that_cannot_be_opened_does_not_stop_the_cable():
    b = FakeBoard()

    def opener(l):
        if l == "wireless":
            raise DeviceError("busy")
        return keyboard(b, l, aligned=False)
    s = make(b, config.defaults(), lambda: {"wireless": {}, "wired": {}}, opener)
    s.start()
    assert until(lambda: len(b.live) > 3)
    s.stop()


@pytest.mark.parametrize("text", ['{"version":1,"lighting":{"brightness":1e999}}', '{"version":1,"brightness":' + "9" * 400 + '}', "[" * 200000])
def test_a_damaged_settings_file_never_stops_the_app(tmp_path, text):
    p = tmp_path / "settings.json"
    p.write_text(text)
    assert config.load(p)["version"] == config.VERSION
