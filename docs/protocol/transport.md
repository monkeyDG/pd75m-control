# Transport, detection and dangerous paths

Source: static analysis of `DeviceDriver.exe` 1.0.0.9 (sha256 `375e720f...`), image base 0x400000.
Written from static analysis, before any hardware test. The project README lists what has been confirmed since.
"Proven" = read directly from the code. "Inferred" = needs checking.

Offsets: `buf[n]` includes the report ID at `buf[0]` (always 0). `p[n]` is payload only, so `p[n] = buf[n+1]`.

## 1. Device detection

### Proven
- `0x450470` loads hid.dll functions. `0x450580` enumerates all HID interfaces and records path, VID, PID, version, product string, usage page/usage.
- `0x44f3d0` skips any interface unless `0x44f9b0` matches VID **and** PID **and** product string.
- It then classifies each opened handle by report length, never by interface number:

| Test, in order | Stored at | Used for |
|---|---|---|
| Feature report length == 0x41 (`0x44f4ca`) | device list | wired commands |
| Output == 0x21 and Input == 0x21 (`0x44f601`) | device list | wireless commands, then online query `0x44f100` |
| usage page 0xFFFF, usage 1 (`0x44f74d`) | manager+0x28 | read-only notifications |
| Output == 0x1001 (`0x44f767`) | manager+0x2c | wired screen data |
| anything else | closed | |

- `hid_interface` is parsed from config.xml (`0x41c25f`, stored at ebp-0x90), but is not one of the values passed to the match table (`0x44e2b0`: vid, pid, product_name, device type, mode).
- Mode value (0 = USB, 2 = 2.4G) is looked up from the matching config row by `0x44fb10`. Handle lookup `0x44f8b0` prefers mode 0, then 1, then 2.

### Inferred (confirm with HidP_GetCaps, which sends no reports)
| Link | Role | Likely collection |
|---|---|---|
| Cable | commands | MI_03, FF13:0001 |
| Cable | screen data | MI_02, FF68:0061 |
| Dongle | commands | MI_03, FF60:0061 (config.xml also names MI_03) |
| Either | notifications | FFFF:0001 |
| Dongle | **unknown** | MI_04, FF59:0061. Do not write to it. |

## 2. Why wireless is not detected: PROVEN

`0x44f9b0` does a whole-string, case-sensitive UTF-16 compare of the config product_name with the USB product string. VID and PID must also be equal. The strings match only when both end at the same position.
`0x44f42e` then skips the interface before it is opened.
Config has `Armoury PD75M` for the 2.4G row; the dongle reports `Armoury PD75M 2.4G`. Not equal, so every dongle interface is dropped.
An empty product_name matches any name (`0x44fa31`). The comparison is the cause of the drop; whether fixing the name alone makes the vendor app fully work wirelessly is untested. There is also a second problem: if both rows used one name, `0x44fb10` returns the first row's mode (USB), so names must differ.

## 3. Wire formats

### Wired: feature reports, 65 bytes (ID 0 + 64)
- Set: `HidD_SetFeature`, length fixed at 0x41 (`0x450dc0`). Get: IOCTL_HID_GET_FEATURE 0xB0192 (`0x450e60`).
- **No checksum.**
- `0x44e840(data,len,wantAck)`: Sleep(cmd_delay), set, and if wantAck: Sleep(cmd_delay), get; success = `p[3] == 1`. cmd_delay is 35 ms from the layout XML (`0x41d590`), 10 ms before that is loaded.
- len > 0x41: splits into len/64 reports, Sleep(cmd_delay) after each, up to 10 retries on a failed set. **wantAck is ignored** for these.
- `0x44ea30`: streaming variant with 5 ms sleeps; `p[3]==0xFF` triggers one retry, `p[3]==1` is success. Bulk: 2 ms per report, aborts once 100 ms have passed.
- `0x44ed10`: read variant. Set, get ack, then up to 9 GET_FEATURE blocks, 3 ms apart, stopping if one takes over 360 ms or is not 64 bytes.

