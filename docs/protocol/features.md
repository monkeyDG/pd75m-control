# Feature notes: settings, macros, clock, built-in modes, storage

Static analysis of the vendor's `DeviceDriver.exe` 1.0.0.9 (base 0x400000). Written from static analysis, before any hardware test. The project README lists what has been confirmed since.
PROVEN = read directly from vendor code or data. INFERRED = likely, not shown by code.
"Proven" covers what the vendor SENDS. What the firmware does with it is known only from UI labels.
Offsets: wired p[n] = 0-based in the 64-byte payload. 2.4G = 0-based in the 32-byte payload; [31] = 8-bit sum of [0..30].

## 1. Settings (wired 0x413ca0, 2.4G 0x413f10)

PROVEN mapping (labels 0x4444a0, DB load 0x413380, click handlers 0x414f40 / 0x415090 / 0x4151e0):
+0x67c = Alt+Tab, +0x680 = Alt+F4, +0x684 = Win.

| field | wired data | 2.4G | values |
|---|---|---|---|
| constant | p[1]=01 | [4]=01 | meaning unknown |
| Alt+Tab lock | p[2] | [5] | 0/1 |
| Alt+F4 lock | p[3] | [6] | 0/1 |
| Win lock | p[4] | [7] | 0/1 |
| fn_switch | p[5] | [8] | 0/1; 0x419400 stores "0", 0x419580 stores "1"; 0=Momentary, 1=Toggle INFERRED |
| sleep_time | p[6] | [9] | 0 No Sleep, 1 = 1 min, 2 = 5 min, 3 = 30 min (AddItem data 0x43b1f4..0x43b314) |
| 00 | p[7] | [10] | constant |
| key_respondtime | p[8] | [11] | 1..5 = Level 1..5, UI default 2 (0x43b463..0x43b6c8, 0x43b761); whether 1 or 5 is faster is unknown |
| AA 55 | p[62..63] | [17..18] | marker |

Wired sequence: `04 18` ack; `04 17 01 00 00 00 00 00 01` ack; data (NO ack read); `04 02` ack. No `04 F0`.
2.4G: one packet, header `07 10 00 00`, normal echo ack.

Examples, with sleep 2 (5 min) and response 2:
- wired, no locks: `00 01 00 00 00 00 02 00 02` + zeros, p[62..63]=`AA 55`
- wired Win lock: `00 01 00 00 01 00 02 00 02` + zeros, p[62..63]=`AA 55`
- 2.4G, no locks:  `07 10 00 00 01 00 00 00 00 02 00 02 00 00 00 00 00 AA 55` + 12x00 + `1B`
- 2.4G Win lock:  `07 10 00 00 01 00 00 01 00 02 00 02 00 00 00 00 00 AA 55` + 12x00 + `1C`

All fields go in one packet, so always send all of them. No read-back was found, so the app must remember the last values.

## 2. Macros (wired 0x42d150, 2.4G 0x42d6d0)

PROVEN buffer (zero filled, 0xE00 max):
- 0x000..0x18F: 100 slots x 4 bytes. Slot i = u16 LE byte offset + 00 00. Macro without events = `FF FF FF FF`.
  Slots past the last macro stay `00 00 00 00` .
- Bodies from 0x190: u16 LE count of 4-byte events, 6x00, events. Next body at offset + 8 + 4*count.
- Every DB record emits its event AND a delay event, so count = 2 * records.
- No per-macro end marker. AA 55 is only at the end of the whole transfer.

| event | bytes |
|---|---|
| key down / up | `00 00 HID B0` / `00 00 HID 30` |
| mouse down / up | `00 00 BTN 90` / `00 00 BTN 10`; BTN 01 left, 02 right, 04 middle |
| delay | `lo hi 00 50`, u16 ms, vendor minimum 10 |

HID from VK via 0x450ef0. Modifiers are ordinary usages: LCtrl E0, LShift E1, LAlt E2, LWin E3, RCtrl E4, RShift E5, RAlt E6, RWin E7.
Limit: vendor refuses when (records + macros) * 8 > 2700.

