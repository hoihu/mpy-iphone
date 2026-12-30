#!/bin/sh
# Hot deploy: copy the system (system/ and sdk/) to the running phone and
# restart it. No reboot, no DFU. Apps and games are packages of their own:
# tools/app.sh. With --rootfs it also syncs payload/rootfs (MicroPython binary,
# system scripts) into the running RAM system first.
set -eu
. "$(dirname "$0")/env.sh"
claim_phone "tools/deploy.sh"
mkdir -p "$repo/build"
if [ "${1:-}" = "--rootfs" ]; then
    "$repo/tools/stage.sh"
    # the Wi-Fi config travels separately (wifi.sh), never in this tarball
    tar -C "$repo/payload/rootfs" --exclude ./etc/wpa_supplicant.conf -czf "$repo/build/rootfs.tgz" .
    phone_push "$repo/build/rootfs.tgz" /run/rootfs.tgz
    # a running binary can't be overwritten in place: copy beside, then rename
    phone_run 'set -e
rm -rf /run/rootfs.new; mkdir /run/rootfs.new
tar -xzf /run/rootfs.tgz -C /run/rootfs.new
cd /run/rootfs.new
find . -type f | while read -r f; do
    mkdir -p "/${f%/*}"; cp -p "$f" "/$f.new"; mv "/$f.new" "/$f"
done
rm -rf /run/rootfs.new /run/rootfs.tgz
echo "rootfs synced"'
fi
"$repo/tools/system.sh" "$repo/build/system"
rm -f "$repo/build/system/identity.json"
[ -z "$PHONE" ] || phones identity "$PHONE" >"$repo/build/system/identity.json"
(cd "$repo/build/system" && COPYFILE_DISABLE=1 tar -czf "$repo/build/app.tgz" $(ls))
phone_push "$repo/build/app.tgz" /run/app.tgz
phone_run 'set -e
rm -rf /run/app.new; mkdir /run/app.new
tar -xzf /run/app.tgz -C /run/app.new
rm -rf /run/app /run/app.tgz; mv /run/app.new /run/app
[ ! -f /run/app/identity.json ] || mv /run/app/identity.json /data/identity.json
/usr/libexec/mpy-app restart
sleep 3
/usr/libexec/mpy-app log 6'
