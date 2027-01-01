#!/bin/sh
# Make everything the game shows, once: downloads (Poly Haven, CC0; Cinzel,
# OFL), the carved and painted walls, the flame, the models, the pictures.
# Result: build/pyramid/pyramid.pak, more.pak and preview.raw. Needs Blender, uv, and a
# Mac's hieroglyph font. A few minutes on an M4 Max.
set -eu
cd "$(dirname "$0")/../.."
py() { uv run -q --with numpy --with scipy --with pillow --with scikit-image --with fast-simplification --with xatlas python3 "$@"; }
bl() { blender -b -P "$@" >build/pyramid/blender.log 2>&1 || { tail -20 build/pyramid/blender.log; exit 1; }; }
mkdir -p build/pyramid/baked
py apps/pyramid/bake/fetch.py
py apps/pyramid/bake/panels.py
[ -f build/pyramid/fire/f_079.png ] || bl apps/pyramid/bake/fire_blender.py -- build/pyramid/fire 64
bl apps/pyramid/bake/models_blender.py
py apps/pyramid/bake/sculpt.py
[ -f build/pyramid/baked/pic_near.png ] || bl apps/pyramid/bake/pictures_blender.py
py apps/pyramid/bake/pack.py
py apps/pyramid/bake/more.py                   # the cat and other small things: seconds, and a pack of their own
