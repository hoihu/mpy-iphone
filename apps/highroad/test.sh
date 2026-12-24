#!/bin/sh
# test.sh [log]: the car's physics alone, on this computer: what it can do on
# dry tar, in the wet and on snow, and test drivers round the track.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/highroad
zstd=${ZSTD:-$(brew --prefix zstd 2>/dev/null || echo /usr)}
cc -O2 -Wall -I"$zstd/include" -L"$zstd/lib" "$here"/src/test_car.c "$here"/src/car.c "$here"/src/world.c -lzstd -lm -o "$out/test_car"
exec "$out/test_car" "$out/drive.pak" "$@"
