# Modem (Qualcomm MDM9625M "Mav10", GPS)

The iPhone 6 has no separate GPS chip: GNSS runs in the cellular modem, which
sits on HSIC (USB) behind EHCI2. After power-on it waits in Qualcomm's Sahara
download mode (05c6:9008, /dev/ttyUSB0); the host streams the firmware from the
iOS restore image plus Apple's per-device `bbticket.der`, then it comes back as
05c6:9011 with QMI on /dev/cdc-wdm0 (GPS: the QMI LOC service).

From tcballard/omarchy-a (branch `n61-all-prs`, 2026-12-02), unchanged:
`n61-sahara.c` (Sahara loader with Apple's ticket commands), `n61-qmi-probe.c`
(QMI DMS/NAS probe), `n61-baseband-boot` (power, Sahara, re-enumeration).

Ours: `sahara_info.py` reads the modem's serial number and hardware IDs in
Sahara command mode, needed to ask Apple for a ticket.

## Bring-up status (2026-12-06)

What works, on this phone:

- Sahara command mode reads the modem's identity: serial 0x0637e31c
  (BbSNUM), HW ID 0x007F50E1, OEM key hash e4e40818… (`sahara_info.py`).
- Apple's TSS signs for it: `tools/modem/bbticket.py` with BbSNUM as
  **big-endian** bytes (`0637e31c`) and BbGoldCertId **3840149528**
  (3554301762, the iPhone 5s value, gets STATUS=94). The response carries the
  ticket and `SBL1-Blob`/`RestoreSBL1-Blob`; the blob's root certificate
  hashes to the modem's OEM key hash.
- Apple's sbl1/restoresbl1 end in a 6476-byte placeholder ("personalization
  starts here"); `personalize.py` overwrites it with the blob. The ticket's
  tag 248 is the SHA-256 of exactly this personalized sbl1.mbn.
- The personalized **restoresbl1** (big-endian SNUM) starts and speaks
  Apple's protocol on the same connection: HELLO (mode 0x100), 0xA0 (we answer
  0xA1 0), 0xA2 with 64 bytes: max ticket size (1528), a fresh random 20-byte
  **BbNonce**, the serial (LE), chip ID (LE), OEM key hash. `tss.py` gets a
  ticket for that nonce from Apple on the phone, over Wi-Fi (~1 s), and
  `sahara.py --tss=` sends it as 0xA3.

Where it stops:

- After the 0xA3 ticket restoresbl1 halts: no answer, gone from USB even after
  a rebind (framing variants padded / length-prefixed / split made no
  difference). Expected: the ticket binds the *normal* sbl1's hash (tag 248),
  not restoresbl1's.
- The personalized **normal sbl1** is accepted by the boot ROM and started
  (device_ready blips 0→1 at the hand-over, as with restoresbl1) but never
  says HELLO, not in 3 minutes, not after a port reset or an EHCI rebind with
  the hsic/host_ready handshake.
- The little-endian SNUM variants never start (sbl1 or restoresbl1).

Next ideas: disassemble sbl1 vs restoresbl1 (Thumb-2, load address
0xf8004000; variant strings AAAHANAZA/AAAHANBZA, image magic 0xA501FBD0 vs
0xA511FBD0) to find what the normal sbl1 checks before its HELLO; look at the
power-on GPIO sequence for a normal-vs-restore boot strap.

Tools: `sahara.py` (MicroPython Sahara host with Apple's messages,
`--tss=template`, `--stop-at-ticket`, `--poke`), `tss.py` (ticket for a nonce,
on the phone), `personalize.py` (stitch the blob into sbl1).
