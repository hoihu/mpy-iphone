#!/bin/sh
# The game for the phone (musl, arm64), in an Alpine container:
# build/pyramid/phone/ with the program, the libraries it needs and the
# Vulkan driver for the A8, which must lie in build/gpu/ (see
# sdk/gpu/driver.sh). Run as `run.sh ARGS`.
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
box=pyramid-dev-$(echo "$repo" | cksum | cut -d" " -f1)        # one for each checkout: it sees only its own
podman container exists $box || podman run -d --name $box --platform linux/arm64 \
    -v "$repo:/w" -w /w docker.io/library/alpine:3.22 sh -c \
    'apk add --no-cache build-base linux-headers glslang spirv-tools-dev vulkan-loader-dev vulkan-headers libdrm zlib zstd-libs expat && sleep infinity'
podman start $box >/dev/null
[ "${1:-}" != box ] || { echo $box; exit; }
podman exec $box sh -eu -c '
cd /w
[ -n "$(find apps/pyramid/shaders -newer build/pyramid/spv.h -name "*.*" 2>/dev/null)" ] || [ ! -f build/pyramid/spv.h ] && apps/pyramid/shaders/build.sh
o=build/pyramid/phone
mkdir -p $o/lib
gcc -O3 -mcpu=cortex-a57 -ffast-math -std=gnu11 -Wall -Wno-missing-field-initializers -Wno-format-truncation -Ibuild/pyramid apps/pyramid/src/*.c -o $o/pyramid -lvulkan -lpthread -lm
strip $o/pyramid
cp build/gpu/libvulkan_powervr_mesa.so $o/lib/
echo "{ \"file_format_version\": \"1.0.1\", \"ICD\": { \"library_path\": \"./libvulkan_powervr_mesa.so\", \"api_version\": \"1.4.0\" } }" > $o/lib/powervr_icd.json
for x in $o/pyramid $o/lib/libvulkan_powervr_mesa.so; do ldd $x | awk "/=> \\//{print \$3}"; done | sort -u | while read l; do case $l in /lib/ld-*) ;; *) cp -L $l $o/lib/ ;; esac; done
cp /lib/ld-musl-aarch64.so.1 $o/lib/
cat > $o/run.sh <<"R"
#!/bin/sh
D=$(cd "$(dirname "$0")" && pwd)
export VK_DRIVER_FILES=$D/lib/powervr_icd.json PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 MESA_SHADER_CACHE_DIR=/run/pyramid-shaders
exec "$D/lib/ld-musl-aarch64.so.1" --library-path "$D/lib" "$D/pyramid" "$@"
R
chmod 755 $o/run.sh; ls -l $o $o/lib'
