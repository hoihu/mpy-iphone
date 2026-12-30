#!/bin/sh
# package.sh DIR: what the package has besides its Python, for tools/app.sh
set -eu
cp "$(dirname "$0")/words.bin" "${1:?}/"
