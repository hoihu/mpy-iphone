#!/bin/sh
# Put the built MicroPython, the app and (if present) the Wi-Fi config into
# payload/rootfs, ready for `orchard build` or a live sync.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
root=$repo/payload/rootfs
[ -x "$repo/build/micropython" ] || "$repo/micropython/build.sh"
install -m 755 "$repo/build/micropython" "$root/usr/bin/micropython"
rm -rf "$root/usr/share/mpy-app"
mkdir -p "$root/usr/share/mpy-app"
cp "$repo"/app/*.py "$root/usr/share/mpy-app/"
# Modem: tcballard's Sahara loader and QMI probe (static builds), the boot
# script, our probes, and the Mav10 firmware from the iOS 12.5.8 restore image
# (tools/modem/fetch-firmware.sh). The per-device bbticket.der is not baked in.
if [ -x "$repo/build/n61-sahara" ]; then
    install -m 755 "$repo/build/n61-sahara" "$repo/build/n61-qmi-probe" "$root/usr/libexec/"
    install -m 755 "$repo/modem/n61-baseband-boot" "$root/usr/libexec/"
    mkdir -p "$root/usr/share/mpy-modem"
    cp "$repo"/modem/*.py "$root/usr/share/mpy-modem/"
fi
bbfw=$(ls "$repo"/build/ipsw-*/Mav10-*.bbfw 2>/dev/null | tail -1)
if [ -n "$bbfw" ]; then
    rm -rf "$root/lib/firmware/apple/mav10"
    mkdir -p "$root/lib/firmware/apple/mav10"
    unzip -q -o "$bbfw" '*.mbn' -d "$root/lib/firmware/apple/mav10"
    # the per-device ticket from Apple (tools/modem/bbticket.py), if we have one
    [ ! -f "$repo/secrets/bbticket.der" ] || install -m 600 "$repo/secrets/bbticket.der" "$root/lib/firmware/apple/mav10/"
fi
if [ -f "$repo/secrets/wpa_supplicant.conf" ]; then
    install -m 600 "$repo/secrets/wpa_supplicant.conf" "$root/etc/wpa_supplicant.conf"
else
    rm -f "$root/etc/wpa_supplicant.conf"
fi
