"""Staged check on the real keyboard, safest first. Usage: hwtest.py query|live|swap|settings|rf-picture|gif FILE
Every stage goes through the same guard as the app and stops at the first unexpected reply."""
import ctypes
import faulthandler
import sys
import time
from pathlib import Path

from pd75m import actions, config, effects, packets as P, screen, service
from pd75m.device import Keyboard, find


def wired():
    """The keyboard must confirm a complete live frame before anything is stored."""
    k = Keyboard.open("wired")
    k.run(P.stream_frame(effects.frame(service.live_keys(cfg), 0)))
    return k


cfg, stage = config.load(), sys.argv[1]
ctypes.WinDLL("winmm").timeBeginPeriod(1)
if stage != "gif":                         # never hang silently; an upload must not be cut off
    faulthandler.dump_traceback_later(40, exit=True)
print("links:", sorted(find()), flush=True)
if stage == "query":                       # reads only, 2.4G
    k = Keyboard.open("wireless")
    for name, s in (("online", P.wireless_online()), ("battery", P.wireless_battery())):
        try:
            print(name, k.run(s)[:8].hex(" "))
        except Exception as e:
            print(name, "->", e)
elif stage == "live":                      # RAM only: nothing is stored
    k, keys, n, t0 = Keyboard.open("wired"), service.live_keys(cfg), 0, time.monotonic()
    print("first ack:", k.run(P.stream_frame(effects.frame(keys, 0)))[:8].hex(" "))
    while time.monotonic() - t0 < 15:
        k.run(P.stream_frame(effects.frame(keys, time.monotonic() / effects.period(cfg["lighting"]["speed"]))))
        n += 1
    print(f"{n} frames, {n / 15:.1f} fps, no errors")
elif stage == "swap":                      # one stored write
    k = wired()
    print("swap stored, ack:", k.run(P.wired_keymap(actions.records(cfg, "base")))[:8].hex(" "))
elif stage == "settings":                  # one stored write of the values it already has
    k = wired()
    print("settings stored, ack:", k.run(P.wired_settings(**cfg["device"]))[:8].hex(" "))
elif stage == "rf-picture":                # one stored picture over 2.4G, timing every packet
    k, times = Keyboard.open("wireless"), [time.perf_counter()]
    print("battery", k.run(P.wireless_battery())[3], "%")
    k.run(P.wireless_static(effects.still(service.live_keys(cfg))), progress=lambda i, n: times.append(time.perf_counter()))
    print("ms per packet:", [round((b - a) * 1000) for a, b in zip(times, times[1:])])
elif stage == "gif":                       # one stored write of the given GIF
    frames, delays = screen.load(Path(sys.argv[2]))
    k, t0 = wired(), time.monotonic()
    k.run(P.lcd_upload(screen.build(frames, delays), 2),
          progress=lambda i, n: print(f"{i}/{n}", flush=True) if i % 200 == 0 or i == n else None)
    print(f"uploaded in {time.monotonic() - t0:.0f}s")
else:
    sys.exit("unknown stage")
k.close()
