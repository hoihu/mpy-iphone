#!/bin/sh
# The phone's side of tools/provision.sh; runs in the RAM system, from
# /run/prov, next to the tools that the computer brought (fs/, apfs-scan).
#   phone.sh info              what is this phone, and what is on its flash?
#   phone.sh backup            copy this phone's own files to /run/prov/out
#   phone.sh erase SERIAL      ERASE the flash: boot and data partition
#   phone.sh data              /data: modem files and Wi-Fi from /run/prov/in
#   phone.sh check             is it all there, and will m1n1 start it?
# Only `erase` destroys anything, and only on the phone with that serial number.
set -u
D=${DISK:-/dev/asp0n1}
DT=${DT:-/proc/device-tree}
W=/run/prov
FACTORY=/System/Library/Caches/com.apple.factorydata
BASEBAND=/usr/local/standalone/firmware/Baseband

APFS=7C3457EF-0000-11AA-AA11-00306543ECAC
BOOT=BC13C2FF-59E6-4262-A352-B275FD6F7172       # "Linux extended boot"
# m1n1 starts an entry only if its root=PARTUUID= has the type "arm64 root",
# although ours just holds /data.
ROOT=B921B045-1DF0-41C3-AF44-4C6F280D3FAE
ROOT_ID=425A9F13-D07E-4B9B-AD7A-C06E7DCA985F    # as in tools/install-boot.sh

die() { echo "phone: $*"; exit 1; }
tool() { t=$1; shift; "$W/fs/ld-musl-aarch64.so.1" --library-path "$W/fs" "$W/fs/$t" "$@"; }
serial() { tr -d '\0' <"$DT/serial-number"; }
table() { tool sfdisk -d "$D" 2>/dev/null | sed -n 's/^\([^ ]*\) : start= *\([0-9]*\), size= *\([0-9]*\), type=\([^,]*\), uuid=\([^,]*\).*/\1 \2 \3 \4 \5/p'; }
part() { table | awk -v p="${D}p$1" '$1 == p'; }    # node start size type uuid
bytes() { dd if="$1" bs=1 skip="$2" count="$3" 2>/dev/null | od -An -tx1 | tr -d ' \n'; }

# apple: iOS alone. mpy: ours. half: our partitions, not formatted to the end.
# empty: a table without partitions. other: anything else.
state() {
    tool sfdisk -d "$D" 2>/dev/null | grep -q '^label: gpt' || { echo other; return; }
    n=$(table | wc -l)
    [ "$n" -gt 0 ] || { echo empty; return; }
    if [ "$n" = 1 ] && [ "$(table | cut -d' ' -f4)" = $APFS ]; then echo apple; return; fi
    set -- $(part 2) - - - - -; b=$4
    set -- $(part 3) - - - - -
    if [ "$b" = $BOOT ] && [ "$5" = $ROOT_ID ]; then
        if [ "$(bytes "${D}p2" 510 2)" = 55aa ] && [ "$(bytes "${D}p3" 1080 2)" = 53ef ]; then echo mpy; else echo half; fi
    else
        echo other
    fi
}

# Nothing may use the flash: the app, the modem and its daemon let go of /data.
release() {
    [ ! -x /usr/libexec/mpy-app ] || /usr/libexec/mpy-app stop
    for p in $(ps | grep -E 'modem-up|sahara\.py|gpsd\.py' | grep -v grep | awk '{print $1}'); do kill "$p" 2>/dev/null; done
    [ ! -e /sys/bus/platform/devices/baseband/control ] || echo off >/sys/bus/platform/devices/baseband/control
    i=0
    while grep -q " /data " /proc/mounts && [ $i -lt 10 ]; do sync; umount /data 2>/dev/null || sleep 1; i=$((i + 1)); done
    ! grep -qE "^$D(p[0-9]+)? " /proc/mounts || die "the flash is in use: $(grep "^$D" /proc/mounts | head -1)"
}

