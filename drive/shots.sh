#!/bin/sh
# shots.sh SPEC...: pictures of the game without the phone, drawn by a
# software Vulkan (lavapipe): build/drive/shots/NN.png. See src/main.c for SPEC.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(dirname "$here")/build/drive
mkdir -p "$out/shots"
rm -f "$out"/shots/*
podman run --rm --platform linux/arm64 -v "$out:/out" -e DRIVE_TRIS="${DRIVE_TRIS:-}" -e DRIVE_SCALE="${DRIVE_SCALE:-1}" drive-build \
    /out/engine/drive /out/drive.pak --shots /out/shots "$@"
for f in "$out"/shots/*.ppm; do
    python3 "$(dirname "$here")/tools/ppm2png.py" "$f" "${f%.ppm}.png" && rm "$f"
done
