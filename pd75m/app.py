"""The desktop app: connects the QML interface (qml/) to settings and the background service."""
import copy
import ctypes
import json
import math
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

# Python paints the light layer. With a separate render thread, showing or hiding the window could deadlock.
os.environ["QSG_RENDER_LOOP"] = "basic"

from PySide6.QtCore import Property, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QColor, QFont, QFontMetricsF, QGuiApplication, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuick import QQuickPaintedItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import actions, config, effects, games, guard, live, macros, screen
from .layout import KEYS
from .device import Interlock, claim_writer
from .service import Service, stored_jobs

ROOT = Path(__file__).resolve().parent.parent
# Built-in patterns that one of our own effects resembles closely enough to preview.
PREVIEW = {1: "static", 4: "starlight", 7: "breathing", 11: "wave", 16: "wave"}
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "PD75M Control"

# Losing one of these is worth a warning color: Esc, Enter, Space, Backspace, Fn.
FN = 0xAF
VITAL = {0x29, 0x28, 0x2C, 0x2A, FN}

# Physical cap positions, measured from the vendor's picture of the keyboard.
_ROWS = sorted({k.y for k in KEYS})


def cap(k):
    r = _ROWS.index(k.y)
    return QRectF(k.x - 60, 22 if r == 0 else 73 + (r - 1) * 40.6, k.w + 12, 36.5)


CAPS = {k.hid: cap(k) for k in KEYS}

# PC scan code (set 1, +0x100 for extended keys) -> HID code, for "press the key you want".
SCAN = {0x01: 0x29, 0x0E: 0x2A, 0x0F: 0x2B, 0x1C: 0x28, 0x39: 0x2C, 0x3A: 0x39, 0x0C: 0x2D, 0x0D: 0x2E, 0x1A: 0x2F,
        0x1B: 0x30, 0x2B: 0x31, 0x27: 0x33, 0x28: 0x34, 0x29: 0x35, 0x33: 0x36, 0x34: 0x37, 0x35: 0x38,
        0x57: 0x44, 0x58: 0x45, 0x137: 0x46, 0x46: 0x47, 0x45: 0x48, 0x152: 0x49, 0x147: 0x4A, 0x149: 0x4B,
        0x153: 0x4C, 0x14F: 0x4D, 0x151: 0x4E, 0x14D: 0x4F, 0x14B: 0x50, 0x150: 0x51, 0x148: 0x52, 0x15D: 0x65}
SCAN.update({0x3B + i: 0x3A + i for i in range(10)})
SCAN.update({0x02 + i: 0x1E + i for i in range(10)})
for _start, _letters in ((0x10, "qwertyuiop"), (0x1E, "asdfghjkl"), (0x2C, "zxcvbnm")):
    SCAN.update({_start + i: 4 + ord(c) - 97 for i, c in enumerate(_letters)})


# sRGB channel (0-255) -> linear light, for picking a readable legend color
LINEAR = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in (i / 255 for i in range(256))]


