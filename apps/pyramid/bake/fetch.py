#!/usr/bin/env python3
"""Fetch the scanned materials and models (Poly Haven, CC0) and the title
font (Cinzel, OFL) into build/pyramid/assets."""
import json, os, sys, urllib.request

OUT = os.path.join(os.path.dirname(__file__), "../../../build/pyramid/assets")
UA = {"User-Agent": "asset-fetch/1.0"}
TEX = {  # name: resolution
    "sandstone_cracks": "2k", "sandstone_blocks_04": "2k", "worn_rock_natural_01": "2k", "dense_sand": "2k",
    "sandstone_blocks_08": "2k", "seaworn_sandstone_brick": "2k", "large_sandstone_blocks_01": "2k", "marble_01": "2k",
    "red_sandstone_pavement": "2k", "painted_plaster_wall": "2k", "worn_plaster_wall": "2k", "granite_tile_03": "2k",
    "floor_tiles_06": "2k", "rock_tile_floor": "2k", "red_sandstone_tiles": "2k", "mud_cracked_dry_03": "2k",
}
MAPS = {"Diffuse": "diff", "nor_gl": "nor", "Rough": "rough", "Displacement": "disp", "AO": "ao"}
MODELS = ["concrete_cat_statue", "lion_head", "brass_vase_01", "brass_vase_03", 
          "planter_pot_clay", "treasure_chest", "boulder_01", "brass_pot_02", "sand_rocks_small_01"]
HDRI = ["goegap", "kloofendal_48d_partly_cloudy_puresky"]
FONT = "https://raw.githubusercontent.com/google/fonts/main/ofl/cinzel/Cinzel%5Bwght%5D.ttf"


def get(url, path):
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA)) as r, open(path + ".part", "wb") as f:
        f.write(r.read())
    os.rename(path + ".part", path)
    print(path.split("assets/")[-1], os.path.getsize(path) // 1024, "KB", flush=True)


def files(a):
    return json.load(urllib.request.urlopen(urllib.request.Request("https://api.polyhaven.com/files/" + a, headers=UA)))


for a, res in TEX.items():
    f = files(a)
    for m, short in MAPS.items():
        if m in f and res in f[m]:
            fmt = "png" if m == "Displacement" and "png" in f[m][res] else "jpg"
            get(f[m][res][fmt]["url"], "%s/tex/%s_%s.%s" % (OUT, a, short, fmt))
for a in MODELS:
    g = files(a)["gltf"]["1k"]["gltf"]
    get(g["url"], "%s/models/%s/%s.gltf" % (OUT, a, a))
    for rel, inc in g["include"].items():
        get(inc["url"], "%s/models/%s/%s" % (OUT, a, rel))
for a in HDRI:
    get(files(a)["hdri"]["4k"]["hdr"]["url"], "%s/hdri/%s.hdr" % (OUT, a))
get(FONT, OUT + "/Cinzel.ttf")