info() {
    [ -b "$D" ] || die "no flash at $D"
    echo "board=$(tr '\0' '\n' <"$DT/compatible" | head -1)"
    echo "serial=$(serial)"
    echo "gb=$(($(blockdev --getsize64 "$D") / 1000000000))"
    echo "sector=$(blockdev --getss "$D")"
    echo "battery=$(cat /sys/class/power_supply/battery/capacity 2>/dev/null)"
    echo "state=$(state)"
}

backup() {
    [ "$(state)" = apple ] || die "there is no iOS to copy from"
    release
    for d in /dev/asp0n*; do [ ! -b "$d" ] || blockdev --setro "$d"; done
    rm -rf "$W/out"; mkdir -p "$W/out/ns"; cd "$W/out" || exit 1
    set -- $(part 1); base=$(($2 * 4096))
    "$W/apfs-scan" "$D" $base >scan.txt 2>&1 || { cat scan.txt; die "iOS's file system cannot be read"; }
    # The system volume has a different name on every iOS: ask each one that is
    # not encrypted (flag 1).
    sed -n "s/^volume [0-9]* '\(.*\)' block [0-9]* flags \(0x[0-9a-f]*\).*/\2 \1/p" scan.txt | while read -r flags name; do
        [ $((flags & 1)) = 1 ] || continue
        case "$name" in
        *[:@]*) continue ;;
        'Baseband Data') "$W/apfs-scan" "$D" $base ios "$name" ;;
        *) "$W/apfs-scan" "$D" $base ios "$name@$FACTORY" "$name@$BASEBAND" "$name@/System/Library/CoreServices:SystemVersion" ;;
        esac
    done >copy.txt 2>&1
    if grep -E 'FAILED|ERROR' copy.txt; then die "not every file could be read"; fi
    # flat names, whatever the volumes are called
    mkdir -p unit/factory unit/mav10
    find ios -path '*/com.apple.factorydata/*' -type f -exec cp {} unit/factory/ \;
    find ios -path '*/Baseband/Mav10/*' -type f -exec cp {} unit/mav10/ \;
    find ios -name efs1.bin -exec cp {} unit/ \;
    find ios -name SystemVersion.plist -exec cp {} unit/ \;
    rm -rf ios
    for d in /dev/asp0n*; do
        case "$d" in "$D"*) ;; *) [ ! -b "$d" ] || dd if="$d" of="ns/${d##*/}.img" bs=4096 2>/dev/null ;; esac
    done
    dd if="$D" of=ns/asp0n1-head.img bs=4096 count=8 2>/dev/null
    tool sfdisk -d "$D" >ns/asp0n1.sfdisk 2>/dev/null
    find . -type f ! -name all.sha256 -exec sha256sum {} + >all.sha256
    tar cf - . | gzip -1 >"$W/out.tgz"
    size=$(stat -c %s "$W/out.tgz"); i=0; rm -f "$W"/part.*
    while [ $((i * 8388608)) -lt "$size" ]; do
        dd if="$W/out.tgz" of="$W/part.$(printf %02d $i)" bs=8388608 skip=$i count=1 2>/dev/null; i=$((i + 1))
    done
    echo "sum=$(sha256sum "$W/out.tgz" | cut -d' ' -f1)"; echo "parts=$i"
    rm -rf "$W/out" "$W/out.tgz"
}

erase() {
    [ -n "${1:-}" ] && [ "$1" = "$(serial)" ] || die "this is phone $(serial), not ${1:-?}: nothing erased"
    case "$(state)" in apple | empty | half) ;; *) die "flash is '$(state)': nothing erased" ;; esac
    [ "$(blockdev --getss "$D")" = 4096 ] || die "unexpected sector size: nothing erased"
    release
    blockdev --setrw "$D"
    tool sfdisk -q --no-reread --wipe always --wipe-partitions always "$D" <<T || die "the partition table was not written"
label: gpt
unit: sectors
first-lba: 6

