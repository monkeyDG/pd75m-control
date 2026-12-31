# PD75M Control

Unofficial, open-source software for the Armoury PD75M keyboard on Windows. It replaces the vendor's driver app for per-key RGB lighting, key remapping, 2.4G and the small LCD GIF screen.

I wrote it because the vendor app does not keep its real-time lighting setting and does not detect the keyboard's own 2.4G dongle.

<!-- SCREENSHOT: save one picture of the Lighting page as docs/screenshot.png -->
![The Lighting page of PD75M Control](docs/screenshot.png)

This project is not affiliated with or endorsed by Armoury or SONiX. It has been tried on one keyboard so far. **Use it at your own risk**, and read [Safety](#safety) first.

## Is this your keyboard?

The Armoury PD75M is a 75% mechanical keyboard with a small screen, sold in Canada in black, white and light blue.

| | |
|---|---|
| Models | BH7501-BK, BH7501-WH, BH7501-LB |
| USB name by cable | `Armoury PD75M`, version 1.00 |
| USB name of the 2.4G dongle | `Armoury PD75M 2.4G`, version 1.38 |

The app only talks to devices with exactly these names and versions. Many other keyboards share the same USB vendor and product number (05AC:024F), but they are different inside. Do not change the check to make another keyboard work.

## What works

| Feature | Cable | 2.4G |
|---|---|---|
| Detecting the keyboard | Works | Works, with battery level |
| Per-key live lighting (solid, starlight, breathe, shimmer, rainbow, music) | Works | Not possible: no command for it is known |
| Effects for Apex Legends key presses | New, not confirmed in the game yet | Not possible |
| Remapping keys | Works | Not confirmed |
| Still picture of your lighting, stored on the keyboard | Not offered | Not confirmed |
| The keyboard's 19 built-in effects | Not confirmed | Not confirmed |
| Fn layer | Not confirmed | Not confirmed |
| GIF on the screen | Not confirmed | Not offered: a long GIF would take over 20 minutes |
| Sleep time, key response, blocking Win / Alt+Tab / Alt+F4 | Not confirmed | Not offered |
| Macros | Switched off | Not offered |
| Clock sync | Switched off | Not offered |

- **Not confirmed**: built from the vendor app's protocol and tested against a simulated keyboard, but nobody has reported it working on a real one yet.
- **Switched off**: the code exists, but the app refuses to send it until it has been tested under supervision.

If you try something marked "not confirmed", please open an issue and say how it went.

## Install

You need Windows 10 or 11 and [Python](https://www.python.org/downloads/) 3.12 to 3.15 (developed on 3.14).

1. Download this repository (Code, then Download ZIP) and unpack it, or clone it.
2. Open a terminal in that folder and run:

   ```
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. Quit the vendor app completely, also from the tray. PD75M Control sends nothing while the vendor app runs.
4. Start it:

   ```
   .venv\Scripts\pythonw "PD75M Control.pyw"
   ```

If nothing appears, use `python` instead of `pythonw` to see the error. Closing the window leaves the app in the tray; use Quit there to stop it. Settings has a "Start with Windows" switch.

To remove it, turn that switch off, quit the app and delete the folder.

## How to use it

- **Lighting**: click or drag across keys, then choose an effect and a color. Double-click selects all keys with the same look. "My mix" is drawn by the PC, so it needs the cable and the running app. "Built-in effects" are saved on the keyboard and run without the app.
- **Keys**: click a key (Ctrl+click for several), then type to find what it should do: another key, a shortcut, a media command, a mouse button, or off. Drag one key onto another to swap them, or hold Ctrl to copy.
- **On both**: right-click for more, Ctrl+C and Ctrl+V to copy from one key to others, Ctrl+Z and Ctrl+Y to undo and redo.
- **Screen**: drop in a GIF, crop it, set the speed, then "Put on keyboard". Cable only, 128x128 pixels, at most 255 frames. Longer GIFs are thinned out.
- **Games**: short effects over your lighting while Apex Legends is in front, started by the ability keys you choose: a blue wave for the ultimate, a cyan ring for the tactical, the number row for healing. The app recognizes the game by its window title and looks only at those keys. It never opens, reads or changes the game. An optional test listens to Apex's official LiveAPI, which game servers have to allow. EA has not said anything about tools like this that we could find, so decide for yourself.
- **Settings**: what to show on 2.4G, turning the lights off when the PC is locked or idle, backup and restore.

Good to know before the first start:

- By cable, live lighting starts at once. It is not stored, but you will see the app's default colors.
- Nothing is stored on the keyboard until you change something.
- The keyboard cannot be read back, so the app does not know about remaps you made with the vendor app. The first key you change replaces that whole layer.
- A GIF replaces the second entry of the vendor app's screen list.
- Settings are kept in the `config` folder next to the app. The app makes no network connections. The music effect measures the sound level and records nothing.

## Safety

A wrong command could leave a keyboard unusable, so the app is built around not sending one:

- `pd75m/guard.py` is an allowlist. A complete command sequence must match a known shape before its first byte is sent. It shares no code with the part that builds the commands.
- The app contains no firmware, bootloader or factory reset command, and the guard refuses them.
- The first missing reply stops everything. If a save was cut off, the app sends nothing more, even after a restart, until you have switched the keyboard off and on and confirmed it.
- By cable, the keyboard must confirm a complete live lighting frame before anything is saved.
- Only one program may write at a time, and never while the vendor app runs.
- Saves are limited to 60 an hour, and unchanged settings are not saved again, to spare the keyboard's memory.

This lowers the risk. It does not remove it, and there is no warranty. Do not unplug the cable or switch the keyboard off during a save or upload. I know of no recovery tool if something goes wrong.

## Limits

- Windows only.
- Moving per-key effects need the cable. On 2.4G the keyboard can only show a stored picture or one built-in effect.
- A keyboard or dongle with another firmware version is not detected.
- Only the cable and the 2.4G dongle are supported.

If the app says "Not connected", this lists what Windows sees. It only reads names, so you can paste the result in an issue:

```
.venv\Scripts\python -c "import hid; [print(d['product_string'], hex(d['release_number']), d['interface_number'], hex(d['usage_page']), hex(d['usage'])) for d in hid.enumerate(0x05AC, 0x024F)]"
```

## How it was made

The protocol was worked out for interoperability by static analysis of the vendor's Windows app. The findings are in [docs/protocol](docs/protocol):

- [transport.md](docs/protocol/transport.md): detection, report formats, every known command, dangerous paths
- [config.md](docs/protocol/config.md): lighting, keys, settings
- [features.md](docs/protocol/features.md): settings, macros, clock and built-in effects in detail
- [lcd.md](docs/protocol/lcd.md): screen upload

The vendor's software is not included here. Much of this project was written with an AI assistant (Claude).

## Development

`packets.py` builds bytes, `guard.py` checks them, `device.py` is the only writer, `service.py` decides when, and `app.py` with `qml/` is the interface.

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

The tests use a simulated keyboard and cannot open a real one. They must all pass before a change goes near hardware.

`hwtest.py` holds the staged checks for a real keyboard: `query`, `live`, `swap`, `settings`, `rf-picture`, `gif FILE`. Quit the app first. `query` and `live` store nothing; the others do.

Rules for contributions:

- Never try unknown commands on a real keyboard. An unknown one could start the bootloader. Show where the command comes from first.
- Do not loosen `guard.py` without that evidence and a test.
- Do not add the vendor's files, firmware or pictures.

## License

[MIT](LICENSE). The packages in `requirements.txt` are installed separately and have their own licenses; Qt for Python (PySide6) is LGPL.
