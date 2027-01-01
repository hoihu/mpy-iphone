#!/bin/sh
# The game on this Mac (MoltenVK, SDL2): build/pyramid/pyramid-mac.
# Shaders are compiled in the pyramid-dev container if spv.h is out of date.
set -eu
cd "$(dirname "$0")/../.."
B=build/pyramid
if [ ! -f $B/spv.h ] || [ -n "$(find apps/pyramid/shaders -newer $B/spv.h -name '*.*')" ]; then
    podman exec -w /w "$(apps/pyramid/build-phone.sh box | tail -1)" apps/pyramid/shaders/build.sh
fi
M=$(brew --prefix molten-vk)
cc -O2 -g -std=gnu11 -Wall -Wno-gnu -Wno-missing-field-initializers -I$B -I$M/libexec/include -I$M/include $(sdl2-config --cflags 2>/dev/null || true) \
    apps/pyramid/src/*.c -o $B/pyramid-mac -L$M/lib -lMoltenVK $(sdl2-config --libs) -lpthread -lm
