#!/bin/sh
# test.sh [log|people]: the car's physics alone, on this computer: what it can do on
# dry tar, in the wet and on snow, and test drivers round the track.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/highroad
zstd=${ZSTD:-$(brew --prefix zstd 2>/dev/null || echo /usr)}
cc -O2 -Wall -I"$zstd/include" -L"$zstd/lib" "$here"/src/test_car.c "$here"/src/car.c "$here"/src/world.c -lzstd -lm -o "$out/test_car"
if [ "${1:-}" = people ]; then       # with each amount of help at the same time
    t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
    for a in 0 1 2; do
        "$out/test_car" "$out/drive.pak" people $a >"$t/1$a" &
        for n in 0 1; do "$out/test_car" "$out/drive.pak" people $a $n >"$t/2$a$n" & done
    done
    wait; cat "$t"/*; exit
fi
exec "$out/test_car" "$out/drive.pak" "$@"
