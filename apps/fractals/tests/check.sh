#!/bin/sh
# Is the engine's arithmetic right? Every formula against exact numbers, down to
# 1e-250, each in a process of its own:
#
#   apps/fractals/build.sh && apps/fractals/tests/check.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../../.." && pwd)/build/fractals
podman run --rm --platform linux/arm64 -v "$out:/out:ro" fractals-build sh -c '
for f in 0 1 2 3 4; do
    { /out/check $f >/tmp/$f 2>&1 && touch /tmp/$f.ok; } &
done
wait
bad=0
for f in 0 1 2 3 4; do
    if [ -f /tmp/$f.ok ]; then tail -1 /tmp/$f; else cat /tmp/$f; bad=1; fi
done
exit $bad'
