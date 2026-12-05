#!/bin/sh
# Cold boot: the only step that needs the phone in DFU mode. Builds what is
# missing, then waits (up to 15 min) for DFU and boots over the ibss route,
# which works on this Mac where the Pongo routes fail.
set -eu
. "$(dirname "$0")/env.sh"
"$repo/tools/stage.sh"
exec "$ORCHARD" run "$repo/payload" --device n61 --ibss $(kernel_args) \
    --m1n1 "$M1N1_MACHO" --loader "$M1N1_BIN" --wait "${DFU_WAIT:-900}" "$@"