Wired: `04 19` ack; `04 15`, p[8]=chunks, ack; 30 ms; chunks x 64 bytes (no ack); 30 ms; `04 02` ack. No `04 F0`.
chunks = end/64 + (1 if end%64==0 else 2). AA 55 in the last two bytes of the last chunk.
2.4G: only `09 LEN idx` + 28 bytes, 2 ms gap, no begin or commit. LEN=1C, but the LAST packet has LEN = end % 28 while still
carrying 28 bytes. packets = end/28 + (1 if end%28==0 else 2). AA 55 at packets*28-2.

Key record (0x4182c2..0x418371), 4 bytes at key_index*4 in the key layer: `06 idx mode loops`
- idx = 0-based position in the macro list, same order as the directory. Deleting a macro shifts later ones: rewrite macros and key map together.
- mode = play combo item data (0x40fe29..0x40ff92, saved by 0x411d90 as macro_value2):
  0 Play Once, 1 Play Multiple, 2 Stop when pressed again, 3 Release to stop (while held), 4 Click to play.
- loops = macro_value3: 1..255 when mode is 1, otherwise 0 (constructor 0x405c10).

Example "hi", 20 ms, F12 (key_index 13, table offset 52):
- 0x000: `90 01 00 00`
- 0x190: `08 00 00 00 00 00 00 00 | 00 00 0B B0 14 00 00 50 | 00 00 0B 30 14 00 00 50 | 00 00 0C B0 14 00 00 50 | 00 00 0C 30 14 00 00 50`
- end = 440. Wired: `04 15 00 00 00 00 00 00 08`, 512 bytes, AA 55 at 510.
- F12 record: once `06 00 00 00`; 5 times `06 00 01 05`; until pressed again `06 00 02 00`; while held `06 00 03 00`.
- 2.4G: 17 packets (idx 0..10 hex). Not shown = `09 1C idx`, zeros, sum (1C+09+idx).
  - 0:  `09 1C 00 90 01` + 26x00 + `B6`
  - 0E: `09 1C 0E 00 00 00 00 00 00 00 00 08 00 00 00 00 00 00 00 00 00 0B B0 14 00 00 50 00 00 0B 30 95`
  - 0F: `09 1C 0F 14 00 00 50 00 00 0C B0 14 00 00 50 00 00 0C 30 14 00 00 50 00 00 00 00 00 00 00 00 58`
  - 10: `09 14 10` + 26x00 + `AA 55 2C`

UNPROVEN: there was no vendor-made macro to compare with. Not known: firmware limits on macro
count or size, how "Click to play" differs from "Play Once", why the last 2.4G length is short, how a stuck key is handled if a
macro lacks its key-up. Validate that every down has an up.

## 3. Clock (wired 0x4235a0, 2.4G 0x4236d0)

PROVEN bytes for 2026-12-31 17:45:30 Thursday (YY = year % 2000, DOW 0 = Sunday), SLOT 1:
- wired: `04 18` ack; `04 28 00 00 00 00 00 00 01` ack; `00 01 5A 1A 0C 1F 11 2D 1E 00 04` + zeros, p[62..63]=`AA 55`, ack; `04 02` ack
- 2.4G: `0C 10 00 00 01 5A 1A 0C 1F 11 2D 1E 00 04 00 00 00 AA 55` + 12x00 + `1B`

SLOT = LCDViewList GetCurSel()+1. At connect 0x4207d0/0x420ec0 fills the list and selects item 0 (0x42101c), then the clock is
sent (0x434300 -> 0x434323 / 0x43433b). So the vendor sends SLOT 1 at connect; an empty list
gives 0. During use it follows the layer selected in the list (event 0x13).
The clock is the ONLY thing sent by the connect handler 0x434260. Flag +0x527c0 is set to 1 in 0x415c60; menu bit 0x80 is also needed.
No image data and no `04 72`, so it does not upload or erase a GIF. UNKNOWN: whether SLOT switches the displayed picture.
`5A` and `04` are constants of unknown meaning.

