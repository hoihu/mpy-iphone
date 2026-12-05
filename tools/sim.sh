#!/bin/sh
# Render the app off-screen with the phone's MicroPython binary (arm64 Linux
# container) and write build/screen.png: a preview without the phone.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
[ -x "$repo/build/micropython" ] || "$repo/micropython/build.sh"
podman run --rm --platform linux/arm64 \
    -v "$repo/app:/app:ro" -v "$repo/build:/out" -w /app \
    -e MPY_SIM=/out/screen.ppm -e TZ="${TZ:-CET-1CEST,M3.5.0,M10.5.0/3}" \
    docker.io/library/alpine:3.22 /out/micropython -X heapsize=16M main.py
python3 "$repo/tools/ppm2png.py" "$repo/build/screen.ppm" "$repo/build/screen.png"
echo "$repo/build/screen.png"
