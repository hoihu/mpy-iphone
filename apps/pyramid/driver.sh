#!/bin/sh
# Build the Vulkan driver for the A8's GPU: Orchard's Mesa, whose PowerVR
# driver knows Apple's GPUs. Once is enough.
#   driver.sh         for the phone (musl): build/pyramid/driver/libvulkan_powervr_mesa.so
#   driver.sh check   for tests/a8.sh (Debian): the same with a GPU that does
#                     nothing, to try shaders on the A8's compiler without a phone,
#                     in build/pyramid/a8/
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
commit=73b2de939592cc5ed0b6a051616df2cec567cb20      # as Orchard packages it
opts="--prefix=/usr --buildtype=release -Db_ndebug=true -Dvulkan-drivers=imagination -Dgallium-drivers= -Dplatforms= -Dglx=disabled
 -Degl=disabled -Dgbm=disabled -Dgles1=disabled -Dgles2=disabled -Dopengl=false -Dllvm=enabled -Dvideo-codecs= -Dbuild-tests=false
 -Dvalgrind=disabled -Dlibunwind=disabled -Dshader-cache=enabled -Dxmlconfig=disabled -Dexpat=disabled"
fetch='
src=/cache/mesa-$COMMIT
if [ ! -d "$src" ]; then
    rm -rf "${src:?}.tmp"; git init -q "$src.tmp"
    git -C "$src.tmp" fetch -q --depth 1 https://github.com/OrchardLinux/mesa "$COMMIT"
    git -C "$src.tmp" checkout -q FETCH_HEAD
    mv "$src.tmp" "$src"
fi'
if [ "${1:-}" = check ]; then
    mkdir -p "$repo/build/pyramid/a8"
    podman run --rm --platform linux/arm64 -v mpy-pyramid-mesa:/cache -v "$repo/build/pyramid/a8:/out" -e COMMIT=$commit -e OPTS="$opts" docker.io/library/debian:trixie sh -euc '
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null
apt-get install -y -qq --no-install-recommends build-essential meson ninja-build pkg-config python3-mako python3-packaging python3-ply python3-yaml bison flex \
    libdrm-dev zlib1g-dev libexpat1-dev libzstd-dev glslang-tools clang-19 libclang-19-dev llvm-19-dev libclang-cpp19-dev libclc-19-dev libllvmspirvlib-19-dev \
    spirv-tools libelf-dev libvulkan-dev git ca-certificates >/dev/null
'"$fetch"'
[ -f /cache/check/build.ninja ] || meson setup /cache/check "$src" $OPTS -Dtools=drm-shim
ninja -C /cache/check -j4 || ninja -C /cache/check -j1
cp /cache/check/src/imagination/vulkan/libvulkan_powervr_mesa.so $(find /cache/check -name libpowervr_noop_drm_shim.so) /out/; ls -l /out'
    exit
fi
mkdir -p "$repo/build/pyramid/driver"
podman run --rm --platform linux/arm64 -v mpy-pyramid-mesa:/cache -v "$repo/build/pyramid/driver:/out" -e COMMIT=$commit -e OPTS="$opts" docker.io/library/alpine:3.22 sh -euc '
apk add --no-cache build-base meson ninja pkgconf python3 py3-mako py3-packaging py3-ply py3-yaml bison flex linux-headers libdrm-dev zlib-dev \
    expat-dev zstd-dev glslang clang llvm-dev clang-dev libclc-dev spirv-llvm-translator-dev spirv-tools-dev elfutils-dev vulkan-loader-dev vulkan-headers git >/dev/null
'"$fetch"'
[ -f /cache/phone/build.ninja ] || meson setup /cache/phone "$src" $OPTS -Dtools=
ninja -C /cache/phone -j4 || ninja -C /cache/phone -j1       # (a few files want more memory than a small VM has for four)
strip --strip-unneeded -o /out/libvulkan_powervr_mesa.so /cache/phone/src/imagination/vulkan/libvulkan_powervr_mesa.so; ls -l /out'
