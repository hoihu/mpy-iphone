#!/bin/bash
# Try tools/provision.sh without a phone: a container plays the phone, with
# Orchard's BusyBox and a 1.5 GB disk with a real APFS container and iOS's
# volumes on it. `orchard` is a stand-in (provision/test/).
# Needs a Mac (hdiutil makes the APFS) and podman; takes about two minutes.
set -euo pipefail
cd "$(dirname "$0")/.."
t=$(mktemp -d "$PWD/build/test-provision.XXXXXX")
export FAKE=$t BOX=mpy-provision-test CONTAINER_CONNECTION=podman-machine-default-root ORCHARD=$PWD/tools/provision/test/orchard MPY_TRANSPORT=usb BACKUP_DIR=$t/home DFU_WAIT=5 MPY_PHONES_DIR=$t/phones
unset MPY_PHONE
mkdir "$BACKUP_DIR"
ID=00046c3e0badcafe SN=TESTPHONE001
vol=
stop() {
    [ -z "$vol" ] || hdiutil detach -quiet "$vol" 2>/dev/null || true
    podman exec $BOX sh -c 'umount /data /run/prov/p2; /sbin/losetup -d $(cat /fake/loop); rm -f /dev/asp0n1 /dev/asp0n1p?' >/dev/null 2>&1 || true
    podman rm -f $BOX >/dev/null 2>&1 || true
    rm -rf "${t:?}"
}
trap stop EXIT
fails=0
ok() { if eval "$2"; then echo "ok    $1"; else echo "FAIL  $1"; tail -5 "$t/log" 2>/dev/null | sed 's/^/      /'; fails=$((fails + 1)); fi; }
prov() { tools/provision.sh --apps none "$@" >"$t/log" 2>&1 </dev/null; }
box() { podman exec $BOX sh -c "$1"; }
disk_sum() { box 'sync; md5sum </dev/asp0n1 | cut -d" " -f1'; }

# iOS's disk: one APFS container with a system, a data and a baseband volume
python3 tools/provision/test/files.py "$t/files" $ID
hdiutil create -quiet -size 600m -layout GPTSPUD -fs 'Case-sensitive APFS' -volname Copper.TestOS "$t/ios.dmg"
hdiutil attach -nobrowse -plist "$t/ios.dmg" >"$t/attach.plist"
read -r vol cont mnt <<<"$(python3 - "$t/attach.plist" <<'P'
import plistlib, sys, re
e = plistlib.load(open(sys.argv[1], "rb"))["system-entities"]
m = [x for x in e if x.get("mount-point")][0]
whole = min((x["dev-entry"] for x in e), key=len)
print(whole, re.sub(r"s\d+$", "", m["dev-entry"]), m["mount-point"])
P
)"
diskutil quiet apfs addVolume "$cont" 'Case-sensitive APFS' 'Baseband Data'
bb=$(diskutil list "$cont" | awk '/Baseband Data/ {print $NF}'); bb=$(diskutil info "$bb" | sed -n 's/^ *Mount Point: *//p')
[ -d "$bb" ] || { echo "the made-up baseband volume is not mounted"; exit 1; }
cp -R "$t/files/system/" "$mnt/"; cp -R "$t/files/baseband/" "$bb/"
sync; hdiutil detach -quiet "$vol"; vol=
hdiutil convert -quiet "$t/ios.dmg" -format UDTO -o "$t/ios"
python3 - "$t/ios.cdr" "$t/apfs.img" <<'P'
import struct, sys
d = open(sys.argv[1], "rb").read()
for i in range(128):
    e = d[1024 + i * 128:][:128]
    if e[:16] == bytes.fromhex("ef57347c0000aa11aa1100306543ecac"):
        a, b = struct.unpack_from("<QQ", e, 32); open(sys.argv[2], "wb").write(d[a * 512:(b + 1) * 512])
