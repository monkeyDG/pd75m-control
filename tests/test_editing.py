"""Copy, paste, swap, undo and the action list: quick to use, one save per edit, nothing the keyboard could not store."""
import copy
import os
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from fake import FakeBoard, keyboard
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pd75m import actions, app as A, config, effects, guard, packets as P, service
from pd75m.layout import KEYS

KEY = {actions.key_name(k.hid): k.hid for k in KEYS}
W_, A_, Q_, E_ = (KEY[n] for n in "WAQE")
INS, DEL, CAPS_, ESC, FN = KEY["Insert"], KEY["Delete"], KEY["Caps"], KEY["Esc"], A.FN
SHIFT_L, SHIFT_R, ALT_L, WIN_L = 0xE1, 0xE5, 0xE2, 0xE3
OFF, MUTE = {"type": "off"}, {"type": "media", "code": 0xE2}
NONE, CONTROL = Qt.NoModifier, Qt.ControlModifier


def key(hid, mods=0):
    return {"type": "key", "hid": hid, "mods": mods}


class NoKeyboard:
    """Stands in for the worker: counts how often something has to be stored."""
    interrupted = uploading = saving = False
    overlay = SimpleNamespace(fire=lambda *a, **k: None)

    def __init__(self, cfg, **_):
        self.cfg, self.saves = cfg, 0

    def frame(self):
        return effects.frame(service.live_keys(self.cfg), 0)

    def changed(self):
        self.saves += 1


@pytest.fixture(scope="module")
def qt():
    QQuickStyle.setStyle("Basic")
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def b(qt, monkeypatch):
    monkeypatch.setattr(config, "save", lambda *a, **k: None)
    b = A.Backend(config.defaults(), service_cls=NoKeyboard)
    b.said = []
    b.toast.connect(b.said.append)
    yield b
    b._save_timer.stop()
    b.setVisible(False)


def base(b, layer="base"):
    return {int(h): a for h, a in b.cfg["actions"][layer].items()}


def lights(b):
    return b.cfg["lighting"]["keys"]


# ---- the settings side ----
def test_a_paste_on_twenty_keys_is_one_save(qt, monkeypatch):
    monkeypatch.setattr(config, "save", lambda *a, **k: None)
    board = FakeBoard()
    b = A.Backend(config.defaults(), service_cls=lambda cfg, **k: service.Service(
        cfg, opener=lambda l: keyboard(board, l), finder=lambda: {"wired": {}}, save=lambda c: None, journal=board.journal))
    b.service.start()
    try:
        b.copyKeys("base", [A_])
        b.pasteKeys("base", [k.hid for k in KEYS if k.hid not in (A_, FN)][:20])
        time.sleep(service.SETTLE + 1.5)
    finally:
        b.service.stop()
        b._save_timer.stop()
    assert sum(d[:2] == b"\x04\x11" for _, d in board.log) == 1 and 0x27 not in board.ran and not board.violations
    assert len(base(b)) == 20


@pytest.mark.parametrize("layer", ["base", "fn"])
def test_every_edit_passes_the_guard(b, layer):
    def check():
        records = actions.records(b.cfg, layer)
        for build in (P.wired_keymap, P.wireless_keymap):
            assert guard.check(build(records, fn=layer == "fn")) == "keymap"
    every = [k.hid for k in KEYS]
    for a in [c["action"] for c in b.findActions("")]:
        b.setActions(layer, [Q_], a, False)
        b.copyKeys(layer, [Q_])
        b.pasteKeys(layer, every)
        check()
    for source in every:
        for target in (A_, SHIFT_L, FN, INS):
            for duplicate in (False, True):
                b.cfg["actions"] = {"base": {}, "fn": {}}
                b.dropKey(layer, source, target, duplicate)
                b.dropKey(layer, target, source, duplicate)
                check()
    b.resetKeys(layer, every)
    assert not base(b, layer)
    check()


