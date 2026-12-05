#!/bin/sh
# Build MicroPython's unix port as one static aarch64 Linux binary, with this
# repo's C modules (modules/*), in an arm64 Alpine container (native on an
# Apple Silicon Mac). Output: build/micropython.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
repo=$(dirname "$here")
version=$(cat "$here/VERSION")
mkdir -p "$repo/build"
podman run --rm --platform linux/arm64 \
    -v "$here:/work/micropython:ro" \
    -v "$repo/build:/out" \
    -v mpy-iphone-cache:/cache \
    -e VERSION="$version" \
    docker.io/library/alpine:3.22 sh -euc '
apk add --no-cache build-base git python3 linux-headers pkgconf >/dev/null
src=/cache/micropython-$VERSION
if [ ! -d "$src/.git" ]; then
    git clone -q --depth 1 --branch "$VERSION" https://github.com/micropython/micropython "$src"
fi
cd "$src"
make -s -C ports/unix submodules VARIANT=standard
make -s -C mpy-cross -j"$(nproc)"
make -s -C ports/unix -j"$(nproc)" VARIANT=standard \
    MICROPY_PY_FFI=0 MICROPY_PY_BTREE=0 \
    USER_C_MODULES=/work/micropython/modules \
    LDFLAGS_EXTRA=-static
strip -o /out/micropython ports/unix/build-standard/micropython
cp mpy-cross/build/mpy-cross /out/mpy-cross-linux
file /out/micropython 2>/dev/null || true
ls -l /out/micropython
'
