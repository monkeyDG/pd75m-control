import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]


import pytest
from pd75m import device, guard


@pytest.fixture(autouse=True)
def no_real_keyboard(monkeypatch, tmp_path):
    """Tests can never open the real keyboard or touch the real interrupted-save marker."""
    def refuse(*a, **k):
        raise AssertionError("a test tried to open the real keyboard")
    monkeypatch.setattr(device.HidPort, "__init__", refuse)
    monkeypatch.setattr(device.JOURNAL, "path", tmp_path / "interrupted")


@pytest.fixture
def supervised(monkeypatch):
    """As if macros and the clock had been released after a supervised test."""
    monkeypatch.setattr(guard, "UNTESTED", set())