def test_undo_steps(b):
    before = copy.deepcopy(lights(b))
    b.copyKeys("light", [W_])
    b.pasteKeys("light", [Q_])
    one = copy.deepcopy(lights(b))
    b.pasteKeys("light", [E_])
    assert len(b._undo) == 2, "two quick pastes are two steps"
    for i in range(20):
        b.paint([A_], {"color": f"#0000{i:02x}"})
    assert len(b._undo) == 3, "dragging a color is one step"
    b.undo(), b.undo()
    assert lights(b) == one
    b.undo()
    assert lights(b) == before
    b.redo()
    assert lights(b) == one
    b.pasteKeys("light", [KEY["R"]])
    now = copy.deepcopy(lights(b))
    b.redo()
    assert lights(b) == now, "a new edit ends redo"


def test_a_copy_is_independent(b):
    b.setActions("base", [Q_], MUTE, False)
    b.copyKeys("base", [Q_])
    b.pasteKeys("base", [E_, W_])
    b.setActions("base", [E_], OFF, False)
    assert base(b) == {Q_: MUTE, W_: MUTE, E_: OFF}
    b.pasteKeys("base", [A_])
    assert base(b)[A_] == MUTE
    b.copyKeys("light", [W_])
    b.pasteKeys("light", [Q_, E_])
    b.paint([Q_], {"color": "#010203"})
    assert lights(b)[str(E_)]["color"] == lights(b)[str(W_)]["color"] == [0, 255, 255]


def test_copy_and_paste_explain_themselves(b):
    b.pasteKeys("light", [Q_])
    b.copyKeys("light", [W_, Q_])
    b.copyKeys("base", [FN])
    b.copyKeys("fn", [Q_])
    assert b.said == ["Nothing copied yet", "Those keys differ. Select one to copy.", "Fn: nothing to copy", "Q: nothing to copy"] and not b.clipKind
    b.copyKeys("light", [W_, A_])
    b.pasteKeys("base", [Q_])
    assert b.said[-2:] == ["Copied lighting of 2 keys", "Copied lighting goes on the Lighting page"]
    b.copyKeys("base", [A_])
    b.pasteKeys("light", [Q_])
    assert b.said[-1] == "A copied action goes on the Keys page" and not b._undo and not b.service.saves


def test_bulk_edits_spare_the_fn_key(b):
    b.setActions("base", [Q_, FN], OFF, False)
    b.copyKeys("base", [Q_])
    b.pasteKeys("base", [E_, FN])
    assert set(base(b)) == {Q_, E_} and b.service.saves == 2


def test_swap_and_drop(b):
    b.dropKey("base", INS, DEL, False)
    assert base(b) == {INS: key(DEL), DEL: key(INS)} and b.service.saves == 1 and len(b._undo) == 1
    b.dropKey("base", INS, DEL, False)
    assert not base(b)
    b.dropKey("base", ESC, CAPS_, True)
    assert base(b) == {CAPS_: key(ESC)}
    saves = b.service.saves
    b.dropKey("base", FN, Q_, False), b.dropKey("base", Q_, FN, False), b.dropKey("fn", Q_, E_, False), b.dropKey("fn", Q_, E_, True)
    assert b.service.saves == saves and b.said[-4:] == ["Fn cannot move to another key"] * 2 + ["Fn + Q is not changed yet"] * 2
    b.setActions("fn", [Q_], MUTE, False)
    b.dropKey("fn", Q_, E_, False)
    assert base(b, "fn") == {E_: MUTE}


def test_search_ranks_the_obvious_first(b):
    def names(text):
        return [c["name"] for c in b.findActions(text)]
    assert names("a")[0] == "A" and names("F1")[0] == "F1"
    assert names("vol") == ["Volume down", "Volume up"]
    assert set(names("media")) == set(actions.MEDIA.values()) and names("xyzzy") == []
    assert len(names("")) == len(set(names(""))), "a name stands for one action"
    for c in b.findActions(""):
        assert c["name"] == actions.describe(c["action"])


