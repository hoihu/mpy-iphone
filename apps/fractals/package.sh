#!/bin/sh
# package.sh DIR: what the package has besides its Python, for tools/app.sh
set -eu
cd "$(dirname "$0")/../.."
apps/fractals/build.sh >/dev/null
mkdir -p "${1:?}/bin"
cp build/fractals/fractal "$1/bin/"