class BoardItem(QQuickPaintedItem):
    """The keyboard seen from above. Lighting view: each key in its live color. Keys view: neutral, changed keys marked.

    Drawn in the coordinates of CAPS. Everything that never moves is painted once per size into layers:
    case below the keys, relief (cap skirts) and legends above them. A frame only fills the caps and stacks those."""
    source = None
    W, H, LIP = 697, 293, 8
    # Light blue anodised aluminium, measured from product photos and dimmed a little for the dark page
    CASE, CASE_LOW, LIP_COLOR, WELL, CAP = (QColor(c) for c in ("#c3d5e3", "#abc2d3", "#69859b", "#14202b", "#40525f"))
    LIGHT, DARK, ACCENT, GLASS, HUB = (QColor(c) for c in ("#ffffff", "#000000", "#5b9bf5", "#0b0c0e", "#101216"))
    WELLS = ((14.5, 18.5, 44, 43.5), (76.5, 18.5, 168, 43.5), (263.5, 18.5, 168, 43.5), (447.5, 18.5, 167, 43.5), (14.5, 69.5, 662, 206))
    BRIDGE = (532.5, 233.5, 19, 42)         # a raised piece of the case between Fn and the arrows
    SCREEN, KNOB = (626, 20.5, 40, 40), (677, 23.5, 17, 36)
    STEEL = ((0, .32), (.12, .52), (.3, .82), (.4, .95), (.52, .76), (.72, .6), (.9, .44), (1, .28))     # brightness from the rim's top to its bottom

    def __init__(self, parent=None):
        super().__init__(parent)
        self._chosen, self._drop, self._actions, self._layer = [], 0, False, "base"
        self._size, self._words = None, None
        if BoardItem.source:
            BoardItem.source.ticked.connect(self._tick)
            BoardItem.source.changed.connect(self.update)
            BoardItem.source.frameChanged.connect(self._frame)

    def _tick(self):
        if self.isVisible() and not self._actions:
            self.update()

    def _frame(self):
        if self.isVisible():
            self.update()

    def _set(self, name, value):
        if getattr(self, name) != value:
            setattr(self, name, value)
            self.update()

    chosen = Property("QVariantList", lambda s: s._chosen, lambda s, v: s._set("_chosen", [int(x) for x in v]))
    drop = Property(int, lambda s: s._drop, lambda s, v: s._set("_drop", v))
    actions = Property(bool, lambda s: s._actions, lambda s, v: s._set("_actions", v))
    layerName = Property(str, lambda s: s._layer, lambda s, v: s._set("_layer", v))

    @Slot(float, float, result=int)
    def keyAt(self, x, y):
        u = self.width() / self.W
        return next((h for h, r in CAPS.items() if r.adjusted(-2, -2, 2, 2).contains(x / u, y / u)), 0) if u else 0

    def _snap(self, x, y, w, h):
        """Board coordinates to item coordinates, on whole device pixels so that edges stay crisp."""
        u, d = self.width() / self.W, self._dpr
        a, b, c, e = (round(v * u * d) / d for v in (x, y, x + w, y + h))
        return QRectF(a, b, c - a, e - b)

    def _layer_of(self, draw):
        pm = QPixmap(round(self.width() * self._dpr), round(self.height() * self._dpr))
        pm.setDevicePixelRatio(self._dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        draw(p, self.width() / self.W)
        p.end()
        return pm

    def _draw_case(self, p, u):
        def box(r, radius, fill):
            p.setBrush(fill)
            p.drawRoundedRect(r, radius * u, radius * u)
        low = self.H - self.LIP
        # Front lip, then the top face with a thin light edge
        box(self._snap(0, 14, 690, self.H - 14), 12, self.LIP_COLOR)
        box(self._snap(0, 0, 690, low), 12, self.CASE.lighter(112))
        face = QLinearGradient(0, 0, 0, low * u)
        face.setColorAt(0, self.CASE)
        face.setColorAt(1, self.CASE_LOW)
        box(self._snap(0, 0, 690, low).adjusted(0, 1, 0, 0), 12, face)
        # Recesses: dark upper edge, light lower edge
        for r in self.WELLS:
            r = self._snap(*r)
            box(r.adjusted(0, 0, 0, 1), 4, self.CASE.lighter(115))
            box(r, 4, self.WELL.darker(150))
            box(r.adjusted(0, 1.5, 0, 0), 4, self.WELL)
        b = self._snap(*self.BRIDGE)
        p.fillRect(b.adjusted(0, 0, 0, 1), self.CASE_LOW)
        p.fillRect(QRectF(b.x(), b.y(), b.width(), 1), self.CASE.lighter(108))
        r = self._snap(*self.SCREEN)
        box(r.adjusted(0, 0, 0, 1), 3, self.CASE.lighter(115))
        box(r, 3, self.GLASS)
        self._draw_knob(p, u)

    def _draw_knob(self, p, u):
        """A thin knurled steel wheel standing in a notch in the right edge, seen almost edge-on."""
        def shape(color, *points):
            p.setBrush(color)
            p.drawPolygon(QPolygonF([QPointF(x * u, y * u) for x, y in points]))
        r, px = self._snap(*self.KNOB), 1 / self._dpr
        x, y, h = r.x() / u, r.y() / u, r.height() / u
        a, b = y - 4, y + h + 2.5                                                  # the notch, open to the right
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        shape(Qt.black, (x, a), (688, a), (690, a - 2), (697, a - 2), (697, b + 2), (690, b + 2), (688, b), (x, b))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        shape(self.CASE_LOW.darker(118), (x, a), (688, a), (688, y), (x, y))                     # its bevels
        shape(self.CASE.lighter(104), (x, b), (688, b), (688, y + h), (x, y + h))
        p.fillRect(QRectF(r.x(), r.y(), 8 * u, r.height()), self.HUB)
        # The rim, one device row at a time. Ridges are whole device pixels, so they never shimmer or form a moire
        rows = round(r.height() * self._dpr)
        ridge = max(2, round(1.1 * u * self._dpr))
        for i in range(rows):
            t = (i + .5) / rows
            bulge = (1 - (2 * t - 1) ** 2) ** .75
            left, right = (x + 4.8 + 1.2 * bulge) * u, (x + 11.6 + 5 * bulge) * u
            lit = next(m + (n - m) * (t - s) / (e - s) for (s, m), (e, n) in zip(self.STEEL, self.STEEL[1:]) if t <= e)
            groove = 1 - .5 * (i % ridge) / (ridge - 1)
            top, tone = r.y() + i * px, lambda k: QColor.fromRgbF(*(min(1, lit * k * c) for c in (.97, .99, 1.02)))
            p.fillRect(QRectF(left, top, right - left, px), tone(groove))
            p.fillRect(QRectF(right - .9 * u, top, .9 * u, px), tone(groove * .6))      # turning away from the light
            p.fillRect(QRectF(left, top, max(px, .7 * u), px), tone(1.2))                 # polished bevel

    def _draw_relief(self, p, u):
        for r in self._rects.values():
            face, all_, top = self._face(r), QPainterPath(), QPainterPath()
            all_.addRoundedRect(r, 3.5 * u, 3.5 * u)
            top.addRoundedRect(face, 3 * u, 3 * u)
            skirt = all_.subtracted(top)
            p.fillPath(skirt, QColor(0, 0, 0, 62))
            p.setClipRect(QRectF(r.x(), face.bottom() - 2 * u, r.width(), r.height()))
            p.fillPath(skirt, QColor(0, 0, 0, 50))
            p.setClipping(False)
            p.fillRect(QRectF(face.x() + 3 * u, face.y(), face.width() - 6 * u, 1), QColor(255, 255, 255, 60))

    def _face(self, r):
        u = self.width() / self.W
        a = r.adjusted(3 * u, 1.2 * u, -3 * u, -5 * u)
        return self._snap(a.x() / u, a.y() / u, a.width() / u, a.height() / u)

    def _draw_legends(self, p, u, ink):
        font = QFont("Segoe UI Variable Text")
        p.setPen(ink)
        for hid, label in self._words.items():
            font.setPixelSize(max(12, round((12.4 if len(label) == 1 else 10.4) * u)))
            flags = Qt.AlignCenter | (Qt.TextWordWrap if " " in label else 0)
            box = self._face(self._rects[hid]).adjusted(-1, 0, 1, 0)
            while font.pixelSize() > 9 and not box.contains(QFontMetricsF(font).boundingRect(box, flags, label)):
                font.setPixelSize(font.pixelSize() - 1)
            p.setFont(font)
            p.drawText(box, flags, label)

    def _prepare(self, dpr, words):
        size = (self.width(), self.height(), dpr)
        if size != self._size:
            self._size, self._dpr, self._words = size, dpr, None
            self._rects = {}
            for hid, r in CAPS.items():         # the measured caps nearly touch in places: keep every gap at 4
                gap = min((c.x() - r.x() for c in CAPS.values() if c.y() == r.y() and c.x() > r.x()), default=99) - 4
                self._rects[hid] = self._snap(r.x(), r.y(), min(r.width(), gap), r.height())
            self._case, self._relief = self._layer_of(self._draw_case), self._layer_of(self._draw_relief)
        if words != self._words:
            self._words = words
            self._light, self._dark = (self._layer_of(lambda p, u: self._draw_legends(p, u, ink)) for ink in (self.LIGHT, self.DARK))

    def paint(self, p):
        if self.width() < 50:
            return
        custom = BoardItem.source.cfg["actions"][self._layer] if self._actions else {}
        self._prepare(p.deviceTransform().m11(), {k.hid: actions.describe(custom[str(k.hid)]) if str(k.hid) in custom else actions.key_name(k.hid) for k in KEYS})
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        u, d, colors, cap_ = self.width() / self.W, self._dpr, BoardItem.source.colors, self.CAP.getRgb()[:3]
        p.drawPixmap(0, 0, self._case)
        p.setPen(Qt.NoPen)
        inks = []
        for k in KEYS:
            r, fill, dim = self._rects[k.hid], self.CAP, False
            if not self._actions:
                lit = colors[k.hid]
                off = 1 - max(lit) / 255            # light replaces the cap's own color as it gets brighter
                fill = QColor(*(min(255, round(c + off * n)) for c, n in zip(lit, cap_)))
            elif str(k.hid) in custom:
                fill = self.ACCENT
            elif self._layer == "fn" and not k.fn_ok:
                dim = True
            p.setBrush(fill)
            p.drawRoundedRect(r, 3.5 * u, 3.5 * u)
            bright = sum(n * LINEAR[c] for n, c in zip((.2126, .7152, .0722), fill.getRgb()))
            inks.append((r, self._dark if bright > .179 else self._light, dim))      # always 4.5:1 or better
        p.drawPixmap(0, 0, self._relief)
        for r, layer, dim in inks:
            p.setOpacity(.35 if dim else 1)
            p.drawPixmap(r, layer, QRectF(r.x() * d, r.y() * d, r.width() * d, r.height() * d))
        p.setOpacity(1)
        p.setBrush(Qt.NoBrush)
        for hid in self._chosen:
            r = self._rects[hid]
            p.setPen(QPen(self.DARK, 2))
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 2.5 * u, 2.5 * u)
            p.setPen(QPen(self.LIGHT, 2))
            p.drawRoundedRect(r, 3.5 * u, 3.5 * u)
        if self._drop:                          # where a dragged key would land
            p.setPen(QPen(self.LIGHT, 3))
            p.drawRoundedRect(self._rects[self._drop].adjusted(-1.5, -1.5, 1.5, 1.5), 4.5 * u, 4.5 * u)
        img = BoardItem.source.currentFrame()
        if img:
            p.drawImage(self._snap(*self.SCREEN).adjusted(3 * u, 3 * u, -3 * u, -3 * u), img)


