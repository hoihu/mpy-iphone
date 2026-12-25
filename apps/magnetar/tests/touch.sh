#!/bin/sh
# Plays with scripted fingers, no window and no sound: touch.sh SCRIPT [args].
# Pictures (`shot`) land in build/magnetar/touch/ as PNG.
set -eu
repo=$(cd "$(dirname "$0")/../../.." && pwd)
s=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); shift
mkdir -p "$repo/build/magnetar/touch"; cd "$repo/build/magnetar/touch"
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy MAGNETAR_SCRIPT=$s ../magnetar-mac -pak ../magnetar.pak "$@"
for f in *.ppm; do python3 "$repo/tools/ppm2png.py" "$f" "${f%.ppm}.png"; done