### Wireless: output/input reports, 33 bytes (ID 0 + 32)
- `0x44ef60`: `buf[0x20] = sum(buf[0..len-1]) & 0xFF`. Callers zero the buffer first, so this equals the 8-bit sum of `buf[1..0x1F]`.
- WriteFile 0x21 bytes; on failure Sleep(10) and one retry. Then Sleep(5) and up to 20 reads (5 ms timeout each, Sleep(10) between).
- Reply matches when its first three payload bytes equal `buf[1..3]`. The reply overwrites the caller's buffer, ID stripped.
- Writes shorter than the output report are zero padded (`0x450ba0`).

### Wired screen data
- `0x44ec40`: output report 0x1001 bytes (ID 0 + 4096). Then one read with 300 ms timeout. **The read result is ignored** and the function returns success even if the write failed. Do not copy this.

### Handshake and polling
- Online query `0x44f100`: `buf[1]=0x02`, rest 0, checksum 0x02. Online if the reply begins `02 00 00`. Sent once per open, only to the 33-byte device. Cable is always treated as online (`0x44f5c5`).
- Battery `0x4352c0`: `20 01`, every 15 s in wireless mode, plus once on connect. Reply `p[0]=0x20`, `p[3]` = percent (clamped to 100).
- Notifications `0x434c50`: polled every 200 ms from FFFF:0001. `05 A6 FF 01` = keyboard online, `05 A6 FE 02` = offline; other `05` reports go to `0x418d50` (launch program, open site, send text, switch profile).

## 4. Every caller, with opcodes

### Wired (`04 xx`, then raw data reports)
| Function | Sequence (payload bytes) | Meaning |
|---|---|---|
| 413ca0 | `04 18`; `04 17 01`, p[8]=1; data; `04 02` | settings |
| 418040 | `04 18`; `04 11` (top) or `04 27` (Fn), p[8]=9; 576 bytes ending AA 55; `04 02`; `04 F0` | full key map, 4 bytes per light_index |
| 42ab60 | `04 18`; `04 13`, p[8]=1; data; `04 02`; `04 F0` | lighting effect |
| 433af0 | as above, data p[0]=mode | side light (this model has none) |
| 44b280 | as above, data p[0]=0x80, p[9]=brightness | select per-key user light |
| 44b390 | 44b280, then `04 18`; `04 23`, p[8]=3 or 9; 192 or 576 bytes; `04 02`; `04 F0` | per-key user light colours |
| 42d150 | `04 19`; `04 15`, p[8]=block count; data; `04 02` | macros |
| 422930 | `04 18`; `04 72`, p[2]=slot, p[8..9]=chunk count LE; N x 4096 on the data interface; `04 02` | screen image |
| 4235a0 | `04 18`; `04 28`, p[8]=1; data; `04 02` | clock sync |
| 42a940 (0x44ed10) | `04 F5`, p[8]=3 or 9; read; `04 02` | read current LED state |
| 427a50 (0x44ea30) | `04 20`, p[8]=3 or 8; 192 or 512 bytes; `04 02` | "Real-time Lighting" frame, streamed by the PC |
| 432440 (0x44ea30) | same as 427a50 | music effect frame |

Data payloads:
- settings: p[0]=0, p[1]=1, p[2..4]=game-lock flags, p[5]=fn_switch, p[6]=sleep_time, p[8]=key_respondtime, p[62..63]=AA 55
- lighting: p[0]=mode, p[1..3]=R G B, p[8..11]=four option bytes, p[14..15]=AA 55
- clock: p[1]=slot, p[2]=5A, p[3]=year%2000, p[4]=month, p[5]=day, p[6]=hour, p[7]=min, p[8]=sec, p[10]=weekday, p[62..63]=AA 55