2 : start=256, size=262144, type=$BOOT, name="boot"
3 : start=262400, type=$ROOT, uuid=$ROOT_ID, name="data"
T
    sync; blockdev --rereadpt "$D" 2>/dev/null
    i=0; while [ ! -b "${D}p3" ] && [ $i -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
    [ -b "${D}p2" ] && [ -b "${D}p3" ] || die "the new partitions did not appear"
    blockdev --setrw "${D}p2"; blockdev --setrw "${D}p3"
    # The data partition last: only with it does `state` say mpy.
    dd if=/dev/zero of="${D}p3" bs=4096 count=1 2>/dev/null
    tool mkfs.fat -F 32 -S 4096 -s 1 -n BOOT "${D}p2" >/dev/null || die "boot partition not formatted"
    MKE2FS_CONFIG=$W/fs/mke2fs.conf tool mke2fs -q -F -t ext4 -b 4096 -m 0 -L data -E nodiscard "${D}p3" || die "data partition not formatted"
    sync
    [ "$(state)" = mpy ] || die "the flash does not read back as written"
    echo "erased and partitioned"
}

data() {
    [ "$(state)" = mpy ] || die "the flash is not set up yet"
    if ! grep -q ' /data ' /proc/mounts; then
        mkdir -p /data; blockdev --setrw "$D"; blockdev --setrw "${D}p3"
        mount -t ext4 -o rw,noatime "${D}p3" /data || die "/data does not mount"
    fi
    umask 077
    mkdir -p /data/firmware/mav10 /data/secrets/modem /data/var /data/apps
    cd "$W/in" || exit 1
    md5sum -c files.md5 >/dev/null || die "a file was damaged on the way"
    if [ -f modem/efs1.bin ]; then
        cp modem/* /data/secrets/modem/ && cp mav10/* /data/firmware/mav10/ || die "/data is full?"
        touch /data/secrets/modem/from-ios       # modem-up: use these, not the image's
    fi
    if [ -f wpa_supplicant.conf ]; then cp wpa_supplicant.conf /data/secrets/ || die "/data is full?"; fi
    sync
    echo "data: modem files $([ -e /data/secrets/modem/from-ios ] && echo yes || echo no), Wi-Fi $([ -f /data/secrets/wpa_supplicant.conf ] && echo yes || echo no)"
}

# The rules m1n1 applies (rust/src/bls.rs), before anyone has to press buttons.
check() {
    bad=0; no() { echo "check: $*"; bad=1; }
    release
    [ "$(table | awk -v t=$BOOT '$4 == t' | wc -l)" = 1 ] || no "not exactly one boot partition"
    m=/run/prov/p2; mkdir -p $m; echo 3 >/proc/sys/vm/drop_caches
    mount -t vfat -o ro "${D}p2" $m || die "the boot partition does not mount"
    e=$m/loader/entries/mpy-iphone.conf
    if [ -f "$e" ]; then
        id=$(sed -n 's/^options .*root=PARTUUID=\([^ ]*\).*/\1/p' "$e" | tr a-z A-Z)
        [ "$(table | awk -v u="$id" '$5 == u {print $4}')" = $ROOT ] || no "root=PARTUUID=$id is not an arm64 root partition"
        for k in linux initrd devicetree; do
            f=$m$(sed -n "s/^$k //p" "$e")
            if [ -f "$f" ]; then echo "$k=$(md5sum "$f" | cut -d' ' -f1)"; else no "$k is missing"; fi
        done
        zcat "$m$(sed -n 's/^initrd //p' "$e")" >/dev/null 2>&1 || no "the initrd is damaged"
        grep -q '^default mpy-iphone' $m/loader/loader.conf || no "mpy-iphone is not the default"
    else
        no "there is no boot entry"
    fi
    umount $m
    tool e2fsck -fn "${D}p3" >$W/fsck.txt 2>&1 || { tail -3 $W/fsck.txt; no "the data partition has errors"; }
    [ $bad = 0 ] && echo "check=ok"
}

cmd=${1:-}; [ $# -eq 0 ] || shift
case "$cmd" in
info | backup | erase | data | check) $cmd "$@" ;;
*) sed -n '2,9p' "$0"; exit 2 ;;
esac