P
mkdir "$t/fake" "$t/fake/dt"
printf 'apple,n61\0apple,t7000\0' >"$t/fake/dt/compatible"; printf "$SN\0" >"$t/fake/dt/serial-number"
cp ~/Library/Caches/orchard/components/tools-published/*/busybox build/provision/tools/fs/sfdisk "$t/fake/"
cp payload/rootfs/usr/libexec/storage-up "$t/fake/"
echo "console=tty0 rdinit=/init" >"$t/fake/cmdline"
# What m1n1 and the kernel would do: start the entry only by m1n1's rule.
cat >"$t/fake/boot.sh" <<'S'
grep -q " /data " /proc/mounts && umount /data
rm -rf /run/* /tmp/*; mkdir -p /run/net /tmp/b; mount -t vfat -o ro /dev/asp0n1p2 /tmp/b || exit 1
sed -n 's/^options //p' /tmp/b/loader/entries/mpy-iphone.conf >/fake/cmdline; umount /tmp/b
id=$(sed -n 's/.*root=PARTUUID=\([^ ]*\).*/\1/p' /fake/cmdline | tr a-z A-Z)
/sbin/sfdisk -d /dev/asp0n1 | grep "uuid=$id" | grep -q B921B045-1DF0-41C3-AF44-4C6F280D3FAE || exit 1
sh /fake/storage-up; echo connected >/run/net/wifi-state; echo on >/run/modem.state
S
podman run -d --privileged --name $BOX -v "$t/fake:/fake" -v /dev:/dev docker.io/library/alpine:3.22 sleep 3600 >/dev/null
podman cp "$t/apfs.img" $BOX:/apfs.img
# /bb: the phone's BusyBox, all that its commands find (sfdisk and losetup are for this script)
# (loop devices need the podman machine's root user and its real /dev)
box 'apk add --no-cache sfdisk losetup >/dev/null; mkdir -p /bb /run/net; cp /fake/busybox /bb/; /bb/busybox --install -s /bb'
fresh() {       # a phone as it comes: iOS on a 1.5 GB flash with 4 KiB sectors
    echo dfu >"$FAKE/mode"; echo n61 >"$FAKE/board"; echo $ID >"$FAKE/ecid"; echo "rdinit=/init" >"$t/fake/cmdline"
    box 'umount /data 2>/dev/null; [ ! -f /fake/loop ] || /sbin/losetup -d $(cat /fake/loop) 2>/dev/null
rm -f /disk.img; truncate -s 1536M /disk.img
printf "label: gpt\nunit: sectors\nfirst-lba: 6\n8,,7C3457EF-0000-11AA-AA11-00306543ECAC\n" >/pt
l=$(/sbin/losetup --sector-size 4096 -P -f --show /disk.img); echo $l >/fake/loop
/sbin/blockdev --setrw $l       # a restart ends the write protection of phone.sh backup
for p in "" p1 p2 p3; do ln -sf $l$p /dev/asp0n1$p; done
/sbin/sfdisk -q $l </pt; dd if=/apfs.img of=$l bs=4096 seek=8 conv=notrunc 2>/dev/null; sync; partprobe $l 2>/dev/null; rm -rf /run/prov /data/*'
}

echo "--- what must not happen"
fresh
echo two >"$FAKE/mode"; ok "two phones: refused" '! prov --yes && grep -q "more than one phone" "$t/log"'
fresh; echo n56 >"$FAKE/board"; ok "an iPhone 6 Plus: refused" '! prov --yes && grep -q "iPhone 6 (n61) only" "$t/log"'
fresh; ok "another ECID than asked for: refused" '! prov --yes --ecid 1234 && grep -q "not 1234" "$t/log"'
fresh; before=$(disk_sum)
ok "nobody to ask: refused" '! prov && grep -q "nobody here to ask" "$t/log"'
ok "  its files were saved, nothing written" '[ -s $BACKUP_DIR/iPhone6-modem-files-$ID/unit/efs1.bin ] && [ "$(disk_sum)" = "$before" ]'
ok "erase with a wrong serial number: refused" '! box "DT=/fake/dt sh /run/prov/phone.sh erase OTHER" >"$t/log" && [ "$(disk_sum)" = "$before" ]'
echo damage >>"$BACKUP_DIR/iPhone6-modem-files-$ID/unit/efs1.bin"
ok "a damaged copy: refused" '! prov --yes && grep -q "not whole" "$t/log" && [ "$(disk_sum)" = "$before" ]'
rm -rf "$BACKUP_DIR"; mkdir "$BACKUP_DIR"
rm -rf "$t/phones"      # (the same serial number would give away that it is the same phone)
tools/phones.py add serial=OTHER ecid=99 >/dev/null; tools/phones.py claim 1 "something else" >/dev/null
echo 0000000000000bad >"$FAKE/ecid"; echo dfu >"$FAKE/mode"
ok "files of another phone: refused" '! prov --yes --ecid 0bad && grep -q "belong to phone" "$t/log" && [ "$(disk_sum)" = "$before" ]'
rm -rf "$BACKUP_DIR" "$t/phones"; mkdir "$BACKUP_DIR"

echo "--- a new phone"
fresh
ok "from iOS to the first start from flash" 'prov --yes && grep -q "^Done: iPhone 6 $SN (ECID $ID)" "$t/log"'
b=$BACKUP_DIR/iPhone6-modem-files-$ID
ok "saved files are the phone's" 'cmp -s $b/unit/efs1.bin $t/files/baseband/bbfs/efs1.bin && [ $(ls $b/unit/mav10 | wc -l) = 11 ] && [ -s $b/unit/factory/FSCl-TEST ]'
ok "modem files on /data" '[ "$(box "md5sum </data/secrets/modem/efs1.bin" | cut -c1-32)" = "$(md5 -q $b/unit/efs1.bin)" ] && box "[ -e /data/secrets/modem/from-ios ] && [ -s /data/firmware/mav10/bbticket.der ]"'
ok "nothing of another phone in the image" '! gunzip -c payload/out/apple-4k/initramfs.cpio.gz | cpio -t 2>/dev/null | grep -E "bbticket.der|sbl1.blob|tss-request"'
ok "the phone is in the list, and has its entry" 'tools/phones.py identity 1 | grep -q "$SN.*$ID" && [ "$(box "cat /data/identity.json")" = "$(tools/phones.py identity 1)" ]'
ok "partition types" '[ "$(box "/sbin/sfdisk -d /dev/asp0n1" | grep -cE "BC13C2FF|B921B045")" = 2 ]'

echo "--- again, on a phone that has it"
box 'echo mine >/data/var/keep; sync; echo changed >/data/secrets/wpa_supplicant.conf'
echo dfu >"$FAKE/mode"
ok "renewed" 'prov && grep -q "its data stays" "$t/log" && grep -q "^Done" "$t/log"'
ok "  data and Wi-Fi settings are still there" '[ "$(box "cat /data/var/keep /data/secrets/wpa_supplicant.conf" | tr "\n" " ")" = "mine changed " ]'

echo "--- broken off while formatting"
box 'umount /data; dd if=/dev/zero of=/dev/asp0n1p3 bs=4096 count=1 conv=notrunc 2>/dev/null; sync'; echo dfu >"$FAKE/mode"
ok "finished by the next run" 'prov --yes && grep -q "^Done" "$t/log" && box "[ -e /data/secrets/modem/from-ios ]"'
echo "--- another Linux on the flash"
box 'umount /data; /sbin/sfdisk -q --part-uuid $(cat /fake/loop) 3 11111111-2222-4333-8444-555555555555'; echo dfu >"$FAKE/mode"; before=$(disk_sum)
ok "refused, untouched" '! prov --yes && grep -q "something else" "$t/log" && [ "$(disk_sum)" = "$before" ]'
echo; [ $fails = 0 ] && echo "all good" || { echo "$fails failed"; exit 1; }
