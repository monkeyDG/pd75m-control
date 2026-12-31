# Screen (LCD) upload: static analysis notes

Source: the vendor's `DeviceDriver.exe` 1.0.0.9 (base 0x400000) and `mui.dll` (base 0x10000000).
Written from static analysis, before any hardware test. The project README lists what has been confirmed since.
Offline encoder: `tests/lcd_reference.py`.
Byte offsets below are payload offsets, after the leading report ID byte `00`.

## Proven from the code

### Dispatch
- Worker event 0x10 (0x434050) checks mode at obj+0x788: 0 = USB -> 0x4225f0, 2 = 2.4G -> 0x422e90.
- Upload button is command 0x16b (0x4310ab) -> 0x426cd0. It only checks led_id > 0 and frame count > 0.
  Over 255 frames it warns, then uploads the first 255.

### Image (same for both paths)
total = 256 + frames * 128 * 128 * 2. Buffer pre-filled with FF (0x4226bc).

| Offset | Meaning | Evidence |
|---|---|---|
| 0 | frame count, one byte | 0x4228f0 |
| 1..n | delay of frame i, `max(1, ms / 2)`, one byte | 0x42292a |
| n+1..255 | FF | fill |
| 256.. | frames, 32768 bytes each | 0x4228b9, 0x4229aa |

- Delay dialog clamps to 30..500 ms (0x425234..0x425288). Above 511 ms the byte would silently wrap.
- 255 frames uses every header byte (1 + 255 = 256). More would overwrite pixel data.
- Pixels (mui 0x1003bd60): RGB565 little-endian, `(R&F8)<<8 | (G&FC)<<3 | B>>3`, low byte first.
  Rows top to bottom (negative biHeight, 0x1003cf4a), left to right, no rotation, black background,
  aspect-fit and centred if larger than the screen (0x1003cfb0).

### Wired sequence (0x4225f0)
1. Feature `04 18`
2. Feature `04 72 SLOT 00 00 00 00 00 LO HI`; LO/HI (bytes 8, 9) = number of 4096-byte blocks (0x422b99..0x422bbd)
3. Each block: 4097-byte output report, `00` + 4096 data bytes. No index, no checksum. Last block padded with FF.
4. Feature `04 02`

- Feature send, 0x44e840: Sleep(cmd_delaytime = 35 ms), HidD_SetFeature 65 bytes, Sleep(35), get-feature
  (IOCTL 0xb0192). Success = reply payload byte 3 == 1 (0x44e934). No retry.
- Block send, 0x44ec40: WriteFile, then a read that waits up to 300 ms. The reply content is never examined
  and the function always returns 1.
- Feature handle: collection with feature length 0x41 (0x44f4ca). Data handle: output length 0x1001 (0x44f767).

### Wireless sequence (0x422e90)
33-byte output reports, `00` + 32 bytes; byte 31 = low 8 bits of the sum of bytes 0..30 (0x44efc9..0x44efdb).
1. `7F 03 00 SLOT N0 N1 N2`, N = number of 28-byte packets, 24-bit little-endian
2. Each packet: `80|(i>>16)  i&FF  (i>>8)&FF  <28 data bytes>  SUM`
3. No finish packet.

- 0x44ef60: one write retry after 10 ms, then up to 20 polls for a reply whose bytes 0..2 echo the request.

### Failure and cancel
- The upload ignores every return value in both paths. If a block fails it carries on, reaches 100% and
  (wired) still sends `04 02`. A refused `04 72` does not stop the data phase either.
- No abort or rollback command is sent anywhere in either upload function, and neither loop checks a cancel flag.

### Time sync
- Wired 0x4235a0, four features: `04 18`; `04 28 00 00 00 00 00 00 01`;
  `00 SLOT 5A YY MM DD hh mm ss 00 DOW`, zeros, `AA 55` at 62..63; `04 02`. YY = year % 2000, DOW 0 = Sunday.
- Wireless 0x4236d0, one packet: `0C 10 00 00 SLOT 5A YY MM DD hh mm ss 00 DOW 00 00 00 AA 55`, sum in byte 31.
- Runs on connect if the time sync flag (obj+0x527c0) is set (0x43430e).

## Bounds
- There is no flash address in any packet. The two fields that steer the write are SLOT and the block count.
- SLOT = list position + 1 (0x422636). The vendor app has no upper limit on it. `gif_count` (1) is only the
  number of built-in GIFs: it creates them (0x4207d0) and locks editing of them (0x435450). It is not a slot limit.
- Largest image the vendor can send: 255 frames = 8,356,096 bytes = 2041 blocks. No other size check exists.

## Inferred, not proven
- `04 18` = begin, `04 02` = end/commit; 2 ms delay unit is what the firmware uses.
- What the firmware does with SLOT, with a slot it does not have, or with an interrupted upload is unknown.
- Data handle is the `ff68:0061` interface; feature handle is probably `ff13:0001`. Confirm by report lengths.
- 2.4G upload was hidden (`menu_wireless screen="0"`), code still present. Reason not stated anywhere.

## Example: 172 frames of 100 ms
5,636,352 bytes, 1377 wired blocks (last one 256 bytes + 3840 of FF). Within the 255-frame limit.
Header `AC`, then 172 x `32`, then FF.
Wireless would take 201,299 packets at no less than 7 ms each: at least 23 minutes.

## Rules for the new app
1. Wired only. Frames 1..255, delay 30..500 ms, exact size, block count <= 2041.
2. SLOT restricted to a fixed allow-list, never derived from a list position.
3. Require the byte 3 == 1 reply to `04 18` and `04 72` before sending any data. Stop on any short write.
