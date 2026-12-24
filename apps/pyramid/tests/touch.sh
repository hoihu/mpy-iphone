#!/bin/sh
# Plays with scripted fingers, no window and no sound: touch.sh SCRIPT [args].
# Pictures (`shot`) land in build/pyramid/touch/ as PNG.
set -eu
repo=$(cd "$(dirname "$0")/../../.." && pwd)
s=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); shift
mkdir -p "$repo/build/pyramid/touch"; cd "$repo/build/pyramid/touch"
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy PYRAMID_SCRIPT=$s ../pyramid-mac -pak ../pyramid.pak "$@"
for f in *.ppm; do python3 "$repo/tools/ppm2png.py" "$f" "${f%.ppm}.png"; done
