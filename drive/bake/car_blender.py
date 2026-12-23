"""blender -b -P car_blender.py: the car, made light enough to draw. Every part
is reduced to the triangles that show, given one of the game's materials, and
its ambient occlusion baked into the vertices. Writes car.npz and wheel.npz
(position, normal, occlusion, material; metres, x to the right, y forward, z
up, origin on the ground between the axles) and the car's soft shadow."""
import math
import os
import sys

import bmesh
import bpy
import mathutils
from mathutils.bvhtree import BVHTree
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import carlib
WORK = os.path.join(os.path.dirname(os.path.dirname(HERE)), "build", "drive")
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=os.path.join(WORK, "assets", "car", "CarConcept.glb"))

# materials of the game: 0 paint, 1 black trim, 2 glass, 3 tyre, 4 rim, 5 headlight, 6 tail light, 7 signal,
# 8 dark inside, 9 second paint (carbon), 10 brake disc
RULE = [("Paint 1", 0), ("Paint 2", 9), ("Glass", 2), ("Tire", 3), ("Rim", 4), ("Headlight", 5), ("Brakelight", 6),
        ("Signal", 7), ("Mirror", 2), ("Disc", 10), ("Brake", 10), ("Interior", 8), ("Dash", 8), ("Floormat", 8),
        ("Panel", 1), ("Mechanical", 1), ("Hardware", 1), ("License", 1)]
SKIP = ("Interior", "Pedal", "Engine", "Wiper", "HoodInterior", "Axles", "Floor", "BrakePad", "Seat")


def kind(name):
    for k, v in RULE:
        if k in name:
            return v
    return 1


KEEP = ("InteriorMid", "InteriorRearPanels", "InteriorRearHatch", "InteriorDoorL01", "InteriorDoorR01")
# triangles left of each part (the back of the car is what the player looks at)
BUDGET = {"BodyHoodTopgrill": 160, "BodyHoodUnder": 90, "BodyWindshieldGasket": 160, "WindowGasket": 90, "BodyRearPanelsColor1": 1900, "BodyPanelsColor2": 1300, "BodyHood": 900, "BodyPillars": 800,
          "BodyDoorLColor1": 460, "BodyDoorRColor1": 460, "BodyDoorLColor2": 260, "BodyDoorRColor2": 260,
          "BodyTaillightsPanels": 420, "BodyRearwindow": 420, "BodyWindshield": 320, "BodyRoofPanel": 220,
          "BodyWindowsRearSides": 160, "InteriorMid": 260, "InteriorRearPanels": 420,
          "InteriorRearHatch": 220, "BodyUnderside": 420, "Mirror": 90, "Rim": 420, "Mesh_9": 300, "Disc": 60}
AXLE = -0.0875       # y half way between the axles, the car facing -y


def place(p):
    """From Blender's car (nose to -y) to the game's (nose to +y)."""
    return np.array([-p[0], -(p[1] - AXLE), p[2]])


SHARE = 1.0          # of the budget: less for the cars far away


carlib.kind, carlib.place = kind, place
carlib.turn = lambda n: np.array([-n[0], -n[1], n[2]])
from carlib import ao, reduce, write


def budget(o):
    for k, v in BUDGET.items():
        if k in o.name:
            return max(8, int(v * SHARE))
    return max(8, int(max(60, min(400, len(o.data.polygons) // 4)) * SHARE))


meshes = [o for o in bpy.data.objects if o.type == "MESH"]
body, wheels = [], {}
for o in meshes:
    if any(w in o.name for w in SKIP) and o.name not in KEEP:
        continue
    root = o
    while root.parent and not root.name.startswith("Wheel"):
        root = root.parent
    if root.name.startswith("Wheel") and "Windshield" not in o.name:
        name = next((w for w in ("WheelRearL", "WheelRearR", "WheelFrontL", "WheelFrontR")
                     if o.name.startswith(w) or (o.parent and o.parent.name == w)), None)
        if name and name.startswith("WheelRear"):
            wheels.setdefault(name, []).extend(reduce(o, budget(o)))
        continue
    t = reduce(o, budget(o))
    print("REDUCED", o.name, len(o.data.polygons), len(t))
    body += t


# behind the gaps between the panels, a dark skin: a coarse copy a finger's width inside
skin = []
for o in meshes:
    if o.name.startswith("Body") and not any(w in o.name for w in ("Mirror", "Handle", "Wiper", "Light", "light", "Gasket", "Interior", "HoodUnder")):
        SHARE = 0.10
        for q, ns, k in reduce(o, max(24, budget(o))):
            skin.append(([p - n * 0.022 for p, n in zip(q, ns)], ns, 8))
SHARE = 1.0
body += skin
print("SKIN", len(skin))

write("car", body, ao(body, body + [t for w in wheels.values() for t in w], True))
for name, tris in wheels.items():
    c = np.array([place(p) for t in tris for p in t[0]])
    mid = (c.min(0) + c.max(0)) / 2
    print("WHEEL", name, mid, c.max(0) - c.min(0))
    write("wheel_l" if mid[0] < 0 else "wheel_r", tris, ao(tris, tris, False), mid)

# the same car for the middle distance and for far away
names = [o.name for o in meshes]
for far, share in (("car_mid", 0.24), ("car_far", 0.055)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=os.path.join(WORK, "assets", "car", "CarConcept.glb"))
    SHARE = share
    less = []
    for o in [o for o in bpy.data.objects if o.type == "MESH"]:
        if any(w in o.name for w in SKIP) or "Interior" in o.name or "Handle" in o.name or "Gasket" in o.name:
            continue
        if "Mesh_" in o.name or o.name.startswith("Wheel"):
            if "Mesh_" in o.name:                          # the wheels go with it, standing still
                less += reduce(o, 90 if far == "car_mid" else 26)
                c = o.matrix_world @ (sum((mathutils.Vector(b) for b in o.bound_box), mathutils.Vector()) / 8)
                s = 1 if c.x > 0 else -1                   # five spokes on a dark disc
                n = mathutils.Vector((s, 0, 0))
                at = lambda a, r, e: c + mathutils.Vector((s * (0.105 + e), math.cos(a) * r, math.sin(a) * r))
                for k in range(10):
                    a, b = k * math.pi / 5, (k + 1) * math.pi / 5
                    less.append(([c + n * 0.09, at(a, 0.29, 0), at(b, 0.29, 0)], [n, n, n], 1))
                    if k % 2:
                        less.append(([at(a, 0.05, 0.02), at(a + 0.2, 0.285, 0.02), at(a + 0.42, 0.285, 0.02)], [n, n, n], 4))
            continue
        less += reduce(o, budget(o))
    write(far, less, ao(less, less, True, 64))

# what throws its shadow, and the darkness under it
every = np.array([[place(p) for p in t[0]] for t in body + [t for w in wheels.values() for t in w]])
np.savez_compressed(os.path.join(WORK, "baked", "coupe_hull.npz"), t=every, dark=carlib.dark(every, 11.0), span=11.0)
print("DARK")
