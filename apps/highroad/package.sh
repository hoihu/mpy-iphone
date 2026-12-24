#!/bin/sh
# package.sh DIR: what the package has besides its Python, for tools/app.sh
set -eu
cd "$(dirname "$0")/../.."
b=build/highroad; out=${1:?}
[ -f build/gpu/libvulkan_powervr_mesa.so ] || sdk/gpu/driver.sh
if [ ! -f $b/drive.pak ]; then
    echo "highroad: its world is not made yet: apps/highroad/bake.sh (Blender), or install a release: tools/app.sh install highroad@VERSION" >&2; exit 1
fi
apps/highroad/build.sh >/dev/null
[ -f $b/card.raw ] || apps/highroad/card.sh
mkdir -p "$out/data"
cp -R $b/engine "$out/bin"
cp $b/drive.pak "$out/data/"; cp $b/card.raw "$out/"
