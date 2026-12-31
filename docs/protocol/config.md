# PD75M config protocol: lighting, keys, macros, settings

Static analysis of `DeviceDriver.exe` 1.0.0.9 (sha256 375e720f...) and `mui.dll`. Written from static analysis, before any hardware test. The project README lists what has been confirmed since.
Tags: [P] proven from vendor code, [I] inferred.

## Transport
Connection type is `this+0x788`: 0 = USB cable, 2 = 2.4G. [P]

**Wired** (0x44e840, 0x44ea30): HID *feature* reports, 65 bytes = report id 0 + 64 data bytes. All wired offsets below index the 64 data bytes.
- Short command: SetFeature, sleep `cmd_delaytime` (35 ms in config), GetFeature. ACK is `data[3] == 1` (0x44e934).
- Bulk: consecutive 64-byte SetFeature chunks, 35 ms apart, no GetFeature.
- SetFeature is at 0x450dc0, GetFeature is IOCTL 0xB0192 at 0x450e60.

**Wireless** (0x44ef60): WriteFile of 33 bytes = report id 0 + 32 bytes. Wireless offsets below include the report id, so [0]=0 and [1]=opcode.
- `[0x20]` = 8-bit sum of all other bytes (0x44efdb).
- ACK: input report whose first 3 bytes equal sent `[1..3]`; polled up to 20 times, about 10 ms apart. Write retried once.
- Table packets: `[1]`=opcode, `[2]`=payload length, `[3]`=packet index, `[4..31]`=28 payload bytes, 2 ms gap.
- Commands with fixed params mostly set `[0x12..0x13]` = AA 55.

Colours are R,G,B in packets. The DB stores COLORREF (0x00BBGGRR). [P]

## 1. Built-in lighting modes [P]
Struct from t_light_data. Mode 4 = "524 Glittering" (Starlight); 0 = off (parameters left zero).

Wired, 0x42ab60, in order:
1. `04 18`, read ACK
2. `04 13`, `[8]=01`, read ACK
3. data: `[0]`=mode `[1..3]`=R,G,B `[8]`=colorful `[9]`=brightness `[10]`=speed `[11]`=direction `[14..15]`=AA 55, no ACK read
4. `04 02`, read ACK
5. `04 F0`, no ACK read

Wireless, 0x42ad00, one packet: `[1]=05 [2]=10 [3]=00 [4]=mode [5..7]=RGB [0xC]=colorful [0xD]=brightness [0xE]=speed [0xF]=direction [0x12..13]=AA 55 [0x20]=sum`.

Brightness and speed max 5 (layout XML). For one fixed color, colorful must be 0.

Side-light style selector (0x434410 / 0x433af0, value `this+0x80c`): wired same sequence with only `[0]` set; wireless `05 01 00 mode`. Tab is disabled for this model (`sidelight="0"`). Do not implement.

## 2. Real-time Lighting (customlight): STREAMED FROM THE PC [P]
Worker 0x433d50 calls 0x427a50 only while the open page id (`this+0x7f0`) is 6, the Real-time Lighting tab (page ids at 0x431340). Leave the tab or close the app and streaming stops. That is why the setting "does not save".

One frame, wired feature reports (0x427a50, sender 0x44ea30):
1. `04 20`, `[8]=08`, wait 5 ms, read ACK (`data[3]==1`; if 0xFF, resend once)
2. 8 chunks x 64 bytes = 512 bytes = 128 records `{light_index, R, G, B}`, 2 ms apart. Records are PACKED in key-list order, not placed at index*4; unused records are zero. Vendor aborts if the bulk takes over 100 ms.
3. `04 02`, wait 5 ms, read ACK

Sleeps alone total about 36 ms, so at most ~27 fps [I].
Each channel = colour * level >> 8.

There is no wireless version: 0x44ea30 is feature-report only and `menu_wireless` in the layout XML has no `custom_light`. [P]

DB fields (t_customrgb_data; pushed at 0x4279c2 to SetKeyInfo):
- light_mode: per-key effect. 1 static, 4 starlight.
- colortype: 1 = random palette colours, 0 = use rgbvalue. (`+0x4c` tested at mui 0x10024062)
- light_type: stored at `+0x44`; no effect on static or starlight found.

One fixed colour needs colortype 0 and that colour in rgbvalue.

Starlight algorithm (mui UpdateStarEffect 0x10023fc0): each key has a level 0..255 with a fixed start value from a table (mui 0x100b0849, every second byte, 140 entries). Each update lowers it by 1; at 0 it jumps to 255 and, if colortype=1, takes a new palette colour. An update happens every `speed divisor` timer ticks; speed 15 gives 0 (every tick), speed 9 gives 6, speed 1 gives 14 (SetSpeed 0x10020ff0). The base timer interval was not identified, so exact vendor timing is unknown.

