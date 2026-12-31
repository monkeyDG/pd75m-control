"""The interface loads without warnings, and its colors keep WCAG AA contrast."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
QML = ROOT / "pd75m" / "qml"
T = dict(re.findall(r'property color (\w+): "(#\w{6})"', (QML / "Theme.qml").read_text("utf-8")))


def rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def lum(c):
    c = [x / 255 for x in c]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def contrast(a, b):
    a, b = sorted((lum(a), lum(b)), reverse=True)
    return (a + .05) / (b + .05)


@pytest.mark.parametrize("ink", ["textPrimary", "textSecondary", "accent", "warning"])
@pytest.mark.parametrize("ground", ["surface", "raised"])
def test_text_contrast(ink, ground):
    assert contrast(rgb(T[ink]), rgb(T[ground])) >= 4.5


def test_primary_button_and_control_edges():
    assert contrast(rgb(T["accentInk"]), rgb(T["accent"])) >= 4.5
    assert min(contrast(rgb(T["outline"]), rgb(T[g])) for g in ("surface", "raised")) >= 3


@pytest.mark.parametrize("behind", [(255, 255, 255), (255, 0, 255), (0, 255, 255), (255, 225, 0), (0, 0, 0)])
def test_text_on_glass_over_the_brightest_keys(behind):
    a = float(re.search(r"Theme\.raised, ([.\d]+)\)", (QML / "Glass.qml").read_text("utf-8"))[1])
    ground = [a * t + (1 - a) * b for t, b in zip(rgb(T["raised"]), behind)]
    assert contrast(rgb(T["textPrimary"]), ground) >= 4.5
    assert contrast(rgb(T["textSecondary"]), ground) >= 4.5


def test_only_theme_colors_and_four_text_sizes():
    for f in QML.glob("*.qml"):
        text = f.read_text("utf-8")
        if f.name not in ("Theme.qml", "ColorField.qml"):       # the palette itself needs real colors
            assert not re.findall(r'"#[0-9a-f]{6}"', text.replace('"#ff00ff"', "")), f.name
            assert "Gradient" not in text, f.name
    assert set(re.findall(r"\[(\d+), \d+, (\d+)\]", (QML / "Txt.qml").read_text("utf-8"))) == {("28", "600"), ("18", "600"), ("14", "400"), ("12", "400")}


def test_interface_loads_without_warnings():
    code = ("from pd75m import app as A, config\nfrom PySide6.QtWidgets import QApplication\nfrom PySide6.QtQuickControls2 import QQuickStyle\n"
            "QQuickStyle.setStyle('Basic'); q = QApplication([]); config.save = lambda *a: None; b = A.Backend(config.defaults())\n"
            "w = []; e = A.make_engine(b); e.warnings.connect(lambda x: w.extend(i.toString() for i in x)); r = e.rootObjects()[0]\n"
            "for t in range(4):\n    r.setProperty('tab', t); q.processEvents()\n"
            "b.setSource('builtin'); q.processEvents(); print('WARN' if w else 'CLEAN', w, flush=True)\nimport os; os._exit(0)")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=40, env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen"})
    assert "CLEAN" in out.stdout, out.stdout + out.stderr
