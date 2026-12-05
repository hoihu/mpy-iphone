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
