"""Live sound levels of whatever the PC is playing (WASAPI loopback), for the music effect.
Samples are measured and dropped at once: nothing is recorded or stored."""
import sys
import threading
import time
import warnings
from dataclasses import dataclass

import numpy as np

BANDS, LOW, HIGH = 16, 40.0, 12000.0
RATE, WINDOW, HOP = 48000, 2048, 1600       # 30 updates per second
SILENCE = 3e-4                              # about -70 dBFS: hiss below this counts as silence
ATTACK, RELEASE, GAIN_FADE, BEAT_FADE = 0.012, 0.22, 6.0, 0.16      # seconds
ZERO = (0.0,) * BANDS


@dataclass(frozen=True)
class State:
    levels: tuple = ZERO
    beat: float = 0.0
    peak: float = 0.0           # loudest recent band, for automatic gain
    bass: float = 0.0           # recent bass average, for spotting beats


def spectrum(samples, rate=RATE):
    """Strength of each log-spaced band in a mono block. Treble is lifted, since music has less of it."""
    n = len(samples)
    mag = np.abs(np.fft.rfft(samples * np.hanning(n))) * 4 / n
    edges = LOW * (HIGH / LOW) ** (np.arange(BANDS + 1) / BANDS)
    idx = np.clip(np.round(edges * n / rate).astype(int), 1, len(mag) - 1)
    raw = np.array([np.sqrt(np.sum(mag[a:max(b, a + 1)] ** 2)) for a, b in zip(idx, idx[1:])])
    return raw * (np.sqrt(edges[1:] * edges[:-1]) / 1000) ** 0.35


def step(state, samples, dt, rate=RATE):
    """Pure: previous state + a mono block of audio + elapsed seconds -> new state."""
    samples = np.nan_to_num(np.asarray(samples, dtype=np.float64), posinf=0, neginf=0)
    raw = spectrum(samples, rate)
    top, bass = float(raw.max()), float(raw[:3].max())
    quiet = float(np.sqrt(np.mean(samples ** 2))) < SILENCE
    peak = max(top, state.peak * float(np.exp(-dt / GAIN_FADE)))
    target = np.zeros(BANDS) if quiet or peak <= 0 else np.clip(raw / peak, 0, 1) ** 0.6
    old = np.array(state.levels)
    rate_of = np.where(target > old, 1 - np.exp(-dt / ATTACK), 1 - np.exp(-dt / RELEASE))
    levels = old + (target - old) * rate_of
    levels[levels < 0.004] = 0
    beat = state.beat * float(np.exp(-dt / BEAT_FADE))
    if not quiet and bass > 1.4 * state.bass and bass > 0.25 * peak:
        beat = 1.0
    average = state.bass + (bass - state.bass) * (1 - float(np.exp(-dt / 0.35)))
    return State(tuple(float(v) for v in np.clip(levels, 0, 1)), beat if beat > 0.004 else 0.0, peak, average)


def loopback(stopped):
    """Yields mono blocks from the default output. Returns when the default device changes."""
    if "soundcard" in sys.modules:          # the first import prepares COM for its thread; later threads must
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)
    import soundcard
    warnings.filterwarnings("ignore", category=soundcard.SoundcardRuntimeWarning)
    device = soundcard.default_speaker().id
    with soundcard.get_microphone(device, include_loopback=True).recorder(RATE, channels=2, blocksize=4800) as r:
        check = time.monotonic() + 2
        while not stopped():
            time.sleep(HOP / RATE * 0.6)    # let sound collect, so reading rarely has to poll
            yield r.record(numframes=HOP).mean(axis=1)
            if time.monotonic() > check:
                if soundcard.default_speaker().id != device:
                    return
                check = time.monotonic() + 2


class Meter:
    def __init__(self, source=loopback, retry=1.0):
        self._source, self._retry = source, retry
        self._state, self._fresh = State(), 0.0
        self._stop = self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive() and not self._stop.is_set():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(self._stop,), name="pd75m-audio", daemon=True)
        self._thread.start()

    def stop(self):
        if self._stop:
            self._stop.set()
            if self._thread is not threading.current_thread():
                self._thread.join(2)
        self._fresh = 0.0

    def levels(self):
        return self._now().levels

    def beat(self):
        return self._now().beat

    def _now(self):
        # A stalled or missing device must read as silence, not as a frozen picture.
        return self._state if time.monotonic() - self._fresh < 0.5 else State()

    def _loop(self, stop):
        while not stop.is_set():
            wait = 0.05
            try:
                window, state, last = np.zeros(WINDOW), State(), time.monotonic()
                for block in self._source(stop.is_set):
                    if stop.is_set():
                        return
                    window = np.concatenate((window, block))[-WINDOW:]
                    now = time.monotonic()
                    state, last = step(state, window, min(0.2, now - last)), now
                    self._state, self._fresh = state, now
            except Exception:               # no device, unplugged, driver hiccup: try again shortly
                wait = self._retry
            stop.wait(wait)