class ScreenItem(QQuickPaintedItem):
    """The GIF, as the keyboard's own little screen will show it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        if BoardItem.source:
            BoardItem.source.frameChanged.connect(self.update)

    def paint(self, p):
        img = BoardItem.source.currentFrame()
        if img:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRectF(0, 0, self.width(), self.height()), img)


class Backend(QObject):
    ticked = Signal()
    frameChanged = Signal()
    changed = Signal()
    scenesChanged = Signal()
    groupsChanged = Signal()
    statusChanged = Signal()
    screenChanged = Signal()
    toast = Signal(str)
    _status = Signal(dict)
    _uploaded = Signal(object)
    _live_changed = Signal()

    def __init__(self, cfg, service_cls=Service, meter=None, away=None):
        super().__init__()
        self.cfg, self._undo, self._redo, self._undo_at = cfg, [], [], 0.0
        self._clip = None                       # ("light", spec) or ("action", action)
        self.service = service_cls(cfg, on_status=lambda **kw: self._status.emit(kw), meter=meter,
                                   away=away or (lambda c: False))
        self.meter = meter
        self.colors = self.service.frame()
        self._links, self._battery, self._message = [], None, ""
        self._saving, self._progress, self._note, self._sending_since = False, -1.0, "", 0.0
        self._src, self._frames, self._delays, self._images = None, [], [], []
        self._i, self._next = 0, 0.0
        self._status.connect(self._on_status)
        self._uploaded.connect(self._on_uploaded)
        self._save_timer = QTimer(self, singleShot=True, interval=400)
        self._save_timer.timeout.connect(self.save)
        self._ticker = QTimer(self, interval=33)
        self._ticker.timeout.connect(self._tick)
        self._scenes, self._groups = self._make_scenes(), self._make_groups()
        self._watcher = games.Watcher(lambda: self.cfg["games"], self.service.overlay.fire)
        self._live = live.Listener(self._live_changed.emit)
        self._live_changed.connect(self.changed)
        self._sync_meter()
        if cfg["screen"]["path"]:
            self._load(ROOT / cfg["screen"]["path"], quiet=True)

    # ---- plumbing ----
    def save(self):
        config.save(self.cfg)

    @Slot(bool)
    def setVisible(self, on):
        """No preview work while the window is hidden."""
        self._ticker.start() if on else self._ticker.stop()

    def _tick(self):
        if self.cfg["lighting"]["source"] == "live":
            self.colors = self.service.frame()
        else:
            b = self.cfg["builtin"]
            spec = {"effect": PREVIEW.get(b["mode"], "off"), "color": b["color"], "colorful": b["colorful"]}
            phase = time.monotonic() / (12, 8, 5, 3, 1.8)[b["speed"] - 1] * (-1 if b["direction"] == 0 else 1)
            self.colors = effects.frame({k.hid: spec for k in KEYS}, abs(phase) if spec["effect"] != "wave" else phase, b["brightness"] / 5)
        self.ticked.emit()
        now = time.monotonic()
        if self._images and now >= self._next:
            self._i = (self._i + 1) % len(self._images)
            self._next = now + self._delays[self._i] / 1000
            self.frameChanged.emit()

    def currentFrame(self):
        return self._images[self._i % len(self._images)] if self._images else None

    def _snapshot(self):
        return {k: copy.deepcopy(self.cfg[k]) for k in ("lighting", "builtin", "actions", "scenes")}

    def _edit(self, stored=False, undo=True, step=False, **parts):
        """Replace top-level settings. Quick successive edits (dragging a slider) undo as one; a step always undoes alone."""
        now = time.monotonic()
        if undo:
            if step or now - self._undo_at > 0.8:
                self._undo = self._undo[-49:] + [self._snapshot()]
            self._undo_at, self._redo = 0.0 if step else now, []
        for k, v in parts.items():
            self.cfg[k] = v
        self._sync_meter()
        self._save_timer.start()
        if stored:
            self.service.changed()
        # Lists rebuild their buttons, so only announce them when they really differ.
        for name, new, signal in (("_scenes", self._make_scenes(), self.scenesChanged), ("_groups", self._make_groups(), self.groupsChanged)):
            if getattr(self, name) != new:
                setattr(self, name, new)
                signal.emit()
        self.changed.emit()

    def _sync_meter(self):
        if self.meter:
            light = self.cfg["lighting"]
            on = light["source"] == "live" and any(s["effect"] == "music" for s in light["keys"].values())
            self.meter.start() if on else self.meter.stop()

    def _on_status(self, s):
        self._links = s.get("links", self._links)
        if "progress" in s:
            self._progress = s["progress"]
            self._sending_since = self._sending_since or time.monotonic()
        elif "battery" in s:
            self._battery = s["battery"]
        if s.get("saving"):
            self._saving = True
        if s.get("saved"):
            self._saving = False
            self.toast.emit("Saved to keyboard")
        if "message" in s:
            self._message = s["message"]
            if s["message"]:
                self._saving = False
        self.statusChanged.emit()

    # ---- status ----
    @Property(str, notify=statusChanged)
    def linkText(self):
        if "wired" in self._links:
            return "Connected by cable"
        if "wireless" in self._links:
            return "Connected by 2.4G" if self._battery is not None else "2.4G, asleep"
        return "Not connected"

    @Property(bool, notify=statusChanged)
    def connected(self):
        return bool(self._links)

    @Property(bool, notify=statusChanged)
    def wired(self):
        return "wired" in self._links

    @Property(int, notify=statusChanged)
    def battery(self):
        return -1 if self._battery is None or "wired" in self._links else self._battery

    @Property(str, notify=statusChanged)
    def message(self):
        return self._message

    @Property(bool, notify=statusChanged)
    def interrupted(self):
        return self.service.interrupted

    @Slot()
    def restarted(self):
        self.service.confirm_restarted()

    @Property(bool, notify=statusChanged)
    def saving(self):
        return self._saving

    # ---- board ----
    @Property("QVariantList", constant=True)
    def keys(self):
        return [{"hid": k.hid, "x": CAPS[k.hid].x(), "y": CAPS[k.hid].y(), "w": CAPS[k.hid].width(),
                 "h": CAPS[k.hid].height(), "label": actions.key_name(k.hid), "fnOk": k.fn_ok} for k in KEYS]

    @Property("QVariantMap", notify=changed)
    def remapped(self):
        return {layer: {h: actions.describe(a) for h, a in acts.items()} for layer, acts in self.cfg["actions"].items()}

    # ---- lighting ----
    @Property("QVariantMap", notify=changed)
    def lighting(self):
        return {k: self.cfg["lighting"][k] for k in ("source", "speed", "brightness")}

    @Property("QVariantList", constant=True)
    def effectList(self):
        return [{"id": k, "name": v} for k, v in effects.EFFECTS.items()]

    @Property("QVariantList", notify=groupsChanged)
    def groups(self):
        return self._groups

    def _make_groups(self):
        """Keys that share a look, biggest group first. This is how the mix is shown and picked."""
        found = {}
        for h, s in self.cfg["lighting"]["keys"].items():
            found.setdefault((s["effect"], tuple(s["color"]), bool(s.get("colorful"))), []).append(int(h))
        out = []
        for (e, c, rnd), hids in sorted(found.items(), key=lambda i: -len(i[1])):
            names = "".join(actions.key_name(h) for h in hids)
            title = ("All keys" if len(hids) == len(KEYS) else "WASD" if sorted(names) == sorted("WASD") and len(hids) == 4
                     else " ".join(actions.key_name(h) for h in hids) if len(hids) <= 3 else f"{len(hids)} keys")
            out.append({"title": title, "effect": effects.EFFECTS[e], "color": QColor(*c).name(),
                        "rainbow": rnd or e == "wave", "off": e == "off", "hids": hids})
        return out

    @Slot(int, result="QVariantList")
    def alike(self, hid):
        """Every key with the same lighting as this one."""
        return next(g["hids"] for g in self._groups if hid in g["hids"])

    @Slot(int, result="QVariantList")
    def rowOf(self, hid):
        return [k.hid for k in KEYS if CAPS[k.hid].y() == CAPS[hid].y()]

    @Slot(int, result="QVariantMap")
    def specOf(self, hid):
        s = self.cfg["lighting"]["keys"][str(hid)]
        return {"effect": s["effect"], "color": QColor(*s["color"]).name(), "colorful": bool(s.get("colorful"))}

    @Slot("QVariantList", "QVariantMap")
    def paint(self, hids, change):
        light = self.cfg["lighting"]
        if "color" in change:
            c = QColor(change["color"])
            change["color"] = [c.red(), c.green(), c.blue()]
        keys = dict(light["keys"])
        for h in hids:
            keys[str(int(h))] = {**keys[str(int(h))], **change}
        self._edit(stored=self.cfg["wireless"] == "picture", lighting={**light, "keys": keys})

    @Slot(str, float)
    def setLight(self, name, value):
        if name in ("speed", "brightness"):
            self._edit(lighting={**self.cfg["lighting"], name: min(1.0, max(0.0, value))})

    @Property(str, notify=changed)
    def speedText(self):
        s = effects.period(self.cfg["lighting"]["speed"])
        return f"{s:.0f} s per cycle" if s >= 10 else f"{s:.1f} s per cycle"

    @Slot(str)
    def setSource(self, source):
        if source in ("live", "builtin") and source != self.cfg["lighting"]["source"]:
            self._edit(stored=True, lighting={**self.cfg["lighting"], "source": source})

    @Property("QVariantMap", notify=changed)
    def builtin(self):
        return {**self.cfg["builtin"], "color": QColor(*self.cfg["builtin"]["color"]).name()}

    @Property(bool, notify=changed)
    def hasPreview(self):
        return self.cfg["builtin"]["mode"] in PREVIEW

    @Slot("QVariantMap")
    def setBuiltin(self, change):
        if "color" in change:
            c = QColor(change["color"])
            change["color"] = [c.red(), c.green(), c.blue()]
        for k in ("mode", "speed", "brightness", "direction"):
            if k in change:
                change[k] = int(change[k])
        self._edit(stored=True, builtin={**self.cfg["builtin"], **change})

    # ---- scenes ----
    @Property("QVariantList", notify=scenesChanged)
    def scenes(self):
        return self._scenes

    def _make_scenes(self):
        now = self.cfg["lighting"]["keys"]
        return [{"name": s["name"], "active": s["keys"] == now,
                 "colors": self._scene_colors(s)} for s in self.cfg["scenes"]]

    @staticmethod
    def _scene_colors(s):
        seen = []
        for k in s["keys"].values():
            c = ["#ff4d4d", "#ffd84d", "#4dff88", "#4db8ff"] if k["effect"] == "wave" or k.get("colorful") \
                else ["#33344a"] if k["effect"] == "off" else [QColor(*k["color"]).name()]
            seen += [x for x in c if x not in seen]
        return seen[:4]

    @Slot(int)
    def useScene(self, i):
        s = self.cfg["scenes"][i]
        self._edit(stored=True, step=True, lighting={**self.cfg["lighting"], "source": "live", "speed": s["speed"],
                                          "keys": copy.deepcopy(s["keys"])})

    @Slot(str)
    def saveScene(self, name):
        name = name.strip()[:40]
        if name:
            light = self.cfg["lighting"]
            new = {"name": name, "speed": light["speed"], "keys": copy.deepcopy(light["keys"])}
            self._edit(step=True, scenes=[s for s in self.cfg["scenes"] if s["name"] != name] + [new])

    @Slot(int)
    def deleteScene(self, i):
        self._edit(step=True, scenes=[s for n, s in enumerate(self.cfg["scenes"]) if n != i])

    @Slot()
    def undo(self):
        self._step_back(self._undo, self._redo)

    @Slot()
    def redo(self):
        self._step_back(self._redo, self._undo)

    def _step_back(self, source, other):
        if source:
            other.append(self._snapshot())
            self._undo_at = 0.0
            self._edit(stored=True, undo=False, **source.pop())

    @Property(bool, notify=changed)
    def canUndo(self):
        return bool(self._undo)

    # ---- keys ----
    @Slot(str, result="QVariantList")
    def findActions(self, text):
        """Everything a key can do, best match first: the exact name, then names that start with the text, then the rest."""
        text = text.strip().lower()
        found = [("Off", "", {"type": "off"})]
        found += [(actions.key_name(h), "Key", {"type": "key", "hid": h, "mods": 0}) for h in actions.TARGETS]
        found += [(n, "Shortcut", {"type": "key", "hid": h, "mods": m}) for m, h, n in actions.SHORTCUTS]
        found += [(n, "Media", {"type": "media", "code": c}) for c, n in actions.MEDIA.items()]
        found += [(n, "Mouse", {"type": "mouse", "code": list(c)}) for c, n in actions.MOUSE.items()]

        def rank(name, group):
            name = name.lower()
            return (0 if name == text else 1 if name.startswith(text) else 2 if text in name
                    else 3 if group.lower().startswith(text) else None)
        ranked = [(rank(n, g), {"name": n, "group": g, "action": a}) for n, g, a in found]
        return [c for r, c in sorted((x for x in ranked if x[0] is not None), key=lambda x: x[0])] if text else [c for _, c in ranked]

    @Slot(int, result=int)
    def hidFromScan(self, scan):
        return SCAN.get(scan, 0)

    @Property(bool, constant=True)
    def macrosReady(self):
        return "macros" not in guard.UNTESTED

    @Slot(int, result=str)
    def keyName(self, hid):
        return actions.key_name(hid)

    @Slot(str, "QVariantList", "QVariantMap", bool)
    def setActions(self, layer, hids, a, swap):
        """The same action for one or more keys. With swap, a single key trades places with the key it now types."""
        if a["type"] == "macro":
            a = {"type": "macro", "mode": int(a["mode"]), "loops": int(a.get("loops", 2)), "events": macros.clean(a["events"])}
            if not a["events"]:
                return
            try:
                macros.table(actions.macro_list({"actions": {**self.cfg["actions"], layer: {
                    **self.cfg["actions"][layer], **{str(int(h)): a for h in hids}}}}))
            except ValueError as e:
                self.toast.emit(str(e).capitalize())
                return
        else:
            a = {k: ([int(x) for x in v] if isinstance(v, list) else int(v) if k != "type" else v) for k, v in a.items()}
        new = {h: a for h in self._spare_fn(hids)}
        if swap and len(new) == 1 and a["type"] == "key" and not a.get("mods") and a["hid"] in CAPS:
            hid = next(iter(new))
            if actions.movable(hid):
                new[a["hid"]] = {"type": "key", "hid": hid, "mods": 0}
        self._store(layer, new)

    @staticmethod
    def _spare_fn(hids):
        """A bulk edit leaves the Fn key alone: without it the whole Fn layer would be out of reach."""
        hids = [int(h) for h in hids]
        return [h for h in hids if h != FN] if len(hids) > 1 else hids

    def _store(self, layer, new):
        """{hid: action, or None for the factory function}, as one undo step and one save. True if anything changed."""
        acts = {**self.cfg["actions"][layer], **{str(h): copy.deepcopy(a) for h, a in new.items()}}
        acts = {h: a for h, a in acts.items() if a and not actions.is_default(int(h), a, layer)}
        for a in acts.values():
            actions.record(a)                   # raises before anything is saved if it is not a known action
        if acts == self.cfg["actions"][layer]:
            return False
        self._edit(stored=True, step=True, actions={**self.cfg["actions"], layer: acts})
        return True

    @Slot(str, "QVariantList")
    def resetKeys(self, layer, hids):
        self._store(layer, {int(h): None for h in hids})

    @Property("QVariantMap", notify=changed)
    def lost(self):
        """Keys that nothing on the board does anymore. Often on purpose (Caps), so this only informs."""
        base, fn = self.cfg["actions"]["base"], self.cfg["actions"]["fn"]
        acts = list(base.values()) + ([] if str(FN) in base else list(fn.values()))
        typed = {a["hid"] for a in acts if a["type"] == "key" and not a.get("mods")}
        kept = {actions.key_name(k.hid) for k in KEYS if str(k.hid) not in base}      # the other Shift or Alt still works
        hids = sorted((int(h) for h in base if int(h) not in typed and actions.key_name(int(h)) not in kept), key=lambda h: h not in VITAL)
        names = list(dict.fromkeys(actions.key_name(h) for h in hids))
        if len(names) > 4:
            names = names[:3] + [f"{len(names) - 3} others"]
        text = " or ".join(filter(None, (", ".join(names[:-1]), *names[-1:])))
        return {"text": f"No key works as {text} anymore." if names else "", "vital": any(h in VITAL for h in hids)}

    # ---- copy, paste, swap ----
    def _action(self, layer, hid):
        """What a key does now, or None if that cannot be put on another key."""
        a = self.cfg["actions"][layer].get(str(hid))
        if a or layer == "fn":                  # what an unchanged key does with Fn is known only to the keyboard
            return copy.deepcopy(a)
        return {"type": "key", "hid": hid, "mods": 0} if actions.movable(hid) else None

    @Slot(str, "QVariantList")
    def copyKeys(self, layer, hids):
        """layer: "light", "base" or "fn"."""
        hids = [int(h) for h in hids]
        if not hids:
            return
        if layer == "light":
            found = [{"colorful": False, **self.cfg["lighting"]["keys"][str(h)]} for h in hids]
        else:
            found = [self._action(layer, h) for h in hids]
        name = actions.key_name(hids[0]) if len(hids) == 1 else f"{len(hids)} keys"
        if any(x != found[0] for x in found):
            self.toast.emit("Those keys differ. Select one to copy.")
        elif not found[0]:
            self.toast.emit(f"{name}: nothing to copy")
        else:
            self._clip = ("light" if layer == "light" else "action"), copy.deepcopy(found[0])
            self.toast.emit(f"Copied lighting of {name}" if layer == "light" else f"Copied {actions.describe(found[0])}")
            self.changed.emit()

    @Property(str, notify=changed)
    def clipKind(self):
        return self._clip[0] if self._clip else ""

    @Slot(str, "QVariantList")
    def pasteKeys(self, layer, hids):
        kind = "light" if layer == "light" else "action"
        if not hids:
            return
        if not self._clip:
            self.toast.emit("Nothing copied yet")
        elif self._clip[0] != kind:
            self.toast.emit("A copied action goes on the Keys page" if kind == "light" else "Copied lighting goes on the Lighting page")
        elif kind == "action":
            self._store(layer, {h: self._clip[1] for h in self._spare_fn(hids)})
        else:
            light = self.cfg["lighting"]
            keys = {**light["keys"], **{str(int(h)): copy.deepcopy(self._clip[1]) for h in hids}}
            if keys != light["keys"]:
                self._edit(stored=self.cfg["wireless"] == "picture", step=True, lighting={**light, "keys": keys})

    @Slot(str, int, int, bool)
    def dropKey(self, layer, source, target, duplicate):
        """One key dragged onto another: they trade places, or the action is copied."""
        a, b = self._action(layer, source), self._action(layer, target)
        if layer == "fn" and not a and (duplicate or not b):
            self.toast.emit(f"Fn + {actions.key_name(source)} is not changed yet")
        elif layer == "base" and (not a or not b and not duplicate):
            self.toast.emit(f"{actions.key_name(target if a else source)} cannot move to another key")
        elif self._store(layer, {target: a} if duplicate else {source: b, target: a}):
            self.toast.emit(f"Copied to {actions.key_name(target)}" if duplicate else f"Swapped {actions.key_name(source)} and {actions.key_name(target)}")

    # ---- screen ----
    @Property("QVariantMap", notify=screenChanged)
    def gif(self):
        return {"ready": bool(self._images), "frames": len(self._images), "seconds": sum(self._delays) / 1000,
                "name": Path(self.cfg["screen"]["path"]).name if self.cfg["screen"]["path"] else "",
                "fill": self.cfg["screen"]["fill"], "speed": self.cfg["screen"]["speed"],
                "total": len(self._src[0]) if self._src else 0, "note": self._note, "progress": self._progress}

    def _load(self, path, quiet=False):
        path = Path(path)
        try:
            src = screen.load_all(path, self.cfg["screen"]["fill"])
        except (ValueError, OSError) as e:
            if not quiet:
                self.toast.emit(f"Could not open that file: {e}")
            return False
        self._src, self._note = src, ""
        self._plan()
        return True

    def _plan(self):
        self._frames, self._delays = screen.plan(*self._src, speed=self.cfg["screen"]["speed"])
        self._images = [QImage(f.tobytes(), 128, 128, 384, QImage.Format_RGB888).copy() for f in self._frames]
        self._i, self._next = 0, 0.0
        self.screenChanged.emit()
        self.frameChanged.emit()

    @Slot(QUrl)
    def openGif(self, url):
        if self.service.uploading:
            self.toast.emit("Wait until the GIF is sent")
            return
        path = Path(url.toLocalFile())
        if self._load(path):
            try:
                path = path.resolve().relative_to(ROOT)
            except ValueError:
                pass
            self._edit(undo=False, screen={**self.cfg["screen"], "path": str(path)})
            self.screenChanged.emit()

    @Slot(str, "QVariant")
    def setScreen(self, name, value):
        self._edit(undo=False, screen={**self.cfg["screen"], name: bool(value) if name == "fill" else float(value)})
        if self._src:
            self._load(ROOT / self.cfg["screen"]["path"]) if name == "fill" else self._plan()

    @Slot()
    def uploadGif(self):
        if self._frames and not self.service.uploading:
            self._progress, self._note, self._sending_since = 0.0, "", 0.0
            self.service.upload(screen.build(self._frames, self._delays), self._uploaded.emit)
            self.screenChanged.emit()
            self.statusChanged.emit()

    def _on_uploaded(self, err):
        self._progress = -1.0
        self._note = f"Sending stopped: {err}" if err else "Sent. It is on your keyboard now."
        self.screenChanged.emit()
        self.statusChanged.emit()                   # or the page would stay on "Sending"

    @Property(float, notify=statusChanged)
    def progress(self):
        """Share of the GIF the keyboard has confirmed, or -1 when nothing is being sent."""
        return self._progress

    @Property(str, notify=statusChanged)
    def sendLeft(self):
        """Time left, from how fast the keyboard has taken the GIF so far."""
        past = time.monotonic() - self._sending_since
        if self._progress < .03 or past < 2:
            return ""
        left = past / self._progress * (1 - self._progress)
        return ("Almost done" if left < 5 else f"About {5 * round(left / 5)} s left" if left < 90 else f"About {round(left / 60)} min left")

    # ---- settings ----
    @Property("QVariantMap", notify=changed)
    def prefs(self):
        return {"wireless": self.cfg["wireless"], "lock": self.cfg["away"]["lock"],
                "minutes": self.cfg["away"]["minutes"], "autostart": autostart(), **self.cfg["device"]}

    @Slot(str, "QVariant")
    def setPref(self, name, value):
        if name == "wireless" and value in ("keep", "picture", "builtin"):
            self._edit(stored=True, undo=False, wireless=value)
        elif name in ("lock", "minutes"):
            self._edit(undo=False, away={**self.cfg["away"], name: bool(value) if name == "lock" else int(value)})
        elif name in ("sleep", "response"):
            lo, hi = (0, 3) if name == "sleep" else (1, 5)
            self._edit(stored=True, undo=False, device={**self.cfg["device"], name: min(hi, max(lo, int(value)))})
        elif name in ("lock_win", "lock_alttab", "lock_altf4"):
            self._edit(stored=True, undo=False, device={**self.cfg["device"], name: bool(value)})
        elif name == "autostart":
            set_autostart(bool(value))
            self.changed.emit()

    # ---- games ----
    def syncGames(self):
        g = self.cfg["games"]
        self._watcher.start() if g["apex"] else self._watcher.stop()
        self._live.start() if g["live_test"] else self._live.stop()

    def stopGames(self):
        self._watcher.stop()
        self._live.stop()

    @Property("QVariantMap", notify=changed)
    def games(self):
        got = self._live.total
        useful = {k.lower() for k in got} & live.USEFUL
        if self._live.error:
            state = "Cannot listen: " + self._live.error
        elif useful:
            state = "It works: Apex sends health or ultimate events."
        elif self._live.connected:
            state = "Apex is connected. No health or ultimate events yet."
        elif got:
            state = "Apex connected earlier, without health or ultimate events."
        else:
            state = "Waiting for Apex to connect."
        return {**self.cfg["games"], "state": state, "launch": live.LAUNCH}

    @Property("QVariantMap", constant=True)
    def gameKeys(self):
        return {e: [{"id": n, "name": n or "Off"} for n in games.key_names(e)] for e in games.EVENTS}

    @Slot(str, "QVariant")
    def setGame(self, name, value):
        if name in ("apex", "live_test"):
            value = bool(value)
        elif name not in games.EVENTS or value not in games.key_names(name):
            return
        self._edit(undo=False, games={**self.cfg["games"], name: value})
        self.syncGames()

    @Slot(str)
    def tryGame(self, event):
        """Shows the effect on the keyboard and in the preview."""
        if event in games.EVENTS:
            name = self.cfg["games"][event]
            self.service.overlay.fire(event, games.CENTER.get(games.HID.get(name), games.MOUSE_SIDE), force=True)

    @Slot()
    def copyLaunch(self):
        QGuiApplication.clipboard().setText(live.LAUNCH)
        self.toast.emit("Launch options copied")

    @Slot()
    def resend(self):
        self._edit(undo=False, applied={k: "" for k in self.cfg["applied"]})
        self.service.resend()

    @Slot(QUrl)
    def exportTo(self, url):
        config.save(self.cfg, Path(url.toLocalFile()))
        self.toast.emit("Backup saved")

    @Slot(QUrl)
    def importFrom(self, url):
        try:
            new = config.parse(json.loads(Path(url.toLocalFile()).read_text("utf-8")), strict=True)
            for link in ("wired", "wireless"):  # everything it would store must pass the guard first
                for _, steps in stored_jobs(new, link).values():
                    guard.check(steps)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, RecursionError, guard.Blocked):
            self.toast.emit("That is not a PD75M Control backup")
            return
        self._edit(stored=True, **{k: new[k] for k in ("lighting", "builtin", "scenes", "wireless", "actions", "away", "device")})
        self.toast.emit("Backup restored")


def launch_command():
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{ROOT / "PD75M Control.pyw"}" --tray'


def autostart():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0] == launch_command()
    except OSError:
        return False


def set_autostart(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def icon():
    return QIcon(str(Path(__file__).parent.parent / "assets" / "icon.ico"))


def is_away(cfg):
    from . import away
    minutes = cfg["away"]["minutes"]
    return (cfg["away"]["lock"] and away.is_locked()) or (minutes > 0 and away.idle_seconds() > minutes * 60)


def make_engine(backend):
    BoardItem.source = backend
    qmlRegisterType(BoardItem, "PD75M", 1, 0, "BoardItem")
    qmlRegisterType(ScreenItem, "PD75M", 1, 0, "ScreenItem")
    engine, problems = QQmlApplicationEngine(), []
    engine.warnings.connect(lambda w: problems.extend(x.toString() for x in w))
    engine.rootContext().setContextProperty("app", backend)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).parent / "qml" / "Main.qml")))
    if not engine.rootObjects():
        raise RuntimeError("the interface could not be loaded: " + "; ".join(problems))
    return engine


def main():
    QQuickStyle.setStyle("Basic")
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PD75M.Control")   # our own taskbar icon, not Python's
    qt = QApplication(sys.argv)
    qt.setApplicationName("PD75M Control")
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(icon())
    sock = QLocalSocket()
    sock.connectToServer("pd75m-control")
    if sock.waitForConnected(300):      # already running: show that window instead of adding a second writer
        return 0
    server = QLocalServer()
    if not server.listen("pd75m-control"):
        return 1
    try:
        claim_writer()                  # settles two launches at the same moment, and hwtest.py
    except Interlock:
        return 1
    from .audio import Meter
    backend = Backend(config.load(), meter=Meter(), away=is_away)
    engine = make_engine(backend)
    win = engine.rootObjects()[0]

    def show():
        win.show()
        win.raise_()
        win.requestActivate()

    closing = QTimer(interval=50)
    closing.timeout.connect(lambda: None if backend.service.alive else qt.quit())

    def quit_():
        """Leaves only when the worker is done: a save or upload is never cut off."""
        if backend.service.saving:
            tray.showMessage("PD75M Control", "Finishing the save, then closing. Keep the keyboard connected.")
        try:
            backend.save()
        except OSError:
            pass                        # a full disk must not keep the app from closing
        backend.service.request_stop()
        win.hide()
        closing.start()

    def session_ending(manager):
        if backend.service.saving:      # ask Windows to wait, and say why
            ctypes.windll.user32.ShutdownBlockReasonCreate(wintypes.HWND(int(win.winId())), "Saving to the keyboard")
            manager.cancel()
    qt.commitDataRequest.connect(session_ending, Qt.DirectConnection)
    qt.aboutToQuit.connect(backend.service.stop)
    qt.aboutToQuit.connect(backend.meter.stop)
    server.newConnection.connect(show)
    tray, menu = QSystemTrayIcon(icon()), QMenu()
    tray.setToolTip("PD75M Control")

    def fill_menu():
        menu.clear()
        items = [(s["name"], lambda _=0, i=i: backend.useScene(i), s["active"]) for i, s in enumerate(backend.scenes)]
        for item in items + [None, ("Open PD75M Control", show, None), ("Quit", quit_, None)]:
            if item is None:
                menu.addSeparator()
                continue
            act = QAction(item[0], menu)
            if item[2] is not None:
                act.setCheckable(True)
                act.setChecked(item[2])
            act.triggered.connect(item[1])
            menu.addAction(act)
    menu.aboutToShow.connect(fill_menu)
    fill_menu()
    tray.setContextMenu(menu)
    tray.activated.connect(lambda r: show() if r != QSystemTrayIcon.Context else None)
    tray.show()
    backend.service.start()
    backend.syncGames()
    qt.aboutToQuit.connect(backend.stopGames)
    if "--tray" not in sys.argv:
        show()
    return qt.exec()
