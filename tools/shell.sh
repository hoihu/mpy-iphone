#!/bin/sh
# A root shell on the running phone (USB SSH), or one command: tools/shell.sh CMD...
set -eu
. "$(dirname "$0")/env.sh"
if [ $# -eq 0 ]; then exec "$ORCHARD" shell; fi
exec "$ORCHARD" exec -- "$@"
