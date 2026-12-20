#!/bin/sh
# Check the camera module's picture code (micropython/modules/v4l2/nv12.c) on
# this computer: needs a C compiler and Python with Pillow.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -O2 -Wall -Wextra -I"$repo/micropython/modules/v4l2" -o "$tmp/nv12_tool" \
    "$repo/micropython/tests/nv12_tool.c" "$repo/micropython/modules/v4l2/nv12.c" -lm
python3 "$repo/micropython/tests/nv12_check.py" "$tmp/nv12_tool" "$tmp"
