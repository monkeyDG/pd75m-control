import json
import time

import lcd_reference as ref
import numpy as np
import pytest
from fake import FakeBoard, keyboard, swapped
from PIL import Image
from pd75m import actions, config, effects, guard, macros, packets as P, screen, service
from pd75m.layout import DELETE, INSERT, KEYS, WASD


def test_requested_lighting():
    keys = service.live_keys(config.defaults())
    levels = set()
    for t in range(0, 400):
        f = effects.frame(keys, t / 60)
        assert all(f[h] == (0, 255, 255) for h in WASD)
        for h, (r, g, b) in f.items():
            if h not in WASD:
                assert g == 0 and r == b
                levels.add(r)
        guard.check(P.stream_frame(f))
    assert min(levels) < 10 and max(levels) > 245


def test_every_effect_passes_the_guard():
    for e in effects.EFFECTS:
        for colorful in (0, 1):
            keys = {k.hid: {"effect": e, "color": [255, 255, 255], "colorful": colorful} for k in KEYS}
            for phase in (0, .37, 123.4):
                for bands in (None, (0.0,) * 16, (1.0,) * 16):
                    assert guard.check(P.stream_frame(effects.frame(keys, phase, 1.0, bands))) == "stream"
            assert guard.check(P.wireless_static(effects.still(keys))) == "static"


def test_speed_is_smooth_and_changing_it_never_jumps():
    p = [effects.period(i / 1000) for i in range(1001)]
    assert p[0] == 24 and abs(p[-1] - .6) < 1e-9 and all(0 < a - b < .1 for a, b in zip(p, p[1:]))
    t = [0.0]
    c = effects.Clock(0.0, now=lambda: t[0])
    last = c.phase()
    for i in range(2000):
        t[0] += 0.01
        now = c.phase((i % 101) / 100)
        assert 0 <= now - last <= 0.01 / .6 + 1e-9
        last = now


def test_every_possible_remap_passes_the_guard():
    for k in KEYS:
        for t in KEYS:
            if 4 <= t.hid <= 0xA4 and k.hid != t.hid:
                assert guard.check(P.wired_keymap({k.hid: P.key_record(t.hid)})) == "keymap"


def test_settings_survive_restart_and_damage(tmp_path):
    p = tmp_path / "settings.json"
    c = config.defaults()
    c["lighting"]["speed"] = 0.123
    config.save(c, p)
    assert config.load(p) == c
    config.save(c, p)
    p.write_text("{ damaged")
    assert config.load(p) == c
    p.with_suffix(".bak").unlink()
    assert config.load(p) == config.defaults()


def test_long_gif_matches_the_reference_encoder():
    noise = np.random.default_rng(1)
    frames = [Image.fromarray(noise.integers(0, 256, (128, 128, 3), dtype=np.uint8)) for _ in range(172)]
    delays = [30, 100, 71, 500] * 43
    mine = screen.build(frames, delays)
    assert len(frames) == 172 and guard.check(P.lcd_upload(mine, 2)) == "lcd"
    want = [d[1:] for _, d in ref.wired_stream(ref.build_image(frames, delays), 2)]
    assert [x.data for x in P.lcd_upload(mine, 2)] == want


