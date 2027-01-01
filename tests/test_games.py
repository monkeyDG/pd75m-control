"""Game effects: soft, short, never stored; keys are only looked at while the game is in front."""
import json
import os
import socket
import struct
import threading
import time

import pytest
from pd75m import config, effects, games, guard, live, packets as P, service
from pd75m.layout import KEYS, WASD


class Now:
    t = 100.0

    def __call__(self):
        return self.t


BASE = {k.hid: (255, 0, 255) for k in KEYS} | {h: (0, 255, 255) for h in WASD}


def play(event, start=(300, 200), fps=60):
    now = Now()
    o = games.Overlay(now)
    assert o.fire(event, start)
    out = []
    while o.busy:
        out.append(o.apply(BASE))
        now.t += 1 / fps
    return out, o


@pytest.mark.parametrize("event", games.EVENTS)
def test_effects_are_soft_and_end_with_the_normal_picture(event):
    frames, o = play(event)
    assert o.apply(BASE) is BASE and any(f != BASE for f in frames)
    assert all(f[h] == BASE[h] for f in frames for h in WASD)
    for f in frames:
        guard.check(P.stream_frame(f))
    for hid in BASE:        # each key goes there and back once: no blinking
        s = [BASE[hid]] + [f[hid] for f in frames] + [BASE[hid]]
        away = [sum(abs(a - b) for a, b in zip(c, BASE[hid])) for c in s]
        turns = [d for d in (b - a for a, b in zip(away, away[1:])) if abs(d) > 6]
        assert sum((a > 0) != (b > 0) for a, b in zip(turns, turns[1:])) <= 1, hid


def test_the_ultimate_reaches_every_other_key_and_the_others_stay_smaller():
    wave, ring = (play(e, games.CENTER[games.HID["Z"]])[0] for e in ("ultimate", "tactical"))
    heal = play("heal", games.CENTER[games.HID["T"]])[0]
    touched = lambda fs: {h for f in fs for h in f if f[h] != BASE[h]}
    assert touched(wave) == set(BASE) - set(WASD)
    assert 3 < len(touched(ring)) < 40 < len(touched(heal)) < len(touched(wave))
    seen = {h: next(i for i, f in enumerate(heal) if f[h] != BASE[h]) for h in touched(heal)}     # it starts at the key itself
    assert min(seen, key=seen.get) == games.HID["T"] and seen[games.HID["5"]] < seen[games.HID["1"]]


def test_hammering_a_key_never_strobes():
    now = Now()
    o, n = games.Overlay(now), 0
    for _ in range(600):        # 10 s of pressing Z sixty times a second
        n += o.fire("ultimate")
        now.t += 1 / 60
    assert n <= 4
    assert o.fire("tactical") and not o.fire("tactical", force=True)


def test_brightness_is_respected():
    now = Now()
    o = games.Overlay(now)
    o.fire("ultimate", (300, 200))
    now.t += .5
    f = o.apply({h: (0, 0, 0) for h in BASE}, .2)
    assert 0 < max(max(c) for c in f.values()) <= 51


def test_effects_are_never_part_of_what_is_stored():
    c = config.defaults()
    c["wireless"] = "picture"
    s = service.Service(c, save=lambda c: None)
    before = {l: {k: v[0] for k, v in service.stored_jobs(c, l).items()} for l in ("wired", "wireless")}
    s.overlay.fire("ultimate")
    time.sleep(.1)
    assert s.frame() and {l: {k: v[0] for k, v in service.stored_jobs(c, l).items()} for l in ("wired", "wireless")} == before


def test_every_key_can_be_chosen():
    g = config.defaults()["games"]
    for e in games.EVENTS:
        for n in games.key_names(e):
            w = games.watched({**g, "ultimate": "", "tactical": "", "heal": "", e: n})
            assert len(w) == (0 if not n else 6 if n == games.HEALS else 1)
    assert set(games.HID) >= set("ZQ1") and all(h in games.CENTER for h in games.HID.values())


def watch(title, presses, secs=.6, g=None):
    fired, looked = [], []
    state = {"title": title}

    def down(vk):
        looked.append(vk)
        return presses(vk, len(looked))
    w = games.Watcher(lambda: g or config.defaults()["games"], lambda e, s: fired.append(e), title=lambda: state["title"], down=down, look=.02, poll=.002)
    w.start()
    time.sleep(secs)
    w.stop()
    assert not w._thread.is_alive()
    return fired, looked


