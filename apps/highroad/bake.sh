#!/bin/sh
# bake.sh: make the racer's world from scratch: build/highroad/drive.pak. Needs
# uv, Blender (path tracing on the GPU helps) and about 700 MB of downloads,
# which are kept. Some ten minutes, most of it for the trees.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=$(cd "$here/../.." && pwd)/build/highroad
cd "$here/bake"
python3 fetch.py get "$out/assets"
./run.sh sky.py land.py
blender -b -P foliage_blender.py | grep -E "^DONE|Error"
blender -b -P car_blender.py | grep -E "^WROTE|Error"
blender -b -P cabrio_blender.py | grep -E "^WROTE|Error"
blender -b -P vehicles_blender.py | grep -E "^BUILT|Error"
./run.sh plants.py roadside.py light.py ground.py pack.py
