#!/bin/sh
# Check position and speed (system/place.py, modem/nmea.py) on this computer,
# with the phone's MicroPython binary, on trips whose true speed is known.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
[ -x "$repo/build/micropython" ] || "$repo/micropython/build.sh"
exec podman run --rm --platform linux/arm64 -v "$repo/build/micropython:/micropython:ro" \
    -v "$repo/system:/system:ro" -v "$repo/modem:/modem:ro" -v "$repo/micropython/tests:/tests:ro" \
    -e MICROPYPATH=.frozen:/system:/modem docker.io/library/alpine:3.22 /micropython -X heapsize=200M /tests/place_check.py
