#!/bin/sh
# flash-system.sh: put the system (system/ and sdk/) into the boot image in the
# phone's flash, so that it is there after a cold boot. Only that part of the
# image changes: kernel, drivers, Wi-Fi and modem files stay as they are, so
# nothing has to be built and any checkout will do. The image from before
# stays beside it as initrd.before-swap.
#   tools/flash-system.sh           the system
#   tools/flash-system.sh --micropython   and build/micropython with it
#   tools/flash-system.sh undo      back to the image from before
set -eu
. "$(dirname "$0")/env.sh"
open_p2='set -e; mkdir -p /tmp/p2; blockdev --setrw /dev/asp0n1 2>/dev/null || true; blockdev --setrw /dev/asp0n1p2 2>/dev/null || true
mount -t vfat -o rw /dev/asp0n1p2 /tmp/p2; cd /tmp/p2/mpy-iphone'
close_p2='sync; cd /; umount /tmp/p2; rmdir /tmp/p2; blockdev --setro /dev/asp0n1p2 2>/dev/null || true'
if [ "${1:-}" = undo ]; then
    phone_run "$open_p2
if [ -f initrd.before-swap ]; then cp initrd.before-swap initrd.new && sync && mv initrd.new initrd && echo 'back to the image from before'; else echo 'there is none'; fi
$close_p2"
    exit
fi
binary=
if [ "${1:-}" = --micropython ]; then
    binary=$repo/build/micropython
    [ -x "$binary" ] || { echo "there is no build/micropython: micropython/build.sh makes it" >&2; exit 1; }
fi
t=$(mktemp -d)
trap 'rm -rf "${t:?}"' EXIT
phone_run "mkdir -p /tmp/p2; mount -t vfat -o ro /dev/asp0n1p2 /tmp/p2; cp /tmp/p2/mpy-iphone/initrd /run/boot-initrd; umount /tmp/p2; rmdir /tmp/p2; md5sum /run/boot-initrd" | tr -d '\r' >"$t/sum"
case "$MPY_TRANSPORT" in
usb) "$ORCHARD" pull /run/boot-initrd "$t/old" >/dev/null ;;
wifi) "$ORCHARD" pull --host "$MPY_HOST" --ram /run/boot-initrd "$t/old" >/dev/null ;;
*) "$ORCHARD" pull --serial /run/boot-initrd "$t/old" >/dev/null ;;
esac
grep -q "$(openssl md5 -r "$t/old" | cut -d' ' -f1)" "$t/sum" || { echo "the image did not arrive whole" >&2; exit 1; }
"$repo/tools/system.sh" "$t/system"
python3 "$repo/tools/initrd-swap.py" "$t/old" "$t/new" "$t/system" ${binary:+"$binary"}
sum=$(openssl md5 -r "$t/new" | cut -d' ' -f1)
phone_push "$t/new" /run/boot-initrd
phone_run "$open_p2
cp /run/boot-initrd initrd.new; rm /run/boot-initrd; sync; echo 3 >/proc/sys/vm/drop_caches
if echo '$sum  initrd.new' | md5sum -c >/dev/null 2>&1; then
    cp initrd initrd.before-swap; sync; mv initrd.new initrd; echo 'the system is in the boot image'
else
    rm initrd.new; echo 'the new image is damaged: nothing changed'
fi
ls -l; $close_p2"