## 4. Built-in modes

config_func bits, PROVEN from 0x42a5a0: 01 brightness; 02 speed; 04 direction left/right; 08 direction up/down;
20 colour button + colorful checkbox; 10 RGB sliders. 10 and 20 always occur together here.
Direction, PROVEN from 0x42c090 and the button images at 0x437d9b..0x437ea7: 0 left, 1 right, 2 up, 3 down.
Brightness and speed max 5 (config.md). colorful 1 = multi-colour, 0 = use RGB.

| id | name | func | bright | speed | direction | colour / colorful |
|---|---|---|---|---|---|---|
| 0 | LED Off | 0 | - | - | - | - |
| 1 | Static | 49 | y | - | - | y |
| 2 | SingleOn | 51 | y | y | - | y |
| 3 | SingleOff | 51 | y | y | - | y |
| 4 | Glittering | 51 | y | y | - | y |
| 5 | Falling | 51 | y | y | - | y |
| 6 | Colourful | 3 | y | y | - | - |
| 7 | Breath | 51 | y | y | - | y |
| 8 | Spectrum | 3 | y | y | - | - |
| 9 | Outward | 51 | y | y | - | y |
| 10 | Scrolling | 59 | y | y | up 2 / down 3 | y |
| 11 | Rolling | 55 | y | y | left 0 / right 1 | y |
| 12 | Rotating | 55 | y | y | left 0 / right 1 | y |
| 13 | Explode | 51 | y | y | - | y |
| 14 | Launch | 51 | y | y | - | y |
| 15 | Ripples | 51 | y | y | - | y |
| 16 | Flowing | 55 | y | y | left 0 / right 1 | y |
| 17 | Pulsating | 51 | y | y | - | y |
| 18 | Tilt | 55 | y | y | left 0 / right 1 | y |
| 19 | Shuttle | 51 | y | y | - | y |

DB name column = string id 521..540 (LED Off = 540). DB default direction is 0 everywhere, also for mode 10, where the UI shows
0 as "down". Modes 6 and 8 have colorful=1 in the DB; keep it. No mode 20. 0x80 (128) = per-key picture.

## 5. Is the per-key picture stored?

- Sent only on worker event 0xB, posted by user actions (0x449550, 0x4498c0, 0x449aa0, 0x449f40), and by the wired
  factory-reset routine 0x4349e0. PROVEN.
- 2.4G (0x44b800): mode 0x80 packet, then the `14` picture packets, each echoed. Nothing follows; no commit. PROVEN.
- Wired (0x44b390) first calls 0x44b280: `04 18`; `04 13` p[8]=1; data `80 00 00 00 00 00 00 00 00 BRIGHT 00 00 00 00 AA 55`;
  `04 02`; `04 F0`. Then `04 18`; `04 23` p[8]=9; 576 bytes; `04 02`; `04 F0`. PROVEN.
- Connect: 0x434210 opens the devices and asks for the battery; 0x434260 reloads UI pages and sends only the clock. A direct-call
  search from all nine page loaders reached neither the task queue nor a send function. Picture, mode, keys, macros and settings
  are NOT re-sent at connect. PROVEN for direct calls; calls through UI control notifications were not followed.
- Conclusion INFERRED (strong): the keyboard stores all five, on both links. Otherwise they would be lost after every power
  cycle with the vendor app too. Not proven: which memory is used, its write endurance, or whether 2.4G stores at once.
- So treat every picture, mode, key, macro and settings write as a flash write: send on user action, never as animation.

## 6. Keep disabled

1. 2.4G `0F` (factory reset) and `1F`; the wired reset routine 0x4349e0.
2. Animation through picture (`04 23` / `14`), mode (`04 13` / `05`), key, macro or settings writes.
3. Macros over 2.4G: odd last length, no commit, no sample. Wired macros only after a supervised one-macro test.
4. Clock sync, until one supervised test shows whether SLOT changes the screen.
5. fn_switch = 1, sleep > 3, response outside 1..5, mode ids other than 0..19 and 0x80.
6. Screen upload `04 72`.
