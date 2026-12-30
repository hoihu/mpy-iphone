#!/bin/sh
# Put the built MicroPython, the app and (if present) the Wi-Fi config into
# payload/rootfs, ready for `orchard build` or a live sync.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
root=$repo/payload/rootfs
[ -x "$repo/build/micropython" ] || "$repo/micropython/build.sh"
mkdir -p "$root/usr/bin" "$root/usr/libexec"
install -m 755 "$repo/build/micropython" "$root/usr/bin/micropython"
rm -rf "$root/usr/share/mpy-app"
"$repo/tools/system.sh" "$root/usr/share/mpy-app"      # apps and games are packages: tools/app.sh
# Modem: tcballard's Sahara loader and QMI probe (static builds), the boot
# script and our MicroPython tools. The firmware is NOT baked in: it would push
# the image past the size m1n1 takes in one upload (the proxy upload hangs on
# the A8); modem-up fetches it from Apple's CDN over Wi-Fi (modem/fetch_fw.py).
# The per-device ticket from Apple (tools/modem/bbticket.py) is small: baked in
# when we have it.
rm -rf "$root/lib/firmware/apple/mav10"
if [ -x "$repo/build/n61-sahara" ]; then
    install -m 755 "$repo/build/n61-sahara" "$repo/build/n61-qmi-probe" "$root/usr/libexec/"
    install -m 755 "$repo/modem/n61-baseband-boot" "$root/usr/libexec/"
    mkdir -p "$root/usr/share/mpy-modem"
    cp "$repo"/modem/*.py "$repo"/modem/*.json "$root/usr/share/mpy-modem/"
    # per-device files from Apple (tools/modem/bbticket.py), git-ignored. They
    # fit one phone only: UNIT_SECRETS= (empty) leaves them out of the image.
    unit_secrets=${UNIT_SECRETS-$repo/secrets}
    for f in bbticket.der sbl1.blob tss-request.plist; do
        if [ -n "$unit_secrets" ] && [ -f "$unit_secrets/$f" ]; then
            install -m 600 "$unit_secrets/$f" "$root/usr/share/mpy-modem/$f"
        else
            rm -f "$root/usr/share/mpy-modem/$f"
        fi
    done
fi
# SmartIO firmware (audio DMA). Orchard's RAM payload leaves it out; the flash
# install appends the whole cache (install-boot.sh). Without it no sound card
# comes up after tools/boot.sh.
sio="${ORCHARD_CACHE:-$HOME/Library/Caches/orchard}/firmware/n61/lib/firmware/apple/t7000-smartio.bin"
if [ -f "$sio" ]; then
    mkdir -p "$root/lib/firmware/apple"
    install -m 644 "$sio" "$root/lib/firmware/apple/t7000-smartio.bin"
fi
# The camera ISP's firmware (1.3 MB packed), fetched once from Apple's restore
# image. Without it the cameras do not start.
fw=$("$repo/tools/camera-fw.sh") || fw=
if [ -n "$fw" ]; then
    mkdir -p "$root/lib/firmware/apple"
    install -m 644 "$fw" "$root/lib/firmware/apple/isp-s5l8960x.bin"
else
    echo "stage: no camera firmware (tools/camera-fw.sh failed); the image goes without" >&2
    rm -f "$root/lib/firmware/apple/isp-s5l8960x.bin"
fi
# The cameras' tuning files (90 KB packed): without them pictures are worse.
rm -f "$root"/lib/firmware/apple/isp-s8000-set-*.bin
if set=$("$repo/tools/camera-tuning.sh"); then
    mkdir -p "$root/lib/firmware/apple"
    install -m 644 "$set"/isp-s8000-set-*.bin "$root/lib/firmware/apple/"
else
    echo "stage: no camera tuning (tools/camera-tuning.sh failed); the image goes without" >&2
fi
# The video encoder's firmware (H.264 for the Webcam app), likewise.
fw=$("$repo/tools/encoder-fw.sh") || fw=
if [ -n "$fw" ]; then
    mkdir -p "$root/lib/firmware/apple"
    install -m 644 "$fw" "$root/lib/firmware/apple/ave-t7001.bin"
else
    echo "stage: no encoder firmware (tools/encoder-fw.sh failed); the image goes without" >&2
    rm -f "$root/lib/firmware/apple/ave-t7001.bin"
fi
# The motion coprocessor's firmware, likewise. Without it there is no
# accelerometer, gyroscope or compass.
fw=$("$repo/tools/motion-fw.sh") || fw=
if [ -n "$fw" ]; then
    mkdir -p "$root/lib/firmware/apple"
    install -m 644 "$fw" "$root/lib/firmware/apple/n61-oscar.bin"
else
    echo "stage: no motion firmware (tools/motion-fw.sh failed); the image goes without" >&2
    rm -f "$root/lib/firmware/apple/n61-oscar.bin"
fi
if [ -f "$repo/secrets/wpa_supplicant.conf" ]; then
    install -m 600 "$repo/secrets/wpa_supplicant.conf" "$root/etc/wpa_supplicant.conf"
else
    rm -f "$root/etc/wpa_supplicant.conf"
fi