def test_no_key_is_looked_at_unless_apex_is_in_front():
    for t in ("Discord", "", "Apex Legends - YouTube - Chrome"):
        fired, looked = watch(t, lambda vk, n: True, .15)
        assert not fired and not looked


def test_only_chosen_keys_and_only_new_presses_count():
    fired, looked = watch("Apex Legends", lambda vk, n: vk == ord("Z"))                 # held since before the game
    assert not fired and set(looked) <= {ord(c) for c in "ZQ456789"}
    fired, _ = watch("Apex Legends", lambda vk, n: vk == ord("Q") and n > 200)          # pressed later, then held
    assert fired == ["tactical"]


def test_settings_are_checked():
    c = config.defaults()
    c["games"] = {"apex": True, "ultimate": "F24", "tactical": "Mouse 4", "heal": 7, "live_test": "yes"}
    g = config.parse(c)["games"]
    assert g == {"apex": True, "ultimate": "Z", "tactical": "Mouse 4", "heal": "4 to 9", "live_test": False}
    old = config.defaults()
    del old["games"]            # settings from before this feature
    assert config.parse(old, strict=True)["games"] == config.defaults()["games"]


# ---- LiveAPI test listener ----
def client(port, origin=None):
    s = socket.create_connection(("127.0.0.1", port), 3)
    s.sendall(("GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
               + (f"Origin: {origin}\r\n" if origin else "") + "\r\n").encode())
    return s


def send(s, data, op=1, fin=True):
    n, m = len(data), os.urandom(4)
    size = bytes([128 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 else b"\xff" + struct.pack(">Q", n)
    s.sendall(bytes([(128 if fin else 0) | op]) + size + m + bytes(x ^ m[i & 3] for i, x in enumerate(data)))


def until(test):
    end = time.time() + 4
    while time.time() < end and not test():
        time.sleep(.01)
    return test()


@pytest.fixture
def listener(tmp_path):
    l = live.Listener(port=0, log=tmp_path / "t.json", clock=lambda: "12:00")
    l.start()
    yield l
    l.stop()


def test_counts_kinds_and_keeps_nothing_else(listener):
    s = client(listener._port)
    assert b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in s.recv(500)       # the example in the WebSocket standard
    send(s, json.dumps({"timestamp": 1, "category": "playerDamaged", "victim": {"name": "SECRETNAME", "pos": {"x": 1}}}).encode())
    send(s, b'{"category":', fin=False)
    send(s, b'"init"}', op=0)
    send(s, b"\n\x30type.googleapis.com/rtech.liveapi.PlayerUltimateCharged\x12\x01", op=2)
    send(s, b"hi", op=9)
    assert until(lambda: sum(listener.total.values()) == 3) and s.recv(10) == b"\x8a\x02hi"
    assert listener.total == {"playerDamaged": 1, "init": 1, "PlayerUltimateCharged": 1}
    s.close()
    assert until(lambda: not listener.connected) and "SECRET" not in listener._log.read_text()
    s = client(listener._port)                  # the game may reconnect
    assert until(lambda: listener.connected)
    s.close()


def test_web_pages_and_nonsense_are_refused(listener):
    s = client(listener._port, "https://example.com")
    assert s.recv(100) == b"" and not listener.connected
    s = socket.create_connection(("127.0.0.1", listener._port), 3)
    s.sendall(b"x" * 9000)
    s.settimeout(3)
    try:
        assert s.recv(10) == b""
    except ConnectionError:
        pass
    s = client(listener._port)
    s.recv(500)
    s.sendall(b"\x81\xff" + struct.pack(">Q", 1 << 40) + b"abcd")
    try:
        assert s.recv(10) == b""
    except ConnectionError:
        pass
    s = client(listener._port)
    assert until(lambda: listener.connected)


def test_a_taken_port_is_reported_and_stop_is_quick(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as busy:
        l = live.Listener(port=busy.getsockname()[1], log=tmp_path / "x")
        l.start()
        assert "in use" in l.error
    l = live.Listener(port=0, log=tmp_path / "x")
    l.start()
    s = client(l._port)
    until(lambda: l.connected)
    t = time.monotonic()
    l.stop()
    assert time.monotonic() - t < 1.5
    s.close()


def test_launch_options_never_let_anything_control_the_game():
    assert "+cl_liveapi_allow_requests 0" in live.LAUNCH and "127.0.0.1" in live.LAUNCH