def test_lost_keys_are_mentioned(b):
    def lost(layer, change):
        b.cfg["actions"] = {"base": {}, "fn": {}, layer: {str(h): a for h, a in change.items()}}
        return b.lost
    assert lost("base", {CAPS_: key(ESC)}) == {"text": "No key works as Caps anymore.", "vital": False}
    assert lost("base", {INS: key(DEL), DEL: key(INS)})["text"] == ""
    assert lost("base", {SHIFT_L: OFF})["text"] == ""
    assert lost("base", {SHIFT_L: OFF, SHIFT_R: OFF})["text"] == "No key works as Shift anymore."
    assert lost("base", {Q_: OFF, ESC: OFF}) == {"text": "No key works as Esc or Q anymore.", "vital": True}
    assert lost("fn", {Q_: OFF})["text"] == ""
    b.cfg["actions"] = {"base": {str(ESC): OFF}, "fn": {str(Q_): key(ESC)}}
    assert b.lost["text"] == ""
    b.cfg["actions"]["base"][str(FN)] = OFF
    assert b.lost["text"] == "No key works as Esc or Fn anymore."


# ---- the window ----
class Window:
    def __init__(self, b):
        self.b, self.warnings = b, []
        self.engine = A.make_engine(b)
        self.engine.warnings.connect(lambda w: self.warnings.extend(x.toString() for x in w))
        self.w = self.engine.rootObjects()[0]
        self.w.show()
        self.w.requestActivate()
        QTest.qWait(150)

    def items(self, kind="", **props):
        def walk(i):
            yield i
            for c in i.childItems():
                yield from walk(c)
        return [i for i in walk(self.w.contentItem()) if i.isVisible() and i.metaObject().className().startswith(kind)
                and all(i.property(k) == v for k, v in props.items())]

    @property
    def board(self):
        return self.w.property("board")

    @property
    def picked(self):
        v = self.board.property("picked")
        return sorted(int(x) for x in (v.toVariant() if hasattr(v, "toVariant") else v))

    def tab(self, n):
        self.w.setProperty("tab", n)
        QTest.qWait(50)

    def at(self, hid):
        art = self.items("BoardItem")[0]
        return art.mapToScene(art._rects[hid].center()).toPoint()

    def click(self, where, mods=NONE, button=Qt.LeftButton):
        if not isinstance(where, (int, QPoint)):
            where = where.mapToScene(QPointF(where.width() / 2, where.height() / 2)).toPoint()
        QTest.mouseClick(self.w, button, mods, self.at(where) if isinstance(where, int) else where)
        QTest.qWait(QApplication.doubleClickInterval() + 50)

    def drag(self, a, c, mods=NONE, cancel=False):
        QTest.mousePress(self.w, Qt.LeftButton, NONE, self.at(a))
        for p in ((self.at(a) + self.at(c)) / 2, self.at(c)):
            QTest.mouseMove(self.w, p)
            QTest.qWait(20)
        assert self.items("BoardItem")[0].property("drop") == c
        if cancel:
            self.press(Qt.Key_Escape)
        QTest.mouseRelease(self.w, Qt.LeftButton, mods, self.at(c))
        QTest.qWait(50)

    def press(self, *keys, mods=NONE):
        for k in keys:
            QTest.keyClick(self.w, k, mods)
        QTest.qWait(40)

    def type(self, text):
        for c in text:
            QTest.keyClick(self.w, c)
        QTest.qWait(40)


@pytest.fixture
def win(b):
    w = Window(b)
    yield w
    assert not w.warnings
    w.w.hide()
    w.engine.deleteLater()
    QApplication.processEvents()


def test_lighting_by_mouse_and_keyboard(win, b):
    win.click(W_)
    win.press(Qt.Key_C, mods=CONTROL)
    win.press(Qt.Key_Escape)
    win.click(Q_)
    win.click(E_)
    assert win.picked == sorted((Q_, E_))
    win.press(Qt.Key_V, mods=CONTROL)
    assert lights(b)[str(Q_)] == lights(b)[str(E_)] == lights(b)[str(W_)]
    win.press(Qt.Key_Escape)
    QTest.mouseClick(win.w, Qt.LeftButton, NONE, win.at(W_))
    QTest.mouseDClick(win.w, Qt.LeftButton, NONE, win.at(W_))
    assert win.picked == sorted([Q_, E_, *A.config.WASD]), "double-click selects every matching key"
    win.press(Qt.Key_Z, mods=CONTROL)
    assert lights(b)[str(Q_)]["effect"] == "starlight"
    win.press(Qt.Key_Y, mods=CONTROL)
    assert lights(b)[str(Q_)]["effect"] == "static"


