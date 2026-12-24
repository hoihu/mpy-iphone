#!/bin/sh
# Make everything the game shows, once: downloads (Poly Haven, CC0; Cinzel,
# OFL), the carved and painted walls, the flame, the models, the pictures.
# Result: build/pyramid/pyramid.pak and preview.raw. Needs Blender, uv, and a
# Mac's hieroglyph font. A few minutes on an M4 Max.
set -eu
cd "$(dirname "$0")/.."
py() { uv run -q --with numpy --with scipy --with pillow --with scikit-image --with fast-simplification python3 "$@"; }
bl() { blender -b -P "$@" >build/pyramid/blender.log 2>&1 || { tail -20 build/pyramid/blender.log; exit 1; }; }
mkdir -p build/pyramid/baked
py pyramid/bake/fetch.py
py pyramid/bake/panels.py
[ -f build/pyramid/fire/f_079.png ] || bl pyramid/bake/fire_blender.py -- build/pyramid/fire 64
bl pyramid/bake/models_blender.py
py pyramid/bake/sculpt.py
[ -f build/pyramid/baked/pic_near.png ] || bl pyramid/bake/pictures_blender.py
py pyramid/bake/pack.py
