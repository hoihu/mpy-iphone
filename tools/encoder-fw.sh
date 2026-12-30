#!/bin/sh
# Get the video encoder's firmware for tools/stage.sh. Without it the kernel's
# apple-ave driver has no H.264, and the Webcam app nothing to send.
#
# It is a part of iOS's kernel (AppleAVEH7), which Orchard's tool takes out of
# Apple's restore image (about 13 MB of it are read); what to look for is
# tools/encoder-fw. That needs a tool from 0.4.68 on: tools/camera-tuning.sh
# keeps one beside its results.
# Prints the file's path.
set -eu
. "$(dirname "$0")/env.sh"
want=7d95ed9528efaa408e28e3374b52338f121045c0bdf80133256fedf224376212
sum() { { shasum -a 256 "$1" 2>/dev/null || sha256sum "$1" 2>/dev/null; } | cut -d' ' -f1; }
if [ "$(sum "$ENCODER_FW")" = "$want" ]; then echo "$ENCODER_FW"; exit; fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
"$repo/tools/camera-tuning.sh" >/dev/null
for tool in "$ORCHARD" "$(dirname "$CAMERA_TUNING")/orchard-0.4.68"; do
    [ -x "$tool" ] || continue
    rm -rf "$tmp/out"
    "$tool" fw build n61 --type peripheral --data "$repo/tools/encoder-fw" --cache "$tmp/cache" --out "$tmp/out" >"$tmp/log" 2>&1 || continue
    got=$tmp/out/lib/firmware/apple/ave-t7001.bin
    [ "$(sum "$got")" = "$want" ] || continue
    mkdir -p "$(dirname "$ENCODER_FW")"
    mv "$got" "$ENCODER_FW"
    echo "$ENCODER_FW"
    exit
done
echo "encoder-fw: $(tail -1 "$tmp/log")" >&2
exit 1
