#!/bin/sh
# Get the camera ISP's firmware out of Apple's restore image for the iPhone 6
# (iOS 12.5.1, the one Orchard takes the other firmware from): the file
# H6ISPServices.framework/adc-athena.bin.gz, unpacked, is what the kernel's
# t8010_isp driver loads as apple/isp-s5l8960x.bin. Apple's file is not ours
# to hand out, so it is fetched once (about 1 MB of the image is read) and
# kept outside the repository; tools/stage.sh puts it into the image.
# Prints the file's path.
set -eu
. "$(dirname "$0")/env.sh"
ipsw=https://updates.cdn-apple.com/2021WinterFCS/fullrestores/001-90777/D1E46A9D-8C08-41DA-AA56-013C1D118A57/iPhone_4.7_12.5.1_16H22_Restore.ipsw
member=System/Library/PrivateFrameworks/H6ISPServices.framework/adc-athena.bin.gz
want=d2775f8db51adbf391a4cacb4da0030917d12dd1c39367963359b4051669ed45
sum() { shasum -a 256 "$1" 2>/dev/null || sha256sum "$1"; }
mkdir -p "$(dirname "$CAMERA_FW")"
if [ ! -f "$CAMERA_FW" ] || [ "$(sum "$CAMERA_FW" | cut -d' ' -f1)" != "$want" ]; then
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    "$ORCHARD" fw cat "$ipsw" --image OS --board n61ap "$member" > "$tmp/fw.gz"
    gunzip -c "$tmp/fw.gz" > "$tmp/fw"
    got=$(sum "$tmp/fw" | cut -d' ' -f1)
    if [ "$got" != "$want" ]; then
        echo "camera-fw: unexpected firmware (sha256 $got)" >&2
        exit 1
    fi
    mv "$tmp/fw" "$CAMERA_FW"
fi
echo "$CAMERA_FW"
