#!/bin/sh
# package.sh DIR: what the package has besides its Python, for tools/app.sh
set -eu
cd "$(dirname "$0")/../.."
b=build/magnetar; out=${1:?}
[ -f build/gpu/libvulkan_powervr_mesa.so ] || sdk/gpu/driver.sh
if [ ! -f $b/magnetar.pak ] || [ ! -f $b/preview.raw ]; then
    echo "magnetar: its world is not made yet: apps/magnetar/bake.sh (Blender), or install a release: tools/app.sh install magnetar@VERSION" >&2; exit 1
fi
apps/magnetar/build-phone.sh >/dev/null
mkdir -p "$out/data"
cp -R $b/phone "$out/bin"
cp $b/magnetar.pak "$out/data/"; cp $b/preview.raw "$out/"
