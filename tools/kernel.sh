#!/bin/sh
# Prepare build/linux: Orchard's kernel source at the commit kernel/README.md
# names plus kernel/patches.
set -eu
. "$(dirname "$0")/env.sh"
base=ce692f892d822aabec43c700fb1f0bcb65619eb1
if [ ! -e "$KERNEL_DIR/.git" ]; then
    git init -q "$KERNEL_DIR"
    git -C "$KERNEL_DIR" remote add orchard https://github.com/OrchardLinux/linux.git
fi
git -C "$KERNEL_DIR" fetch -q --depth 1 orchard "$base"
git -C "$KERNEL_DIR" checkout -q -B mpy-n61-cellular "$base"
git -C "$KERNEL_DIR" -c user.name=mpy -c user.email=mpy@localhost am -q "$repo"/kernel/patches/*.patch
git -C "$KERNEL_DIR" log --oneline -1