def test_gif_too_long_rejected(tmp_path):
    ims = [Image.new("RGB", (8, 8), (i % 256, i // 256 * 90, 0)) for i in range(256)]
    ims[0].save(tmp_path / "a.gif", save_all=True, append_images=ims[1:], duration=50)
    with pytest.raises(ValueError):
        screen.load(tmp_path / "a.gif")


def run_service(cfg, board, link, seconds=0.5):
    saves = []
    s = service.Service(cfg, opener=lambda l: keyboard(board, link), finder=lambda: {link: {}},
                        save=lambda c: saves.append(json.dumps(c)))
    s.start()
    time.sleep(seconds)
    s.stop()
    return saves


def test_service_wired_applies_swap_once_then_streams():
    cfg, b = swapped(), FakeBoard()
    run_service(cfg, b, "wired")
    assert b.stored[0x11][464:468].hex() == "02004c00" and b.stored[0x11][476:480].hex() == "02004900"
    assert len(b.live) > 3 and not b.violations
    again = FakeBoard()
    run_service(cfg, again, "wired")
    assert 0x11 not in again.stored and again.live, "stored settings must not be rewritten on every start"


def test_switching_links_does_not_rewrite_the_same_swap():
    cfg, wired, rf = swapped(), FakeBoard(), FakeBoard()
    cfg["wireless"] = "picture"
    run_service(cfg, wired, "wired")
    rf.reply_battery = True
    run_service(cfg, rf, "wireless")
    ops = {d[0] for _, d in rf.log}
    assert 0x10 not in ops and 0x14 in ops and 0x20 in ops
    n = len(rf.log)
    again = FakeBoard()
    run_service(cfg, again, "wireless")
    assert {d[0] for _, d in again.log} == {0x20} and n > 20


def run_with_boards(cfg, boards, seconds):
    opened = []

    def opener(link):
        opened.append(boards[min(len(opened), len(boards) - 1)])
        return keyboard(opened[-1], link)
    s = service.Service(cfg, opener=opener, finder=lambda: {"wired": {}}, save=lambda c: None)
    s.start()
    time.sleep(seconds)
    s.stop()
    return opened


def test_live_lighting_recovers_after_a_usb_glitch():
    good = FakeBoard()
    opened = run_with_boards(config.defaults(), [FakeBoard(fail_at=30, mode="raise"), good], 4)
    assert len(opened) == 2 and good.live


def test_interrupted_save_sends_nothing_more():
    bad = FakeBoard(break_save=True)
    run_with_boards(swapped(), [bad, bad, bad, bad], 5)
    assert bad.n == bad.broke_at and bad.journal.is_set()


def test_old_settings_upgrade_without_losing_anything():
    old = {"version": 1, "live": {"enabled": True, "speed": 1, "brightness": 50, "keys": config.defaults()["lighting"]["keys"]},
           "wireless_lighting": "picture", "remaps": {"73": 76, "76": 73}, "screen": "x.gif", "applied": {"keymap": "abc"}}
    new = config.parse(old)
    assert new["lighting"]["brightness"] == .5 and new["wireless"] == "picture" and new["screen"]["path"] == "x.gif"
    assert new["applied"] == {"keymap": "abc"}
    assert P.key_table(actions.records(new, "base")) == P.key_table({0x49: P.key_record(0x4C), 0x4C: P.key_record(0x49)})


def test_every_offered_action_passes_the_guard_on_both_links():
    offered = [{"type": "key", "hid": h, "mods": m} for h in actions.TARGETS for m in (0, 1, 15)]
    offered += [{"type": "key", "hid": h, "mods": m} for m, h, _ in actions.SHORTCUTS] + [{"type": "off"}]
    offered += [{"type": "media", "code": c} for c in actions.MEDIA] + [{"type": "mouse", "code": list(c)} for c in actions.MOUSE]
    for a in offered:
        assert actions.describe(a)
        for layer in (False, True):
            assert guard.check(P.wired_keymap({0x3A: actions.record(a)}, layer)) == "keymap"
            assert guard.check(P.wireless_keymap({0x3A: actions.record(a)}, layer)) == "keymap"


def test_fn_layer_and_device_settings_stay_untouched_until_changed():
    cfg = swapped()
    assert set(service.stored_jobs(cfg, "wired")) == {"keymap"} == set(service.stored_jobs(cfg, "wireless"))
    cfg["actions"]["fn"] = {"58": {"type": "off"}}
    cfg["device"] = {**cfg["device"], "lock_win": True}
    assert set(service.stored_jobs(cfg, "wired")) == {"keymap", "fnmap", "device"}
    assert "device" not in service.stored_jobs(cfg, "wireless")


def test_macro_table_goes_before_the_keys_that_use_it(supervised):
    cfg = config.defaults()
    ev = macros.clean([[0x0B, True, 20], [0x0B, False, 20]])
    cfg["actions"]["base"] = {"69": {"type": "macro", "mode": 0, "events": ev}}
    jobs = service.stored_jobs(cfg, "wired")
    assert list(jobs) == ["macros", "keymap"]
    for _, steps in jobs.values():
        guard.check(steps)
    assert service.stored_jobs(cfg, "wireless") == {}


def test_dragging_a_stored_setting_writes_once():
    cfg, b = config.defaults(), FakeBoard()
    cfg["lighting"]["source"] = "builtin"
    s = service.Service(cfg, opener=lambda l: keyboard(b, l), finder=lambda: {"wired": {}}, save=lambda c: None)
    s.start()
    for i in range(12):
        cfg["builtin"] = {**cfg["builtin"], "brightness": i % 6}
        s.changed()
        time.sleep(.05)
    time.sleep(service.SETTLE + 1)
    s.stop()
    assert sum(d[:2] == b"\x04\x13" for _, d in b.log) == 1 and not b.violations


def test_lights_fade_when_away():
    cfg, b = config.defaults(), FakeBoard()
    s = service.Service(cfg, opener=lambda l: keyboard(b, l), finder=lambda: {"wired": {}}, save=lambda c: None, away=lambda c: True)
    s.start()
    time.sleep(1)
    s.stop()
    assert not any(b.live[-1][i + j] for i in range(0, 320, 4) for j in (1, 2, 3)) and any(b.live[0][1::4])