def test_keys_by_mouse_and_keyboard(win, b):
    win.tab(1)
    win.drag(INS, DEL)
    assert base(b) == {INS: key(DEL), DEL: key(INS)} and win.picked == [DEL]
    win.drag(INS, DEL, cancel=True)
    assert base(b) == {INS: key(DEL), DEL: key(INS)}
    win.drag(INS, DEL)
    win.drag(ESC, CAPS_, CONTROL)
    assert base(b) == {CAPS_: key(ESC)}
    win.click(Q_)
    win.click(E_, CONTROL)
    win.click(A_, CONTROL)
    assert win.picked == sorted((Q_, E_, A_))
    saves = b.service.saves
    win.press(Qt.Key_Return, Qt.Key_Return)
    assert b.service.saves == saves, "Enter alone changes nothing"
    win.type("xyzzy")
    win.press(Qt.Key_Return)
    assert b.service.saves == saves and win.items("Txt", text="Nothing found")
    win.press(Qt.Key_A, mods=CONTROL)
    win.type("mut")
    win.press(Qt.Key_Return)
    assert all(base(b)[h] == MUTE for h in (Q_, E_, A_)) and b.service.saves == saves + 1
    win.press(Qt.Key_Delete)
    assert base(b) == {CAPS_: key(ESC)} and b.service.saves == saves + 2


def test_selecting_keys_moves_nothing(win, b):
    for tab in (0, 1):
        win.tab(tab)
        art = win.items("BoardItem")[0]
        was = art.mapToScene(QPointF(0, 0)), art.width(), art.height()
        win.click(Q_)
        win.click(E_, CONTROL)
        assert (art.mapToScene(QPointF(0, 0)), art.width(), art.height()) == was


def test_press_a_key_takes_every_key(win, b, monkeypatch):
    win.tab(1)
    for k, mods, hid in ((Qt.Key_Escape, NONE, ESC), (Qt.Key_Delete, NONE, DEL), (Qt.Key_C, CONTROL, KEY["C"]), (Qt.Key_Z, CONTROL, KEY["Z"])):
        codes = [0, hid] if mods else [hid]             # simulated presses have no scan code; Ctrl itself comes first
        monkeypatch.setattr(A, "SCAN", SimpleNamespace(get=lambda *_: codes.pop(0)))
        win.press(Qt.Key_Escape)
        win.click(Q_)
        win.click(next(i for i in win.items("Btn") if i.property("text") == "Press a key"))
        clip, steps = b._clip, len(b._undo)
        win.press(k, mods=mods)
        assert base(b)[Q_] == key(hid) and win.picked == [Q_] and b._clip == clip and len(b._undo) == steps + 1
        b.undo()


def test_text_fields_keep_their_own_shortcuts(win, b):
    win.click(Q_)
    before, steps = copy.deepcopy(b.cfg), len(b._undo)
    win.press(Qt.Key_C, mods=CONTROL)
    clip = b._clip
    win.click(win.items("ColorField")[0])
    hexa = next(i for i in win.items("QQuickTextInput") if i.property("text") == "#FF00FF")
    win.click(hexa)
    look = "Save look"
    for field in (hexa, look):
        if field is look:
            win.press(Qt.Key_Escape)
            QTest.qWait(150)
            assert win.picked == [Q_], "Esc closes the sheet first"
            win.click(next(i for i in win.items("Btn") if i.property("text") == look))
            field = next(i for i in win.items("QQuickTextInput") if i.property("activeFocus"))
            win.type("My look")
        text = field.property("text")
        win.press(Qt.Key_A, Qt.Key_C, mods=CONTROL)
        win.press(Qt.Key_Delete)
        assert field.property("text") == ""
        win.press(Qt.Key_V, mods=CONTROL)
        assert field.property("text") == text
        win.press(Qt.Key_Z, mods=CONTROL)
        assert field.property("text") != text
    assert b.cfg == before and b._clip == clip and len(b._undo) == steps


