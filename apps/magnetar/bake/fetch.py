#!/usr/bin/env python3
"""Fetch the scanned metals (Poly Haven, CC0) and the letters (Rajdhani, OFL)
into build/magnetar/assets."""
import json, os, urllib.request

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../build/magnetar/assets")
UA = {"User-Agent": "asset-fetch/1.0"}
TEX = ["metal_plate", "metal_plate_02", "blue_metal_plate", "rusty_metal_02", "green_metal_rust", "painted_metal_shutter", "metal_grate_rusty", "garage_floor"]
MAPS = {"Diffuse": "diff", "nor_gl": "nor", "Rough": "rough", "Displacement": "disp", "Metal": "metal"}
FONTS = {"Rajdhani-Bold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/rajdhani/Rajdhani-Bold.ttf",
         "Rajdhani-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/rajdhani/Rajdhani-SemiBold.ttf"}


def get(url, path):
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA)) as r, open(path + ".part", "wb") as f:
        f.write(r.read())
    os.rename(path + ".part", path)
    print(os.path.basename(path), os.path.getsize(path) // 1024, "KB", flush=True)


for a in TEX:
    f = json.load(urllib.request.urlopen(urllib.request.Request("https://api.polyhaven.com/files/" + a, headers=UA)))
    for m, short in MAPS.items():
        if m in f and "1k" in f[m]:
            get(f[m]["1k"]["jpg"]["url"], "%s/tex/%s_%s.jpg" % (OUT, a, short))
for n, u in FONTS.items():
    get(u, OUT + "/" + n)
