#!/bin/sh
# Check the heat control (system/heat.py) on this computer, with the
# phone's MicroPython binary and a made-up chip.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
[ -x "$repo/build/micropython" ] || "$repo/micropython/build.sh"
exec podman run --rm --platform linux/arm64 -v "$repo/build/micropython:/usr/bin/micropython:ro" \
    -v "$repo/system:/system:ro" -v "$repo/micropython/tests:/tests:ro" -e MICROPYPATH=.frozen:/system \
    docker.io/library/alpine:3.22 sh -c 'mkdir /tmp/t && exec micropython /tests/heat_check.py /tmp/t'
