#!/bin/sh
# Build the latest mpy-iphone kernel + initramfs and install them onto the
# phone's FAT32 boot partition (/dev/asp0n1p2) as the default Boot Loader Spec
# entry, so `tools/launch.sh` can cold-boot straight from internal flash.
set -eu
. "$(dirname "$0")/env.sh"
claim_phone "tools/install-boot.sh"

"$repo/tools/build.sh" >/dev/null
out="$repo/payload/out/apple-4k"
kernel=$(sed -n 's/^kernel = "\(.*\)"/\1/p' "$out/run.toml")
dtb="${kernel%/Image.gz}/dtbs/t7000-n61.dtb"
initrd="$out/initramfs.cpio.gz"

for f in "$kernel" "$dtb" "$initrd"; do
    [ -f "$f" ] || { echo "missing build artifact: $f" >&2; exit 1; }
done

echo "staging boot bundle (kernel + initrd + dtb)..."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/mpy-iphone" "$tmp/loader/entries"
cp "$kernel" "$tmp/mpy-iphone/linux"
cp "$initrd" "$tmp/mpy-iphone/initrd"
# Append Orchard's cached n61 peripheral firmware (Wi-Fi, touch, BT, GPU) as a
# second cpio archive so the kernel unpacks /lib/firmware before /init runs.
fw_cache="${ORCHARD_CACHE:-$HOME/Library/Caches/orchard}/firmware/n61"
if [ -d "$fw_cache/lib/firmware" ]; then
    (cd "$fw_cache" && find lib -print | cpio -o -H newc --quiet | gzip -1) >> "$tmp/mpy-iphone/initrd"
fi
cp "$dtb" "$tmp/mpy-iphone/t7000-n61.dtb"
cat > "$tmp/loader/loader.conf" <<'EOF'
default mpy-iphone
EOF
cat > "$tmp/loader/entries/mpy-iphone.conf" <<'EOF'
title mpy-iphone
version 7.4.0-orchard-apple-4k
sort-key mpy-iphone
linux /mpy-iphone/linux
initrd /mpy-iphone/initrd
devicetree /mpy-iphone/t7000-n61.dtb
options root=PARTUUID=425a9f13-d07e-4b9b-ad7a-c06e7dca985f rdinit=/init fbcon=map:9 vt.global_cursor_default=0 quiet
architecture aa64
EOF

tar -C "$tmp" -cf "$tmp/loader.tar" loader
echo "pushing kernel, initrd, dtb and loader config to phone..."
phone_push "$tmp/mpy-iphone/linux" /run/boot-linux
phone_push "$tmp/mpy-iphone/initrd" /run/boot-initrd
phone_push "$tmp/mpy-iphone/t7000-n61.dtb" /run/boot-dtb
phone_push "$tmp/loader.tar" /run/boot-loader.tar
phone_run 'set -e; mkdir -p /tmp/p2; blockdev --setrw /dev/asp0n1 2>/dev/null || true; blockdev --setrw /dev/asp0n1p2 2>/dev/null || true; mount -t vfat -o rw /dev/asp0n1p2 /tmp/p2; mkdir -p /tmp/p2/mpy-iphone; mv /run/boot-linux /tmp/p2/mpy-iphone/linux; mv /run/boot-initrd /tmp/p2/mpy-iphone/initrd; mv /run/boot-dtb /tmp/p2/mpy-iphone/t7000-n61.dtb; tar -xf /run/boot-loader.tar -C /tmp/p2; rm -f /run/boot-loader.tar; sync; ls -lh /tmp/p2/mpy-iphone /tmp/p2/loader/entries; umount /tmp/p2; rmdir /tmp/p2; blockdev --setro /dev/asp0n1p2 2>/dev/null || true'
echo "flash boot entry installed on /dev/asp0n1p2; cold-boot with: tools/launch.sh"
