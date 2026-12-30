#!/bin/bash
# Build our kernel (Orchard's source at the commit tools/kernel.sh names, plus
# kernel/patches) in about three minutes: inside the container's own disk,
# where Orchard's build works through the Mac's and takes over an hour. The
# result is the same. It goes to build/kernel, in the layout `orchard build
# --kernel-dir` takes, and is reused until the patches change.
# KERNEL_JOBS limits the compilers at work, for a small podman machine.
# Prints the directory. Leaves the checkout in build/linux as it is.
set -euo pipefail
. "$(dirname "$0")/env.sh"
out=$repo/build/kernel
box=localhost/orchard-hardware-kernel-toolchain:bookworm
base=$(sed -n 's/^base=//p' "$repo/tools/kernel.sh")
[ -n "$base" ] || { echo "kernel-build: no base commit in tools/kernel.sh" >&2; exit 1; }
key=$( (echo "$base"; cat "$repo"/kernel/patches/*.patch) | shasum -a 256 | cut -d' ' -f1)
if [ "$(cat "$out/key" 2>/dev/null)" = "$key" ]; then echo "$out"; exit; fi

git -C "$KERNEL_DIR" cat-file -e "$base^{commit}" 2>/dev/null || {
    echo "kernel-build: fetching Orchard's kernel source" >&2
    [ -d "$KERNEL_DIR/.git" ] || git init -q "$KERNEL_DIR"
    git -C "$KERNEL_DIR" fetch -q --depth 1 https://github.com/OrchardLinux/linux.git "$base"
}
podman image exists "$box" || {
    f=$(ls -t "${ORCHARD_CACHE:-$HOME/Library/Caches/orchard}"/recipes/*/kernel/Containerfile 2>/dev/null | head -1)
    [ -n "$f" ] || { echo "kernel-build: no Orchard recipes here yet; run tools/build.sh once" >&2; exit 1; }
    echo "kernel-build: making the compiler's container" >&2
    podman build -q -t "$box" -f "$f" "$(dirname "$f")" >&2
}
t=$(mktemp -d "$repo/build/kernel-work.XXXXXX")
trap 'rm -rf "${t:?}"' EXIT
# The patches go on in an index of its own: no checkout, so nothing in
# build/linux changes, and file names that differ only by case stay apart.
export GIT_INDEX_FILE=$t/index
git -C "$KERNEL_DIR" read-tree "$base"
for p in "$repo"/kernel/patches/*.patch; do git -C "$KERNEL_DIR" apply --cached --whitespace=nowarn "$p"; done
git -C "$KERNEL_DIR" archive "$(git -C "$KERNEL_DIR" write-tree)" | gzip -1 >"$t/src.tgz"
unset GIT_INDEX_FILE
echo "kernel-build: compiling (about 3 minutes, log: build/kernel-build.log)" >&2
podman run --rm -e KERNEL_JOBS -v "$t:/k" "$box" bash -euc '
mkdir -p /b/src /b/o /b/stage; tar xzf /k/src.tgz -C /b/src
export KBUILD_BUILD_USER=orchard KBUILD_BUILD_HOST=builder KBUILD_BUILD_VERSION=1 KBUILD_BUILD_TIMESTAMP="2026-10-22T00:00:00Z"
m="make -C /b/src O=/b/o LLVM=-19 ARCH=arm64 LOCALVERSION=-orchard-apple-4k DTC_FLAGS=-@"
$m orchard_apple4k_defconfig
$m -j"${KERNEL_JOBS:-$(nproc)}" Image.gz modules dtbs
$m INSTALL_MOD_PATH=/b/stage INSTALL_MOD_STRIP=1 modules_install
rm -f /b/stage/lib/modules/*/build /b/stage/lib/modules/*/source
# The boot image carries the tree of every device of the family. Only ours needs
# its labels (__symbols__, for overlays): without them the others are smaller.
d=/b/o/arch/arm64/boot/dts/apple; mv $d/t7000-n61.dtb /b/n61.dtb; rm $d/*.dtb
make -C /b/src O=/b/o LLVM=-19 ARCH=arm64 LOCALVERSION=-orchard-apple-4k dtbs
mv /b/n61.dtb $d/t7000-n61.dtb
mkdir -p /k/out/dtbs; cp /b/o/arch/arm64/boot/Image.gz /b/o/include/config/kernel.release /k/out/
cp /b/o/arch/arm64/boot/dts/apple/*.dtb /k/out/dtbs/; cp /k/out/dtbs/t7000-n61.dtb /k/out/n61.dtb
cp -r /b/stage/lib /k/out/lib' >"$repo/build/kernel-build.log" 2>&1 || {
    tail -15 "$repo/build/kernel-build.log" >&2; exit 1; }
echo "$key" >"$t/out/key"
rm -rf "${out:?}"; mv "$t/out" "$out"
echo "$out"