### Wireless (`buf[1..]`, checksum at buf[0x20])
| Function | Bytes from buf[1] | Meaning |
|---|---|---|
| 44f100 | `02` | online query |
| 4352c0 | `20 01` | battery |
| 413f10 | `07 10 00 00 01`, buf[6..8] flags, buf[9]=fn_switch, buf[0xA]=sleep, buf[0xC]=response, buf[0x12..13]=AA 55 | settings |
| 42ad00 | `05 10 00 mode R G B`, buf[0xC..0xF] options, buf[0x12..13]=AA 55 | lighting effect |
| 434410 | `05 01 00 mode`, buf[0x12..13]=AA 55 | side light |
| 44b800 | `05 10 00 80`, buf[0xD]=brightness, AA 55; then `14 len idx` + 28 bytes, 7 or 21 packets | per-key user light |
| 4188e0 | `10` (top) or `12` (Fn), len, idx + 28 bytes; 21 packets, last len 0x10 | full key map |
| 418c20 | `03` (top) or `0D` (Fn), `04`, light_index, 4-byte binding | one key |
| 42d6d0 | `09 1C idx` + 28 bytes; last packet len = remainder | macros |
| 4236d0 | `0C 10 00 00 slot 5A yy mm dd hh mi ss`, buf[0xE]=weekday, buf[0x12..13]=AA 55 | clock |
| 422e90 | `7F 03 00 slot`, buf[5..7]=packet count LE24; then `80\|idx>>16, idx, idx>>8` + 28 bytes | screen image |
| 432680 | `0B 1C 00` + 3 bytes + 21 bytes of levels | music effect |
| 433d50 task 0x0D | `1F` | **reset keyboard** |
| 4349e0 | `0F` | **factory reset** |

Consequences:
- Real-time Lighting has no wireless sender, and layout XML hides it wirelessly. It is host-streamed, only while that page is selected (worker `0x434183`, page value 6). That is consistent with it not being saved.
- Per-key user light does have both a wired and a wireless command.
- The layout XML disables the screen page wirelessly (`menu_wireless screen="0"`), although a sender exists. Send images by cable only.

## 5. Dangerous paths

### Proven
- All HID writes in the exe go through `0x450ba0` (WriteFile) and `0x450dc0` (SetFeature), reached only from the functions above. Other WriteFile calls belong to the downloader and unzipper. mui.dll does not reference hid.dll.
- **No bootloader, IAP or flash-erase opcode was found in this exe.** It hands firmware updates to separate programs:
  - `0x435030` (task 0x15): downloads `FirmwareUpdateTool.zip` to the app's `temp` folder, unzips, ShellExecutes `FirmwareUpdateTool.exe`, exits. No enqueuer was found by scanning for the literal task ID.
  - `0x414c70` ("Firmware Update" button): compares the XML version with the USB bcdDevice version, closes all handles, runs `firmware\<file>` with CreateProcess.
  - `0x434da0` (task 0x14, "Driver Update"): the same pattern with `Keyboard-Software-Setup.exe`.
  - In the version examined the upgrade URL and firmware file name are empty and no firmware image is included.
- "Reset Keyboard" (`0x414100`): confirms, deletes key bindings from the DB, then wired = resend default key map, wireless = `1F`.
- "Factory Reset" (`0x414370` -> `0x4349e0`): confirms, resets DB tables, deletes `led\` images, then wired = rewrites defaults using the ordinary commands, wireless = `0F`.
- `0x434c50` is only the notification reader, and `0x434410` is the side light. Neither is dangerous.

### Not known
What the firmware does with opcodes this app never sends. The updater must use some entry command, and it is not in this exe, so an unknown opcode has to be treated as potentially a bootloader entry.

### Suggested rules for the new app
1. Allowlist only opcodes in section 4. Never probe or scan opcodes.
2. Block wireless `0F` and `1F`.
3. Open only collections matched on VID, PID, product string, usage page and exact report lengths. Never write to FF59.
4. Require the ack on every wired command and stop on the first failure. Check the write result of each screen chunk.
5. Bound slot, chunk count, frame count and buffer length before sending the start command.
6. Never implement firmware update.

## 6. Undetermined
- `04 F0`: sent after `04 02` by key map, lighting and user light, but not by settings, macros, clock or screen. Possibly "apply"; unproven.
- `04 18` vs `04 19`: both open a sequence (`19` only for macros). Exact meaning inferred.
- `04 02`: ends every sequence. Whether it commits to flash is inferred.
- Order of the four lighting option bytes: not resolved here (see the lighting notes).
- Dongle collection FF59:0061.
