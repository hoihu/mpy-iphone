#!/bin/sh
# GLSL to SPIR-V, as C arrays: build/magnetar/spv.h. Needs glslangValidator.
# Some shaders come in several kinds: for none, one or two moving lights,
# and the last pass with and without waves.
set -eu
cd "$(dirname "$0")"
out=../../../build/magnetar; mkdir -p $out; : > $out/spv.h.new
one() {     # one FILE NAME [-D...]
    f=$1; v=$2; shift 2
    glslangValidator -V --quiet "$@" --vn spv_$v $f -o /tmp/$v.h || exit 1
    cat /tmp/$v.h >> $out/spv.h.new
}
for s in *.vert *.frag; do
    n=$(echo $s | tr . _)
    case $s in
    world.frag|prop.frag) for k in 0 1 2; do one $s $n$k -DNL=$k; done ;;
    post.frag) one $s $n; one $s ${n}_w -DWAVES ;;
    *) one $s $n ;;
    esac
done
mv $out/spv.h.new $out/spv.h
