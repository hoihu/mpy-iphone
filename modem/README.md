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

Working end-to-end on this iPhone 6:

- **Sahara identity & TSS signing**: `sahara_info.py` reads the modem's serial
  (0x0637e31c), HW ID (0x007F50E1), and OEM key hash. `tools/modem/bbticket.py`
  requests a ticket from Apple's TSS with `BbSNUM` as big-endian bytes
  (`0637e31c`), `BbGoldCertId=3840149528`, and **`BbFDRSecurityKeyHash` kept
  present even when empty** (required so Apple emits ASN.1 tag 345, which
  `sbl1`/`restoresbl1` validate).
- **Two-stage SFP provisioning & normal boot**:
  - Normal `sbl1.mbn` (`0xA501FBD0`) checks SFP item #3 (stored magic in
    baseband EEPROM) before sending Sahara HELLO; if it does not match the
    firmware version, it halts silently.
  - `restoresbl1.mbn` (`0xA511FBD0`) skips that check, requests a fresh nonce
    via `0xA2`, accepts the live TSS ticket via `0xA3`, writes the ticket's
    SHA-1 to SFP item #0 and `0xA501FBD0` to SFP item #3, sends `0xA5`, and
    expects a 12-byte `0xA6` ack with nonzero status (`struct.pack("<III", 0xA6, 12, 1)`).
  - Once SFP is updated, normal `sbl1.mbn` boots directly using the saved
    `bbticket.der`, loads `tz.mbn`, `rpm.mbn`, `efs1`/`PROV`/`CAL` (this phone's
    own, or empty 40-byte MBN headers, see below), `bbcfg.mbn`, `acdb.mbn`, `mba.mbn`,
    `qdsp6sw.mbn` (46 MB), `dsp3.mbn`, and `apps.mbn`, and returns
    `DONE_RESP complete`.
  - From then on the modem takes only that ticket: with an older one normal
    `sbl1` goes silent after `0xA3`. `modem-up` then asks Apple for a new one,
    which needs Wi-Fi, and keeps it in `/data/secrets/bbticket.der`.
- **AMSS / QMI online**: after `reset_det` drops to 0 and EHCI2 re-enumerates
  with the `hsic_ready`/`host_ready` handshake, `05c6:9011` appears with
  `/dev/cdc-wdm0` and `wwan0`. QMI services available: `WDS`, `DMS`
  (revision `13.00.00`), `NAS`, `QOS`, `WMS`, `PDS` (`0x06`), `VOICE`, `UIM`,
  `PBM`, `TS`, `TMD`, `PDC`.
- **GPS via QMI PDS (`0x06`)**: Mav10 exposes QMI `PDS` (not `LOC`).
  `gpsd.py` enables NMEA reporting (`0x0001`), GPS service (`0x0021`), and auto
  tracking (`0x0031`), streaming live NMEA (`$GPGGA`, `$GPGSV`/`$GLGSV`,
  `$GPRMC`, `$GPVTG`, `$GPGSA`) into `/run/gps.json` for the MicroPython app.

## Calibration and IMEI (2026-12-25)

With empty `efs1`/`PROV`/`CAL` images the modem boots and does GPS, but it is
uncalibrated and has no IMEI. It needs three files made for this one phone,
which no IPSW contains:

| File in `/data/secrets/modem` | Sahara image | Where iOS 12 keeps it |
|---|---|---|
| `efs1.bin` | 16 | volume `Baseband Data`, `/bbfs/efs1.bin` |
| `bbcl.mbn` | `0x43414C00` (`CAL`) | volume `System`, `/System/Library/Caches/com.apple.factorydata/bbcl-*` |
| `bbpv.mbn` | `0x50524F56` (`PROV`) | same directory, `bbpv-*` |

`tools/modem/wrap-unit.py` makes them from iOS's files. `modem-up` uses all
three or none. Back them up, and never commit them.

Read over QMI BSP (service `0xE2`), without and with the files:

| | Without | With |
|---|---|---|
| RF calibration (`0xE009`, `0xE018`, TLV 1) | 0, 0 | 1, 1 |
| IMEI (DMS `0x0025`) | none | this phone's |
| Activation state (`0xB003`, TLV 3; 0 is activated) | `0x01020002` | `0x01020001` |

`modem-up` leaves the radio in low power (DMS operating mode 1).

## Mobile data (2026-12-25, not tested on a network)

    micropython /usr/share/mpy-modem/cellular.py status
    micropython /usr/share/mpy-modem/cellular.py up APN [--user=U --password=P] [--roaming]
    micropython /usr/share/mpy-modem/cellular.py down

`status` changes nothing. `up` turns the radio on, registers, starts an IPv4
data call and adds a default route that Wi-Fi's wins over. It refuses without
the calibration files, without a ready SIM (it never enters a PIN) and when
roaming, and turns the radio off again if any step fails. Nothing starts it by
itself, and a sleep ends the call, as the modem is off meanwhile. The switch
in the shade is for the radio alone; a data call needs `up`.

Packets go through `rmnet0` on top of `wwan0`: QMAP frames, with Apple's
16-byte trailer on each uplink packet. The driver is `kernel/patches/0014`,
the message sequence is Yojx21's for the iPhone SE (`cellular-mav10`).

The status shade shows the same state: while it is open, `/run/cell.on` exists
and `gpsd.py`, the one reader of `/dev/cdc-wdm0`, asks the modem every 5 s
(`cell.py`) and writes `/run/cell.json`. That never turns the radio on; the
switch on the card does: it makes `/run/cell.radio`, and `gpsd.py` sets the
modem online or back to low power (ending a data call). It needs the
calibration files, but no SIM. If the modem refuses, the switch goes back and
the card says why. After a sleep the radio comes back as the switch is; after
a start of the phone it is off. Turning it on is only tested against a made-up
modem. The
signal, band and cell id are parsed as libqmi documents them, and not yet
seen from this modem.

Tested here without a SIM: both modules load, QMI, GPS and a power cycle of the
modem still work, packets leave `wwan0` with the trailer (`cellular.py link`
makes only the network devices), and `up` refuses with the radio still off.

Not tested: registering, a data call, SMS. Apple's activation state is not 0,
which on the SE kept SMS from working; whether it matters for data here is open.

Tools: `sahara.py` (MicroPython Sahara host with Apple's messages, 64 KB
streaming, `--tss=template`), `tss.py` (live TSS ticket on the phone),
`personalize.py` (stitch the blob into sbl1/restoresbl1), `qmi.py` (QMI client),
`gpsd.py` (QMI PDS GPS daemon).
