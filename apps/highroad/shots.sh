#!/bin/sh
# shots.sh SPEC...: pictures of the game without the phone, drawn by a
# software Vulkan (lavapipe): build/highroad/shots/NN.png. See src/main.c for SPEC.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/highroad
mkdir -p "$out/shots"
rm -f "$out"/shots/*
# three at a time, each in a directory of its own
podman run --rm --platform linux/arm64 -v "$out:/out" -e DRIVE_TRIS="${DRIVE_TRIS:-}" -e DRIVE_SCALE="${DRIVE_SCALE:-1}" drive-build sh -euc '
i=0
for spec; do echo "$(printf %02d $i) $spec"; i=$((i + 1)); done | xargs -P 3 -n 2 sh -euc '"'"'
    mkdir -p /tmp/$0 && /out/engine/drive /out/drive.pak --shots /tmp/$0 "$1" | sed "s#/tmp/$0/00.ppm#$0 $1#" && mv /tmp/$0/00.ppm /out/shots/$0.ppm'"'"'
' sh "$@"
for f in "$out"/shots/*.ppm; do
    python3 "$here/../../tools/ppm2png.py" "$f" "${f%.ppm}.png" && rm "$f"
done
