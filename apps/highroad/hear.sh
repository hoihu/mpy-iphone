#!/bin/sh
# hear.sh NAME SECONDS [option=value...]: a drive's sound without the phone or a speaker:
# build/highroad/sound/NAME.wav (options: src/hear.c). solo=2 is the engine alone.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/highroad
zstd=${ZSTD:-$(brew --prefix zstd 2>/dev/null || echo /usr)}
mkdir -p "$out/sound"
cc -O3 -ffast-math -fno-finite-math-only -Wall -Wextra -Wno-missing-field-initializers -I"$zstd/include" -L"$zstd/lib" "$here"/src/hear.c "$here"/src/sound.c "$here"/src/car.c "$here"/src/world.c -lzstd -lm -o "$out/hear.$1"
name=$1 seconds=$2; shift 2
"$out/hear.$name" "$out/drive.pak" "$seconds" "$out/sound/$name.f32" "$@"
ffmpeg -v error -y -f f32le -ar 48000 -ac 1 -i "$out/sound/$name.f32" "$out/sound/$name.wav"
rm "$out/sound/$name.f32" "$out/hear.$name"
