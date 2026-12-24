#!/bin/sh
# GLSL to SPIR-V, as C arrays: build/pyramid/spv.h. Needs glslangValidator.
set -eu
cd "$(dirname "$0")"
out=../../../build/pyramid; mkdir -p $out; : > $out/spv.h.new
for s in *.vert *.frag; do
    n=spv_$(echo $s | tr . _)
    glslangValidator -V --quiet --vn $n $s -o /tmp/$n.h || exit 1
    cat /tmp/$n.h >> $out/spv.h.new
done
mv $out/spv.h.new $out/spv.h
