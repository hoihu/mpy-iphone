#!/bin/sh
# Build the Vulkan driver for the A8's GPU: Orchard's Mesa, whose PowerVR
# driver knows Apple's GPUs, as one library for musl:
# build/drive/libvulkan_powervr_mesa.so. Minutes the first time; needed only
# once (build.sh takes the result).
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(dirname "$here")/build/drive
commit=73b2de939592cc5ed0b6a051616df2cec567cb20      # 27.0.0.15, as Orchard packages it
mkdir -p "$out"
podman run --rm --platform linux/arm64 -v mpy-drive-mesa:/cache -v "$out:/out" -e COMMIT=$commit docker.io/library/alpine:3.22 sh -euc '
apk add --no-cache build-base meson ninja pkgconf python3 py3-mako py3-packaging py3-ply py3-yaml bison flex linux-headers \
    libdrm-dev zlib-dev expat-dev zstd-dev glslang clang llvm-dev clang-dev libclc-dev spirv-llvm-translator-dev spirv-tools-dev \
    elfutils-dev vulkan-loader-dev vulkan-headers git >/dev/null
src=/cache/mesa-$COMMIT
if [ ! -d "$src" ]; then
    rm -rf "$src.tmp" && git init -q "$src.tmp"
    git -C "$src.tmp" fetch -q --depth 1 https://github.com/OrchardLinux/mesa "$COMMIT"
    git -C "$src.tmp" checkout -q FETCH_HEAD
    mv "$src.tmp" "$src"
fi
# LLVM only compiles the driver'"'"'s own shaders here, at build time: the library does not need it
[ -f "$src/b/build.ninja" ] || meson setup "$src/b" "$src" --prefix=/usr --buildtype=release -Db_ndebug=true -Db_lto=false \
    -Dvulkan-drivers=imagination -Dgallium-drivers= -Dplatforms= -Dglx=disabled -Degl=disabled -Dgbm=disabled \
    -Dgles1=disabled -Dgles2=disabled -Dopengl=false -Dllvm=enabled -Dvideo-codecs= -Dtools= -Dbuild-tests=false \
    -Dvalgrind=disabled -Dlibunwind=disabled -Dshader-cache=enabled -Dxmlconfig=disabled -Dexpat=disabled
ninja -C "$src/b" -j5
strip --strip-unneeded -o /out/libvulkan_powervr_mesa.so "$src/b/src/imagination/vulkan/libvulkan_powervr_mesa.so"
ls -l /out/libvulkan_powervr_mesa.so'
