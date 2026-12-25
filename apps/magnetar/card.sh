#!/bin/sh
# The picture on the arcade's card, drawn by the game itself: build/magnetar/preview.raw
set -eu
repo=$(cd "$(dirname "$0")/../.." && pwd)
[ -x "$repo/build/magnetar/magnetar-mac" ] || "$repo/apps/magnetar/build-mac.sh"
"$repo/apps/magnetar/shots.sh" card -s 7 -n 2 -at -3,-59.5 -yaw 14 -noui -foes 1,2,0 -held 8 -time .9
cd "$repo/build/magnetar"
uv run -q --with numpy --with pillow python3 - <<'P'
import numpy as np
from PIL import Image
a = np.asarray(Image.open("card.png").convert("RGB").resize((800, 450), Image.LANCZOS).crop((90, 82, 790, 382)))
np.dstack([a[..., ::-1], np.zeros(a.shape[:2], np.uint8)]).astype(np.uint8).tofile("preview.raw")
Image.fromarray(a).save("preview.png")
P
