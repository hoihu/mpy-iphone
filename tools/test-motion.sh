#!/bin/sh
# Check the motion sensor library (system/motion.py) on this computer, with the
# phone's MicroPython binary and a made-up /sys and /dev.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
[ -x "$repo/build/micropython" ] || "$repo/micropython/build.sh"
exec podman run --rm --platform linux/arm64 -v "$repo/build/micropython:/micropython:ro" \
    -v "$repo/system:/system:ro" -v "$repo/micropython/tests:/tests:ro" -e MICROPYPATH=.frozen:/system \
    docker.io/library/alpine:3.22 sh -c 'mkdir /tmp/t && exec /micropython /tests/motion_check.py /tmp/t'
