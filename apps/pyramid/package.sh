#!/bin/sh
# package.sh DIR: what the package has besides its Python, for tools/app.sh
set -eu
cd "$(dirname "$0")/../.."
b=build/pyramid; out=${1:?}
[ -f build/gpu/libvulkan_powervr_mesa.so ] || sdk/gpu/driver.sh
if [ ! -f $b/pyramid.pak ] || [ ! -f $b/preview.raw ] || [ ! -f $b/more.pak ]; then
    echo "pyramid: its world is not made yet: apps/pyramid/bake.sh (Blender), or install a release: tools/app.sh install pyramid@VERSION" >&2; exit 1
fi
apps/pyramid/build-phone.sh >/dev/null
mkdir -p "$out/data"
cp -R $b/phone "$out/bin"
cp $b/pyramid.pak $b/more.pak "$out/data/"; cp $b/preview.raw "$out/"
