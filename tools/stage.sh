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
if [ -f "$repo/secrets/wpa_supplicant.conf" ]; then
    install -m 600 "$repo/secrets/wpa_supplicant.conf" "$root/etc/wpa_supplicant.conf"
else
    rm -f "$root/etc/wpa_supplicant.conf"
fi
