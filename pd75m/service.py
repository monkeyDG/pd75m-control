"""Background worker: finds the keyboard, stores settings once, and runs the live lighting."""
import ctypes
import hashlib
import threading
import time

from . import actions, config, effects, games, guard, macros, packets as P
from .device import DeviceError, Interlock, JOURNAL, Keyboard, Later, find

FPS = 30
SETTLE = 1.2            # seconds without further changes before a setting is stored
MAX_FAULTS = 5          # then only try one live frame now and then
RETRY, LATER = 15, 60


def live_keys(cfg):
    return {int(h): s for h, s in cfg["lighting"]["keys"].items()}


def _builtin(cfg):
    b = cfg["builtin"]
    return dict(mode=b["mode"], rgb=tuple(b["color"]), colorful=b["colorful"], brightness=b["brightness"],
                speed=b["speed"], direction=b["direction"])


def stored_jobs(cfg, link):
    """Settings the keyboard keeps by itself: {name: (fingerprint, steps)}.
    Fingerprints describe the setting, not the link, so switching cable/2.4G does not rewrite flash."""
    def fp(*parts):
        return hashlib.sha256(b"|".join(parts)).hexdigest()
    wired, jobs = link == "wired", {}
    if wired:
        used = actions.macro_list(cfg)
        if used:                                # before the key map that refers to them
            t = macros.table(used)
            jobs["macros"] = fp(t), P.wired_macros(t)
        if cfg["device"] != config.defaults()["device"] or "device" in cfg["applied"]:
            steps = P.wired_settings(**cfg["device"])
            jobs["device"] = fp(steps[2].data), steps
    elif actions.macro_list(cfg):
        return {}                               # macro keys can only be stored by cable
    base = actions.records(cfg, "base")
    if base or "keymap" in cfg["applied"]:      # never touch the keys until the user changes one
        jobs["keymap"] = fp(P.key_table(base)), (P.wired_keymap if wired else P.wireless_keymap)(base)
    fn = actions.records(cfg, "fn")
    if fn or "fnmap" in cfg["applied"]:         # never touch the Fn layer until the user changes it
        jobs["fnmap"] = fp(P.key_table(fn)), (P.wired_keymap if wired else P.wireless_keymap)(fn, fn=True)
    onboard = cfg["lighting"]["source"] == "builtin"
    if onboard or (not wired and cfg["wireless"] == "builtin"):
        b = _builtin(cfg)
        jobs["light"] = fp(repr(sorted(b.items())).encode()), (P.wired_mode if wired else P.wireless_mode)(**b)
    elif not wired and cfg["wireless"] == "picture":
        still = effects.still(live_keys(cfg))
        jobs["light"] = fp(b"picture", P.light_table(still)), P.wireless_static(still)
    return jobs


