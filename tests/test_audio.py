import time

import numpy as np
import pytest
from pd75m import audio
from pd75m.audio import BANDS, RATE, WINDOW, Meter, State, step


def tone(hz, amp=0.3, t0=0.0, n=WINDOW):
    return amp * np.sin(2 * np.pi * hz * (t0 + np.arange(n) / RATE))


def settle(make, seconds=1.0, state=None, dt=1 / 30):
    state = state or State()
    for i in range(int(seconds / dt)):
        state = step(state, make(i * dt), dt)
    return state


@pytest.mark.parametrize("hz", [48, 100, 440, 1000, 3000, 10000])
def test_tone_lands_in_its_band(hz):
    s = settle(lambda t: tone(hz, t0=t))
    edges = 40 * 300 ** (np.arange(BANDS + 1) / BANDS)
    band = int(np.searchsorted(edges, hz)) - 1
    assert abs(int(np.argmax(s.levels)) - band) <= 1 and max(s.levels) > 0.9


def test_quiet_and_loud_music_both_move():
    for amp in (0.003, 0.9):
        assert max(settle(lambda t: tone(500, amp, t)).levels) > 0.9


def test_silence_noise_floor_and_bad_samples():
    assert settle(lambda t: np.zeros(WINDOW)) == State()
    assert not any(settle(lambda t: tone(1000, 1e-4, t)).levels)
    s = step(State(), np.full(WINDOW, np.nan), 0.03)
    assert np.isfinite(s.levels).all()


def test_fast_attack_smooth_release():
    up = step(State(), tone(500), 1 / 30)
    assert max(up.levels) > 0.8
    down = step(up, np.zeros(WINDOW), 1 / 30)
    assert 0.6 < max(down.levels) / max(up.levels) < 0.95
    assert not any(settle(lambda t: np.zeros(WINDOW), 3, up).levels)


def test_beat_fires_on_kicks_not_on_steady_bass_or_treble():
    s = settle(lambda t: tone(70, t0=t), 2)
    assert s.beat < 0.05
    quiet = settle(lambda t: tone(3000, 0.3, t), 1)
    assert quiet.beat == 0
    assert step(quiet, tone(60, 0.5) + tone(3000), 1 / 30).beat == 1


def test_values_stay_in_range_on_random_audio():
    rnd, s = np.random.default_rng(1), State()
    for _ in range(300):
        s = step(s, rnd.normal(0, rnd.choice([0, .01, 1, 5]), WINDOW), rnd.uniform(0, .2))
        assert len(s.levels) == BANDS and all(0 <= v <= 1 for v in s.levels) and 0 <= s.beat <= 1


def wait_for(cond, seconds=2):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def playing(stopped):
    while not stopped():
        time.sleep(0.005)
        yield tone(500, n=800)


def test_meter_runs_stops_and_restarts():
    m = Meter(playing)
    assert m.levels() == audio.ZERO and m.beat() == 0
    for _ in range(2):
        m.start()
        m.start()
        assert wait_for(lambda: max(m.levels()) > 0.5)
        m.stop()
        assert m.levels() == audio.ZERO and not m._thread.is_alive()
    m.stop()


def test_meter_survives_errors_and_device_changes():
    calls = []

    def flaky(stopped):
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("no device")
        if len(calls) < 5:
            return              # default device changed
        yield from playing(stopped)
    m = Meter(flaky, retry=0.01)
    m.start()
    assert wait_for(lambda: max(m.levels()) > 0.5) and len(calls) == 5
    m.stop()


def test_stalled_device_reads_as_silence():
    def stall(stopped):
        for _ in range(10):
            time.sleep(0.01)
            yield tone(500)
        while not stopped():
            time.sleep(0.01)
    m = Meter(stall)
    m.start()
    assert wait_for(lambda: max(m.levels()) > 0.5)
    assert wait_for(lambda: m.levels() == audio.ZERO, 1.5)
    m.stop()
