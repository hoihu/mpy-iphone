#!/bin/sh
# replay.sh PATHS LEVELS [shots]: test/replay.py in the phone's MicroPython
# (LEVELS: 1,2,3). PATHS is what test/solve.py --path wrote.
# replay.sh - journey: test/journey.py.
set -eu
repo=$(cd "$(dirname "$0")/../../.." && pwd)
mkdir -p "$repo/build/bramble"
if [ "$2" = journey ]; then
    exec podman run --rm --platform linux/arm64 -v "$repo/build/system:/app:ro" -v "$repo/build:/out" \
        -v "$repo/apps:/apps:ro" -w /app docker.io/library/alpine:3.22 \
        /out/micropython -X heapsize=16M /apps/bramble/test/journey.py
fi
exec podman run --rm --platform linux/arm64 -v "$repo/build/system:/app:ro" -v "$repo/build:/out" \
    -v "$repo/apps:/apps:ro" -v "$1:/paths.json:ro" -w /app docker.io/library/alpine:3.22 \
    /out/micropython -X heapsize=16M /apps/bramble/test/replay.py /paths.json "$2" ${3:-}
