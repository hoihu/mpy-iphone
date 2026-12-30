#!/bin/sh
# Build the racer's engine (src/, shaders/) for the phone: build/highroad/engine,
# a directory with the program, Mesa's Vulkan driver for the A8's GPU (made
# by sdk/gpu/driver.sh) and the libraries both need, musl's loader included, so that
# nothing has to be installed. The same program runs on a computer's
# software Vulkan (shots.sh).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/highroad
mkdir -p "$out" "$out/../gpu"
podman build -q -t drive-build - >/dev/null <<'EOT'
FROM docker.io/library/alpine:3.22
RUN apk add --no-cache build-base linux-headers glslang vulkan-loader-dev vulkan-headers zstd-dev mesa-vulkan-swrast libdrm zlib spirv-tools-dev
EOT
podman run --rm --platform linux/arm64 -v "$here:/drive:ro" -v "$out:/out" -v "$out/../gpu:/gpu:ro" drive-build sh -euc '
t=$(mktemp -d)
for s in /drive/shaders/*.vert /drive/shaders/*.frag; do
    b=$(basename "$s")
    glslangValidator -V --target-env vulkan1.0 -I/drive/shaders --vn "$(echo "$b" | tr . _)" -o "$t/$b.h" "$s" >"$t/log" || { cat "$t/log"; exit 1; }
    echo "#include \"$b.h\"" >>"$t/shaders.h"
done
E=/out/engine
mkdir -p $E/lib
cc -O3 -ffast-math -fno-finite-math-only -march=armv8-a -mtune=cortex-a57 -Wall -Wextra -Wno-missing-field-initializers -Wno-unused-parameter -I"$t" \
    /drive/src/main.c /drive/src/sound.c /drive/src/scene.c /drive/src/crew.c /drive/src/gpu.c /drive/src/car.c /drive/src/world.c -o $E/drive -lvulkan -lzstd -lm
strip $E/drive
# the same with a wide picture, for the menu (card.sh)
cc -O2 -ffast-math -fno-finite-math-only -DOUT_W=2000 -DOUT_H=400 -DCARD -w -I"$t" /drive/src/main.c /drive/src/sound.c /drive/src/scene.c /drive/src/crew.c /drive/src/gpu.c /drive/src/car.c /drive/src/world.c \
    -o /out/drive-card -lvulkan -lzstd -lm
[ -f /gpu/libvulkan_powervr_mesa.so ] && cp /gpu/libvulkan_powervr_mesa.so $E/lib/
for x in $E/drive $E/lib/libvulkan_powervr_mesa.so; do
    [ -f "$x" ] && ldd "$x" | awk "/=> \//{print \$3}"
done | sort -u | while read -r l; do cp -nL "$l" $E/lib/ 2>/dev/null || true; done
cp /lib/ld-musl-aarch64.so.1 $E/lib/
echo "{\"file_format_version\": \"1.0.1\", \"ICD\": {\"library_path\": \"./libvulkan_powervr_mesa.so\", \"api_version\": \"1.2.0\"}}" >$E/lib/powervr.json
'
cat > "$out/engine/run" <<'EOT'
#!/bin/sh
# run ARGS...: the engine on the phone's GPU
D=$(cd "$(dirname "$0")" && pwd)
export VK_DRIVER_FILES=$D/lib/powervr.json PVR_I_WANT_A_BROKEN_VULKAN_DRIVER=1 MESA_LOG_LEVEL=error
exec "$D/lib/ld-musl-aarch64.so.1" --library-path "$D/lib" "$D/drive" "$@"
EOT
chmod 755 "$out/engine/run"
