#!/bin/sh
# Build the engine (src/) as one static aarch64 Linux program: build/fractals/fractal,
# the player of its sound (build/fractals/player), and the program that checks its arithmetic (tests/check.sh runs it).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/fractals
mkdir -p "$out"
podman build -q -t fractals-build - >/dev/null <<'EOT'
FROM docker.io/library/alpine:3.22
RUN apk add --no-cache build-base linux-headers python3
EOT
podman run --rm --platform linux/arm64 -v "$here:/src:ro" -v "$out:/out" fractals-build sh -euc '
F="-O3 -ffp-contract=off -fno-math-errno -fno-trapping-math -march=armv8-a -mtune=cortex-a57 -static -Wall -Wextra"
cd /src/src
cc $F -o /out/fractal main.c kernels.c deep.c -lm -lpthread
cc $F -o /out/player sound.c -lm -lpthread
strip /out/fractal /out/player
cc $F -I. -o /out/check ../tests/check.c kernels.c deep.c -lm -lpthread
'
ls -l "$out/fractal" "$out/player"
