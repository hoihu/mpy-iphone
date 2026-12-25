#!/bin/sh
# Grab what the phone's screen shows right now: build/phone-screen.png
set -eu
. "$(dirname "$0")/env.sh"
mkdir -p "$repo/build"
# The memory may hold two screens (kernel/patches/0016): `modes` says how high
# one is ("U:750x1334p-0"), `pan` which of them the panel shows.
geo=$(phone_run 'f=/sys/class/graphics/fb0; s=$(cat $f/stride); v=$(cat $f/virtual_size); h=$(sed -n "1s/.*x\([0-9]*\).*/\1/p" $f/modes); h=${h:-${v#*,}}; p=$(cat $f/pan); dd if=/dev/fb0 bs=$s skip=${p#*,} count=$h 2>/dev/null | gzip > /run/fb.raw.gz; echo "${v%,*} $h $s"' | tail -1)
pick_transport
case "$MPY_TRANSPORT" in
usb) "$ORCHARD" pull /run/fb.raw.gz "$repo/build/fb.raw.gz" >/dev/null ;;
wifi) "$ORCHARD" pull --host "$MPY_HOST" --ram /run/fb.raw.gz "$repo/build/fb.raw.gz" >/dev/null ;;
serial) "$ORCHARD" pull --serial /run/fb.raw.gz "$repo/build/fb.raw.gz" >/dev/null ;;
esac
# shellcheck disable=SC2086
python3 "$repo/tools/fb2png.py" "$repo/build/fb.raw.gz" $geo "$repo/build/phone-screen.png"
echo "$repo/build/phone-screen.png"
