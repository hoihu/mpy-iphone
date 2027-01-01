#!/bin/sh
# Is the A8's shader compiler content with the game's shaders? Runs the game
# with the real driver and a GPU that does nothing (made by `driver.sh check`).
# A shader it refuses ends the run with "G5P refuses: ..." and the reason.
#   a8.sh [args of the game, e.g. -n 3 -s 8]
set -eu
repo=$(cd "$(dirname "$0")/../../.." && pwd)
box=pyramid-a8-$(echo "$repo" | cksum | cut -d" " -f1)       # one for each checkout
podman container exists $box || {
    podman run -d --name $box --platform linux/arm64 -v "$repo:/w:ro" -w /w docker.io/library/debian:trixie sleep infinity >/dev/null
    podman exec $box sh -c 'export DEBIAN_FRONTEND=noninteractive; apt-get update -qq >/dev/null; apt-get install -y -qq --no-install-recommends build-essential libvulkan-dev libdrm2 libzstd1 zlib1g >/dev/null 2>&1'
}
podman start $box >/dev/null
podman exec $box sh -euc '
gcc -O2 -DDRY -std=gnu11 -Ibuild/pyramid apps/pyramid/src/*.c -o /tmp/pyramid -lvulkan -lpthread -lm 2>&1 | grep -i error || true
a=/w/build/gpu/a8
echo "{ \"file_format_version\": \"1.0.1\", \"ICD\": { \"library_path\": \"$a/libvulkan_powervr_mesa.so\", \"api_version\": \"1.4.0\" } }" > /tmp/a8.json
VK_DRIVER_FILES=/tmp/a8.json PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 MESA_SHADER_CACHE_DISABLE=true PVR_A8_STRICT=1 PVR_SHIM_DEVICE_BVNC=3.10.4.5 \
    LD_PRELOAD=$a/libpowervr_noop_drm_shim.so /tmp/pyramid -pak /w/build/pyramid/pyramid.pak -turn 1 -shot /tmp/a8.ppm "$@"' sh "$@"
