#!/bin/sh
# Pictures without a phone: dev-shots.sh NAME [args of pyramid-mac] -> build/pyramid/NAME.png
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
cd "$repo/build/pyramid"
n=$1; shift
./pyramid-mac -pak pyramid.pak -shot shot.ppm "$@"
python3 "$repo/tools/ppm2png.py" shot.ppm "$n.png"
