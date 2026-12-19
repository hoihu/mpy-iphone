#!/bin/sh
# Build MicroPython's unix port as one static aarch64 Linux binary, with this
# repo's C modules (modules/*) and patches (patches/*.patch), in an arm64
# Alpine container (native on an Apple Silicon Mac). Output: build/micropython.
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
# Each patch set gets its own checkout in the shared cache volume, so the
# pristine one (and other branches building from it) is never modified.
src=/cache/micropython-$VERSION
if ls /work/micropython/patches/*.patch >/dev/null 2>&1; then
    src=$src-$(cat /work/micropython/patches/*.patch | sha256sum | cut -c1-12)
fi
if [ ! -d "$src/.git" ]; then
    rm -rf "$src" "$src.tmp"
    git clone -q --depth 1 --branch "$VERSION" https://github.com/micropython/micropython "$src.tmp"
    for p in /work/micropython/patches/*.patch; do
        [ -e "$p" ] || continue
        echo "applying $(basename "$p")"
        git -C "$src.tmp" apply "$p"
    done
    mv "$src.tmp" "$src"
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
