#!/bin/sh
# A root shell on the running phone, or one command: tools/shell.sh 'CMD; CMD'.
# Interactive shells need SSH (USB or MPY_HOST for Wi-Fi); commands work over
# any transport (see env.sh).
set -eu
. "$(dirname "$0")/env.sh"
if [ $# -eq 0 ]; then
    pick_transport || exit 1
    case "$MPY_TRANSPORT" in
    wifi) exec "$ORCHARD" shell --host "$MPY_HOST" --ram ;;
    usb) exec "$ORCHARD" shell $PHONE_AT ;;
    *) echo "no SSH route to the phone; for serial run: screen $PHONE_PORT 115200" >&2; exit 1 ;;
    esac
fi
phone_run "$*"
