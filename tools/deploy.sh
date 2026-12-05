#!/bin/sh
# Hot deploy: copy app/ to the running phone and restart the app. No reboot,
# no DFU. With --rootfs it also syncs payload/rootfs (MicroPython binary,
# system scripts) into the running RAM system.
set -eu
. "$(dirname "$0")/env.sh"
mkdir -p "$repo/build"
tar -C "$repo/app" -cf "$repo/build/app.tar" $(cd "$repo/app" && ls *.py)
"$ORCHARD" push "$repo/build/app.tar" /run/app.tar >/dev/null
if [ "${1:-}" = "--rootfs" ]; then
    "$repo/tools/stage.sh"
    # wpa_supplicant.conf travels separately (wifi.sh); never in this tarball
    tar -C "$repo/payload/rootfs" --exclude etc/wpa_supplicant.conf -cf "$repo/build/rootfs.tar" .
    "$ORCHARD" push "$repo/build/rootfs.tar" /run/rootfs.tar >/dev/null
    # the running binary can't be overwritten in place: unpack beside, then rename
    "$ORCHARD" exec -- sh -c 'mkdir -p /run/rootfs.new && tar -xf /run/rootfs.tar -C /run/rootfs.new && cd /run/rootfs.new && find . -type f | while read -r f; do mkdir -p "/${f%/*}"; cp -p "$f" "/$f.new" && mv "/$f.new" "/$f"; done; rm -rf /run/rootfs.new /run/rootfs.tar'
fi
"$ORCHARD" exec -- sh -c 'rm -rf /run/app.new && mkdir /run/app.new && tar -xf /run/app.tar -C /run/app.new && rm -rf /run/app /run/app.tar && mv /run/app.new /run/app && /usr/libexec/mpy-app restart'
sleep 2
"$ORCHARD" exec -- /usr/libexec/mpy-app log 8
