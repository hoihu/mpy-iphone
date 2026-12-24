"""What grows: per species the model, its size in the world and its pictures in
the atlas. Each is photographed (path-traced, under the game's own sky and sun)
from `views` sides; the game shows the two nearest, blended."""

#        name        file              object                          scale  pic w, h   views  metres high in the picture
SPECIES = [
    ("fir_a", "fir_tree_01", "fir_tree_01_a_LOD0", 1.0, 192, 512, 8, 19.6),
    ("fir_b", "fir_tree_01", "fir_tree_01_b_LOD0", 1.0, 224, 512, 8, 14.6),
    ("fir_c", "fir_tree_01", "fir_tree_01_c_LOD0", 1.0, 224, 512, 8, 15.0),
    ("young", "fir_sapling_medium", "fir_sapling_medium_a_LOD0", 1.0, 224, 384, 8, 9.2),
    ("leafy", "tree_small_02", "tree_small_02_LOD0", 1.0, 384, 384, 8, 4.75),
    ("leafy2", "tree_small_02", "tree_small_02_LOD0", 1.0, 384, 384, 8, 4.75),
    ("olive", "island_tree_02", "island_tree_02_LOD0", 1.0, 384, 320, 8, 3.55),
    ("bush_a", "searsia_lucida", "searsia_lucida_a_LOD0", 1.0, 256, 256, 4, 2.45),
    ("bush_b", "searsia_lucida", "searsia_lucida_c_LOD0", 1.0, 256, 256, 4, 1.8),
    ("grass_a", "grass_medium_01", "clump:1", 1.0, 256, 96, 2, 0.45),
    ("grass_b", "grass_medium_01", "clump:2", 1.0, 256, 96, 2, 0.45),
]
TURN = {"leafy2": 137.0}
ATLAS = (4096, 2048)


def frames():
    """[(species index, view, x, y, w, h)]: each picture as low as it fits
    (a skyline packer in steps of 32 pixels)."""
    todo = [(i, v, s[4], s[5]) for i, s in enumerate(SPECIES) for v in range(s[6])]
    todo.sort(key=lambda t: (-t[3], -t[2], t[0], t[1]))
    step = 32
    sky = [0] * (ATLAS[0] // step)
    out = []
    for i, v, w, h in todo:
        n = w // step
        y, c = min((max(sky[c:c + n]), c) for c in range(len(sky) - n + 1))
        assert y + h <= ATLAS[1], "atlas full"
        sky[c:c + n] = [y + h] * n
        out.append((i, v, c * step, y, w, h))
    return out