class Service:
    def __init__(self, cfg, on_status=lambda **kw: None, opener=Keyboard.open, finder=find, save=config.save,
                 meter=None, away=lambda cfg: False, journal=JOURNAL):
        self.cfg, self.on_status, self._open, self._find, self._save = cfg, on_status, opener, finder, save
        self.clock = effects.Clock(cfg["lighting"]["speed"])
        self.meter, self._away = meter, away
        self.overlay = games.Overlay()
        self.journal, self._cleared, self._resend = journal, False, False
        self._stop, self._wake = threading.Event(), threading.Event()
        self._upload = None
        self._boards, self._faults = {}, 0
        self._retry_at = self._later = 0.0
        self._changed_at = -1e9
        self._dim, self._is_away = 1.0, False
        self.links = set()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._loop, name="pd75m", daemon=True)
        self._thread.start()

    def request_stop(self):
        self._stop.set()
        self._wake.set()

    def stop(self):
        """Returns once the worker is done. No time limit: a save in progress must never be cut off."""
        self.request_stop()
        if self._thread:
            self._thread.join()

    @property
    def alive(self):
        return self._thread is not None and self._thread.is_alive()

    @property
    def saving(self):
        return any(b.saving for b in list(self._boards.values()))

    @property
    def interrupted(self):
        return self.journal.is_set() and not self.saving      # it is also set during every normal save

    def confirm_restarted(self):
        """The user has switched the keyboard off and on after an interrupted save."""
        if self.interrupted:
            self._cleared = True
            self._wake.set()

    def resend(self):
        self._resend = True         # for the worker: waiting here would freeze the window during an upload
        self.changed()

    @property
    def uploading(self):
        return self._upload is not None

    def changed(self, cfg=None):
        """A stored setting changed; it is sent once the user stops adjusting."""
        if cfg is not None:
            self.cfg = cfg
        self._changed_at = time.monotonic()
        self._wake.set()

    def upload(self, image, done):
        if self._upload:
            raise RuntimeError("an upload is already running")
        self._upload = (P.lcd_upload(image, slot=2), done)
        self._wake.set()

    def _status(self, **kw):
        self.on_status(links=sorted(self.links), **kw)

    def _refresh(self):
        present = self._find()
        for link in list(self._boards):
            if link not in present:             # unplugged: a reconnect starts clean
                self._boards.pop(link).close()
        if set(present) != self.links:
            self._faults = 0
        self.links = set(present)
        for link in present:
            if link not in self._boards:
                try:
                    self._boards[link] = self._open(link)
                except DeviceError:
                    if link == "wired" or "wired" not in present:
                        raise               # a dongle that cannot be opened must not stop the cable

    def _drop_dead_handles(self):
        """After a glitch, reopen on the next scan. An interrupted save stays locked through the journal."""
        for link in list(self._boards):
            self._boards.pop(link).close()

    def _align(self):
        """A complete live frame proves the keyboard is listening for commands, not waiting for old data."""
        if not self._boards["wired"].aligned:
            self._boards["wired"].run(P.stream_frame(self._dimmed(self.frame())))

    def _apply_stored(self, link):
        if time.monotonic() - self._changed_at < SETTLE:
            return
        board = self._boards[link]
        for name, (fp, steps) in stored_jobs(self.cfg, link).items():
            if self.cfg["applied"].get(name) == fp:
                continue
            if link == "wireless" and self._wireless_awake() is None:
                self._level = None              # it fell asleep; saving waits until it is back
                self._status(battery=None)
                return
            self._status(saving=True)
            if link == "wired":
                self._align()
            if self.cfg["applied"].get(name) != "":     # until it is complete, assume nothing about the keyboard
                self._applied({name: ""})
            self._cleared = False
            board.run(steps)
            for other in self._boards.values():
                if other is not board:
                    other.forget()              # same keyboard: what that link stored last is no longer there
            self._applied({name: fp})
            self._status(saved=True)

    def _applied(self, new):
        self.cfg["applied"] = {**self.cfg["applied"], **new}
        self._save(self.cfg)

    def _wireless_awake(self):
        try:
            r = self._boards["wireless"].run(P.wireless_battery())
            return r[3] if r[3] <= 100 else None
        except DeviceError:
            return None

    def frame(self):
        """What the keys should look like right now (also drives the on-screen preview)."""
        light = self.cfg["lighting"]
        bands = self.meter.levels() if self.meter else None
        colors = effects.frame(live_keys(self.cfg), self.clock.phase(light["speed"]), light["brightness"], bands)
        return self.overlay.apply(colors, light["brightness"])

    def _dimmed(self, colors):
        self._dim += max(-0.06, min(0.06, (0.0 if self._is_away else 1.0) - self._dim))
        return colors if self._dim > 0.99 else {h: tuple(int(c * self._dim) for c in v) for h, v in colors.items()}

    def _loop(self):
        winmm = ctypes.WinDLL("winmm")
        winmm.timeBeginPeriod(1)        # precise short waits, as the vendor app does
        try:
            self._work()
        finally:
            winmm.timeEndPeriod(1)
            for b in self._boards.values():
                b.close()

    def _work(self):
        next_scan = battery_at = 0.0
        message = ""
        while not self._stop.is_set():
            now = time.monotonic()
            try:
                if self._cleared:
                    self._cleared = False
                    self._drop_dead_handles()       # reopened handles start unaligned
                    self._applied({k: "" for k in self.cfg["applied"]})     # store everything afresh
                    self.journal.clear()
                    self._faults, message, next_scan = 0, "", 0.0
                if self._resend:
                    self._resend = False
                    for b in self._boards.values():
                        b.forget()
                if now >= next_scan:
                    next_scan = now + 2
                    self._refresh()
                    self._is_away = bool(self._away(self.cfg))
                    self._status(message=message)
                healthy = self._faults < MAX_FAULTS or now >= self._retry_at
                if self._upload and "wired" in self._boards:
                    self._run_upload()
                    continue
                if "wired" in self._boards:
                    if healthy:
                        if self._faults >= MAX_FAULTS:
                            self._boards["wired"].run(P.stream_frame(self._dimmed(self.frame())))
                            self._faults = 0
                        if now >= self._later:
                            message = ""
                            try:
                                self._apply_stored("wired")
                            except Later as e:
                                message, self._later = str(e), now + LATER
                        if self.cfg["lighting"]["source"] == "live":
                            self._boards["wired"].run(P.stream_frame(self._dimmed(self.frame())))
                            self._faults = 0
                            self._stop.wait(max(0, 1 / FPS - (time.monotonic() - now)))
                            continue
                elif "wireless" in self._boards and healthy:
                    if now >= battery_at:
                        battery_at = now + 15
                        self._level = self._wireless_awake()
                        self._status(battery=self._level, message=message)
                    if self._level is not None:
                        self._apply_stored("wireless")
                        message = ""
                self._wake.wait(0.5)
                self._wake.clear()
            except Exception as e:                  # the worker must survive anything, and say what happened
                if not isinstance(e, (Interlock, guard.Blocked, OSError)):
                    self._faults += 1
                    self._retry_at = time.monotonic() + RETRY
                    self._drop_dead_handles()
                message = str(e) or type(e).__name__
                self._status(message=message)
                self._stop.wait(1.5)

    _level = None

    def _run_upload(self):
        steps, done = self._upload
        self._cleared = False
        try:
            self._align()
            self._boards["wired"].run(steps, progress=lambda i, n: self._status(progress=i / n)
                                      if i % 8 == 0 or i == n else None)
            err = None
        except Exception as e:
            err = e
        self._upload = None
        done(err)
