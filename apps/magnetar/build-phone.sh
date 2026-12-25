#!/bin/sh
# The game for the phone (musl, arm64), in an Alpine container:
# build/magnetar/phone/ with the program, the libraries it needs and the
# Vulkan driver for the A8, which must lie in build/gpu/ (see
# sdk/gpu/driver.sh). Run as `run.sh ARGS`.
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
podman container exists magnetar-dev || podman run -d --name magnetar-dev --platform linux/arm64 \
    -v "$repo:/w" -w /w docker.io/library/alpine:3.22 sh -c \
    'apk add --no-cache build-base linux-headers glslang spirv-tools-dev vulkan-loader-dev vulkan-headers libdrm zlib zstd-libs expat && sleep infinity'
podman start magnetar-dev >/dev/null
podman exec magnetar-dev sh -eu -c '
cd /w
[ -n "$(find apps/magnetar/shaders -newer build/magnetar/spv.h -name "*.*" 2>/dev/null)" ] || [ ! -f build/magnetar/spv.h ] && apps/magnetar/shaders/build.sh
o=build/magnetar/phone
mkdir -p $o/lib
gcc -O3 -mcpu=cortex-a57 -ffast-math -std=gnu11 -Wall -Wno-missing-field-initializers -Wno-format-truncation -Ibuild/magnetar apps/magnetar/src/*.c -o $o/magnetar -lvulkan -lpthread -lm
strip $o/magnetar
cp build/gpu/libvulkan_powervr_mesa.so $o/lib/
echo "{ \"file_format_version\": \"1.0.1\", \"ICD\": { \"library_path\": \"./libvulkan_powervr_mesa.so\", \"api_version\": \"1.4.0\" } }" > $o/lib/powervr_icd.json
for x in $o/magnetar $o/lib/libvulkan_powervr_mesa.so; do ldd $x | awk "/=> \\//{print \$3}"; done | sort -u | while read l; do case $l in /lib/ld-*) ;; *) cp -L $l $o/lib/ ;; esac; done
cp /lib/ld-musl-aarch64.so.1 $o/lib/
cat > $o/run.sh <<"R"
#!/bin/sh
D=$(cd "$(dirname "$0")" && pwd)
export VK_DRIVER_FILES=$D/lib/powervr_icd.json PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 MESA_SHADER_CACHE_DIR=/run/magnetar-shaders
exec "$D/lib/ld-musl-aarch64.so.1" --library-path "$D/lib" "$D/magnetar" "$@"
R
chmod 755 $o/run.sh; ls -l $o $o/lib'
