#!/bin/sh
# Check how fbdev brings frames to the glass (micropython/modules/fbdev/pages.c)
# without the phone: MicroPython built with a screen that is a file and a clock
# (micropython/tests/fakefb.h), in a copy of the shared build tree.
#   tools/test-pages.sh          the checks
#   tools/test-pages.sh keep     and build/micropython from the same copy, for
#                                a branch that must leave the shared tree alone;
#                                build/micropython-fakefb is the one with the
#                                made-up screen
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$repo/build"
podman run --rm --platform linux/arm64 -v "$repo/micropython:/work/micropython:ro" -v "$repo/build:/out" \
    -v mpy-iphone-cache:/cache:ro -e VERSION="$(cat "$repo/micropython/VERSION")" -e KEEP="${1:-}" docker.io/library/alpine:3.22 sh -euc '
apk add --no-cache build-base git python3 linux-headers pkgconf >/dev/null
from=/cache/micropython-$VERSION-$(cat /work/micropython/patches/*.patch | sha256sum | cut -c1-12)
[ -d "$from" ] || { echo "run micropython/build.sh once first" >&2; exit 1; }
cp -a "$from" /tmp/mpy
cd /tmp/mpy
rm -rf ports/unix/build-standard
build() {
    make -s -C ports/unix -j6 VARIANT=standard MICROPY_PY_FFI=0 MICROPY_PY_BTREE=0 \
        USER_C_MODULES=/work/micropython/modules LDFLAGS_EXTRA=-static "$@" >/tmp/build.log 2>&1 || { tail -40 /tmp/build.log; exit 1; }
}
if [ "$KEEP" = keep ]; then
    build
    strip -o /out/micropython ports/unix/build-standard/micropython
    ls -l /out/micropython
    # the same again, with only fbdev.c rebuilt on the made-up screen
    find ports/unix/build-standard -name "fbdev*.o" -delete
fi
build CFLAGS_EXTRA=-DFBDEV_TEST_SCREEN=\\\"/work/micropython/tests/fakefb.h\\\"
[ "$KEEP" != keep ] || cp ports/unix/build-standard/micropython /out/micropython-fakefb
# what a boot leaves on the screen
python3 -c "open(\"/tmp/fb\", \"wb\").write(bytes([0x11, 0x11, 0x11, 0]) * (752 * 1334 * 2))"
run() {
    name=$1; shift
    mkdir "/tmp/$name"; cd "/tmp/$name"; cp /tmp/fb .
    env FAKEFB_LOG=fb.log "$@" /tmp/mpy/ports/unix/build-standard/micropython /work/micropython/tests/pages_check.py "$name" 2>&1
}
run two & a=$!
run one FAKEFB_PAGES=1 & b=$!
run nosync FAKEFB_PAGES=1 FAKEFB_NOSYNC=1 & c=$!
run fails-at-once FAKEFB_NOPAN=1 & d=$!
run fails-later FAKEFB_NOPAN=8 & e=$!
bad=0
for p in $a $b $c $d $e; do wait $p || bad=1; done
exit $bad
'
