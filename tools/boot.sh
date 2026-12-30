#!/bin/sh
# Cold boot: the only step that needs the phone in DFU mode. Builds what is
# missing, then waits (up to 15 min) for DFU and boots over the ibss route,
# which works on this Mac where the Pongo routes fail.
set -eu
. "$(dirname "$0")/env.sh"
dfu_phone "tools/boot.sh" "$@"
"$repo/tools/stage.sh"
# orchard sends kernel, device trees, initramfs and the board's firmware (up to
# 1.5 MB, which it adds at boot) in one upload as long as they are under 40 MiB.
# More goes through m1n1's USB proxy afterwards, which hung with our m1n1
# (2026-12-06: 45 MB stalled, m1n1 dead until the next DFU). A linux.bin of
# 41.6 MB booted in one upload on 2026-12-30, every byte in place.
"$ORCHARD" build "$repo/payload" --device n61 --loader "$M1N1_BIN" $(kernel_args) >/dev/null
size=$(stat -f %z "$repo/payload/out/apple-4k/linux.bin" 2>/dev/null || stat -c %s "$repo/payload/out/apple-4k/linux.bin")
if [ "$size" -gt 40000000 ] && [ -z "${MPY_FORCE_BIG:-}" ]; then
    echo "boot: linux.bin is $size bytes; over 40 MB orchard uploads through m1n1's proxy, which hangs on this phone. Make the image smaller (MPY_FORCE_BIG=1 to try anyway)." >&2
    exit 1
fi
exec "$ORCHARD" run "$repo/payload" --device n61 --ibss $(kernel_args) \
    --m1n1 "$M1N1_MACHO" --loader "$M1N1_BIN" --wait "${DFU_WAIT:-900}" $PHONE_DFU "$@"
