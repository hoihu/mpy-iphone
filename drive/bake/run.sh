#!/bin/sh
# run.sh STEP.py...: a bake step with its Python libraries (uv fetches them)
set -eu
cd "$(dirname "$0")"
for s in "$@"; do
    echo "== $s"
    uv run -q --no-project --python 3.13 --with numpy,scipy,numba,pillow,opencv-python-headless,OpenEXR,zstandard python "$s"
done
