#!/bin/sh
# Fast cold boot: wait for DFU mode and launch the mpy-iphone entry installed
# on /dev/asp0n1p2 directly from internal flash (skips uploading the RAM image).
set -eu
. "$(dirname "$0")/env.sh"
dfu_phone "tools/launch.sh" "$@"
exec "$ORCHARD" launch --ibss --m1n1 "$M1N1_MACHO" --wait "${DFU_WAIT:-900}" $PHONE_DFU "$@"
