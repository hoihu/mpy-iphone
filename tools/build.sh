#!/bin/sh
# Build the RAM payload (kernel, modules, BusyBox, tools, our rootfs) for the
# iPhone 6 without touching the phone.
set -eu
. "$(dirname "$0")/env.sh"
"$repo/tools/stage.sh"
"$ORCHARD" build "$repo/payload" --device n61 --loader "$M1N1_BIN" $(kernel_args) "$@"
