#!/bin/sh
# Pictures without a phone: shots.sh NAME [args of magnetar-mac] -> build/magnetar/NAME.png
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
cd "$repo/build/magnetar"
n=$1; shift
./magnetar-mac -pak magnetar.pak -shot shot.ppm "$@"
python3 "$repo/tools/ppm2png.py" shot.ppm "$n.png"