## 2b. User lighting: per-key STATIC, stored on the keyboard
576-byte table: record at `light_index*4` = `{light_index, R, G, B}`, last two bytes AA 55. [P]
- Wired 0x44b390: `04 18` ack; `04 23 [8]=09` ack; 9 chunks; `04 02` ack; `04 F0` ack.
- Wireless 0x44b800: first `05 10 00 80`, `[0xD]`=brightness, `[0x12..13]`=AA 55 (mode 0x80 = user light); then 21 packets opcode 0x14 (28 bytes each, last 16).
- On cable the mode-0x80 command comes first as well; see section 5 of [features.md](features.md).
- Presumably flash. Never stream animation through this path. [I]

## 3. Key remap
576-byte table per layer: 4-byte record at `key_index*4`, bytes 574..575 = AA 55. Unmodified keys are sent as `00 00 00 00`. [P] (zero means default [I])
The WHOLE layer is replaced each time, so always include every remap.

- Wired 0x418040: `04 18` ack; `04 11` (base) or `04 27` (Fn) with `[8]=09`, ack; 9 chunks; `04 02` ack; `04 F0` ack.
- Wireless 0x4188e0: 21 packets, opcode 0x10 (base) or 0x12 (Fn), 28 bytes each, last 16. No begin or commit packet.
- Wireless single key 0x418c20: `[1]`=03 (base) / 0D (Fn), `[2]=04`, `[3]=key_index`, `[4..7]`=record. Reset one key = `02 00 <own HID code> 00`. No AA 55.

Records (0x417c90, 0x418040):
| type | record |
|---|---|
| disable | `05 03 00 00` |
| key | `02 <modifier mask> <HID code> 00`; a lone modifier is `02 <mask> 00 00` |
| macro | `06 <macro no.> <value2> <value3>` |
| mouse | `01 01 01` left, `01 01 04` middle, `01 01 02` right, `01 01 03` double click (from UI string order [I]), `01 01 08` and `01 01 10` extra buttons, wheel `01 03 01` up / `01 03 FF` down |
| Windows shortcut | `02 <modifier mask> <HID code> 00`, e.g. Win+D = `02 08 07 00` |
| media | `03 <usage lo> <usage hi>`: CD play, B7 stop, B6 prev, B5 next, E9 vol+, EA vol-, E2 mute |
| multi-key | `07 a b c` |
| open file/site/text | `05 02 id`, handled by the PC app |

Modifier mask is the standard HID bit order (0x451500). Other codes pass through unchanged.

Insert (0x49): key_index 116, table offset 464. Delete (0x4C): key_index 119, offset 476.
- Insert key sends Delete: `02 00 4C 00`
- Delete key sends Insert: `02 00 49 00`

`tests/vector_reference.py` rebuilds the full packets.

## 4. Macros, settings, music, reads
**Macros** [P]: buffer of up to 100 four-byte directory slots (u16 offset; see [features.md](features.md) for unused slots), macro bodies from offset 0x190: u16 count, padding to 8 bytes, then 4-byte events. Event byte 3: B0 key down, 30 key up, 90 mouse down, 10 mouse up, 50 delay (u16 ms in bytes 0-1, minimum 10). Byte 2 = key or button. Max buffer 0xE00; AA 55 at the end.
Wired 0x42d150: `04 19` ack; `04 15 [8]=chunk count` ack; 30 ms; chunks; 30 ms; `04 02` ack. Wireless 0x42d6d0: opcode 0x09, `[2]`=length, `[3]`=index.
Padding is described in [features.md](features.md). Treat macro writing as unverified.

**Settings** [P]: Win lock, Alt+Tab lock and Alt+F4 lock are three flags read from UI checkboxes `+0x67c/+0x680/+0x684`; see [features.md](features.md) for which is which.
- Wired 0x413ca0: `04 18` ack; `04 17 [2]=01 [8]=01` ack; data `[0]=00 [1]=01 [2..4]`=flags `[5]`=fn_switch `[6]`=sleep_time `[8]`=response time `[62..63]`=AA 55; `04 02` ack.
- Wireless 0x413f10: `07 10 00 00 01`, then flags `[6..8]`, fn_switch `[9]`, sleep `[0xA]`, response `[0xC]`, AA 55 at `[0x12]`.
- Every field is written together; there is no read-back, so the app must remember what it last sent.

**Music**: wired 0x432440 uses the same `04 20` stream. Wireless 0x432680: opcode 0x0B, length 0x1C, `[4]`,`[5]` = effect selectors, `[6]`=amplitude/brightness, then 21 band levels; keyboard draws the effect, so it cannot carry per-key colours.

**Reads**
- No command that reads back keys, macros, settings or stored lighting was found. The app only trusts its DB.
- Wired `04 F5 [8]=09` (0x42a940) then 9 GetFeature: live LED colours at `light_index*4+1..3`, followed by `04 02`.
- Wireless `20 01` (0x4352c0): reply `[0]=0x20`, `[3]`=battery %. Every 15 s. Harmless status query.
- Wireless unsolicited input: `05 A6 FF 01` keyboard awake, `05 A6 FE 02` asleep/disconnected (0x434c50).

## Never send
- Wireless `0F`: factory reset (0x4349e0, queue command 14, behind the Factory Reset prompt). [P]
- Wireless `1F`: sent by queue command 13; I found nothing that queues it and its purpose is unknown.
- Any `04 xx` not listed above.
