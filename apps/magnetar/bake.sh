#!/bin/sh
# Make everything the game shows, once: scans of metal (Poly Haven, CC0) and
# letters (Rajdhani, OFL), the surfaces, two explosions, the machines, and the
# station's light. Result: build/magnetar/magnetar.pak and preview.raw. Needs
# Blender and uv; about half an hour on an M4 Max, most of it the light.
#   bake.sh          what is missing, and the pack
#   bake.sh light    the light too, after a change to station.py or sheets.py
set -eu
cd "$(dirname "$0")/../.."
b=build/magnetar; s=apps/magnetar/bake
py() { uv run -q --with numpy --with scipy --with pillow python3 "$@"; }
bl() { log=$b/$1.log; shift; blender -b -P "$@" >"$log" 2>&1 && ! grep -q Traceback "$log" || { tail -20 "$log"; exit 1; }; }
mkdir -p $b/baked
python3 $s/fetch.py
py $s/sheets.py
[ -f $b/boom1/b_63.png ] || bl boom1 $s/boom_blender.py -- $b/boom1 5 104
[ -f $b/boom2/b_63.png ] || bl boom2 $s/boom_blender.py -- $b/boom2 23 104
bl robots $s/robots_blender.py
if [ "${1:-}" = light ] || [ ! -f $b/baked/light_reactor.npz ]; then bl light $s/light_blender.py -- -s 900; fi
py $s/pack.py
apps/magnetar/card.sh