def test_shortcuts_rest_on_other_pages(win, b):
    b.copyKeys("light", [W_])
    for tab in (2, 3, 4):
        win.tab(tab)
        win.press(Qt.Key_V, Qt.Key_C, mods=CONTROL)
        win.press(Qt.Key_Delete)
    b.setSource("builtin")
    win.tab(0)
    before, saves = copy.deepcopy(b.cfg), b.service.saves
    win.click(Q_)
    win.click(Q_, button=Qt.RightButton)
    win.press(Qt.Key_A, Qt.Key_V, mods=CONTROL)
    assert b.cfg == before and b.service.saves == saves and win.picked == [] and not win.items("Entry")


@pytest.mark.parametrize("tab", [0, 1])
def test_the_menu(win, b, tab):
    win.tab(tab)
    win.click(Q_)
    win.click(E_, CONTROL)
    win.click(E_, button=Qt.RightButton)
    assert win.picked == sorted((Q_, E_)), "a right-click inside the selection keeps it"
    entries = {i.property("text"): i for i in win.items() if i.property("shortcut") is not None and i.property("text")}
    paste = next(e for t, e in entries.items() if t.startswith("Paste"))
    assert not paste.isEnabled() and len(entries) == 4
    win.press(Qt.Key_Escape)
    QTest.qWait(100)
    assert win.picked == sorted((Q_, E_)), "Esc closes the menu first"
    win.click(A_, button=Qt.RightButton)
    assert win.picked == [A_]
    entries = {i.property("text"): i for i in win.items() if i.property("shortcut") is not None and i.property("text")}
    win.click(entries["Turn off" if tab else "Select row"])
    assert base(b) == {A_: OFF} if tab else {A_, KEY["Enter"], CAPS_} < set(win.picked)


def test_colors_in_use_are_offered(win, b):
    b.paint([Q_], {"color": "#123456"})
    win.click(E_)
    win.click(win.items("ColorField")[0])
    mine = [i for i in win.items("Swatch") if i.property("shade") == "#123456"]
    assert len(mine) == 1 and len(win.items("Swatch")) == 9, "colors that are presets already are not repeated"
    win.click(mine[0])
    assert lights(b)[str(E_)]["color"] == [0x12, 0x34, 0x56]


def test_win_and_alt_can_trade_places(b):
    b.dropKey("base", WIN_L, ALT_L, False)
    assert b.said[-1] == "Swapped Win and Alt" and b.service.saves == 1 and not b.lost["text"]
    table = P.key_table(actions.records(b.cfg, "base"))
    at = lambda hid: table[4 * next(k.index for k in KEYS if k.hid == hid):][:4]
    assert at(WIN_L) == b"\x02\x04\0\0" and at(ALT_L) == b"\x02\x08\0\0"      # a modifier mask without a key, as the vendor stores it
    for link in ("wired", "wireless"):
        for _, steps in service.stored_jobs(b.cfg, link).values():
            guard.check(steps)
    b.dropKey("base", WIN_L, ALT_L, False)
    assert not b.cfg["actions"]["base"]                                     # swapping back leaves the factory table


def test_sending_a_gif_shows_real_progress_and_ends(b, monkeypatch):
    clock, seen = [100.0], []
    monkeypatch.setattr(A.time, "monotonic", lambda: clock[0])
    b.service.upload = lambda image, done: seen.append(done)
    b._frames, b._delays = [object()], [100]
    monkeypatch.setattr(A.screen, "build", lambda *a: b"")
    told = []
    b.statusChanged.connect(lambda: told.append(b.progress))
    b.uploadGif()
    assert told == [0.0] and b.sendLeft == ""
    b._on_status({"progress": .01})
    clock[0] += 20
    b._on_status({"progress": .25})
    assert b.sendLeft == "About 60 s left"
    clock[0] += 58
    b._on_status({"progress": .98})
    assert b.sendLeft == "Almost done"
    b._on_uploaded(None)
    assert told[-1] == -1.0 and b.sendLeft == "" and b.gif["note"].startswith("Sent")     # the page leaves "Sending" by itself
    b.uploadGif(), b._on_uploaded("cable pulled")
    assert told[-1] == -1.0 and b.gif["note"] == "Sending stopped: cable pulled"
