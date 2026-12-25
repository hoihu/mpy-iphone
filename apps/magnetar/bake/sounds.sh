#!/bin/sh
# The game's sounds as files, to play it on the Mac: build/magnetar/snd/*.wav,
# made by the phone's own synthesizer (sdk/music.py) with its MicroPython.
set -eu
repo=$(cd "$(dirname "$0")/../../.." && pwd)
mpy=$repo/build/micropython
[ -x "$mpy" ] || mpy=$(git -C "$repo" worktree list | head -1 | cut -d" " -f1)/build/micropython
mkdir -p "$repo/build/magnetar/snd"
cat > "$repo/build/magnetar/snd/make.py" <<'P'
import json, sys, time, struct
sys.path.append("/app"); sys.path.append("/apps")
import music
from magnetar import sound
def wav(name, b):
    with open("/snd/%s.wav" % name, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(b)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 48000, 96000, 2, 16) + b"data" + struct.pack("<I", len(b)))
        f.write(b)
for n in json.load(open("/apps/magnetar/app.json"))["sounds"]:
    t = time.ticks_ms(); b = music.sound(sound.SOUNDS.get(n) or music.SOUNDS[n]); wav(n, b)
    print(n, len(b) // 96, "ms, made in", time.ticks_diff(time.ticks_ms(), t))
for n in sound.TRACKS:
    t = time.ticks_ms(); wav(n, music.render(sound.TRACKS[n])); print(n, time.ticks_diff(time.ticks_ms(), t))
P
podman run --rm --platform linux/arm64 -v "$repo/sdk:/app:ro" -v "$repo/apps:/apps:ro" -v "$repo/build/magnetar/snd:/snd" -v "$mpy:/mpy:ro" docker.io/library/alpine:3.22 /mpy -X heapsize=40M /snd/make.py
