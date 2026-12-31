"""Someone who just installed the app must not find anything stored on their keyboard that they did not ask for."""
import time

from fake import FakeBoard, keyboard
from pd75m import config, packets as P, service
from pd75m.layout import DELETE, INSERT


def test_a_new_user_gets_no_stored_changes():
    for link in ("wired", "wireless"):
        assert service.stored_jobs(config.defaults(), link) == {}


def test_first_start_sends_only_live_lighting():
    b = FakeBoard()
    s = service.Service(config.defaults(), opener=lambda l: keyboard(b, l), finder=lambda: {"wired": {}},
                        save=lambda c: None, journal=b.journal)
    s.start()
    time.sleep(.6)
    s.stop()
    assert b.live and not b.stored and not b.violations


def test_resetting_the_last_changed_key_is_still_stored():
    cfg = config.defaults()
    cfg["actions"]["base"] = {str(INSERT): {"type": "key", "hid": DELETE, "mods": 0}}
    cfg["applied"] = {"keymap": service.stored_jobs(cfg, "wired")["keymap"][0]}
    cfg["actions"]["base"] = {}
    fingerprint, steps = service.stored_jobs(cfg, "wired")["keymap"]
    assert fingerprint != cfg["applied"]["keymap"] and steps == P.wired_keymap({})
