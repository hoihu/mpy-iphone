#!/bin/sh
# Check the camera module's picture code (nv12.c, photo.c and jpeg.c in
# micropython/modules/v4l2) on this computer: needs a C compiler and Python with Pillow.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -O2 -Wall -Wextra -I"$repo/micropython/modules/v4l2" -o "$tmp/nv12_tool" \
    "$repo/micropython/tests/nv12_tool.c" "$repo/micropython/modules/v4l2/nv12.c" \
    "$repo/micropython/modules/v4l2/photo.c" "$repo/micropython/modules/v4l2/jpeg.c" -lm -lpthread
python3 "$repo/micropython/tests/nv12_check.py" "$tmp/nv12_tool" "$tmp"
python3 "$repo/micropython/tests/photo_check.py" "$tmp/nv12_tool" "$tmp"
python3 "$repo/micropython/tests/camera_check.py" "$repo/system"
