#!/bin/bash
# What does a frame cost the phone's GPU? Draws three halls with parts left out,
# into no screen: bench.sh [args of the game, e.g. -scale .8]. The package must be
# on the phone; the program tried is this one, not the package's.
set -euo pipefail
cd "$(dirname "$0")/../../.."; . tools/env.sh; repo=$PWD
args="${*:--bench -turn 1 -scale .8}"
apps/magnetar/build-phone.sh 2>&1 | grep -iE "error" || true
phone_push build/magnetar/phone/magnetar /run/magnetar.test
MPY_TIMEOUT=240 phone_run "cd /data/apps/magnetar; D=\$PWD/bin; chmod 755 /run/magnetar.test
export VK_DRIVER_FILES=\$D/lib/powervr_icd.json PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 MESA_SHADER_CACHE_DIR=/run/magnetar-shaders
echo 61 > /sys/module/powervr/parameters/a8_pm_blocks; echo 1 > /sys/module/powervr/parameters/a8_joint
timeout 200 \$D/lib/ld-musl-aarch64.so.1 --library-path \$D/lib /run/magnetar.test -pak data/magnetar.pak $args 2>&1 | grep -vE 'MESA|WARNING'; rm -f /run/magnetar.test"
