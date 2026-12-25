#!/bin/sh
# The game on this Mac (MoltenVK, SDL2): build/magnetar/magnetar-mac.
# Shaders are compiled in the magnetar-dev container if spv.h is out of date.
set -eu
cd "$(dirname "$0")/../.."
B=build/magnetar
if [ ! -f $B/spv.h ] || [ -n "$(find apps/magnetar/shaders -newer $B/spv.h -name '*.*')" ]; then
    podman exec magnetar-dev apps/magnetar/shaders/build.sh
fi
M=$(brew --prefix molten-vk)
cc -O2 -g -std=gnu11 -Wall -Wno-gnu -Wno-missing-field-initializers -I$B -I$M/libexec/include -I$M/include $(sdl2-config --cflags 2>/dev/null || true) \
    apps/magnetar/src/*.c -o $B/magnetar-mac -L$M/lib -lMoltenVK $(sdl2-config --libs) -lpthread -lm
