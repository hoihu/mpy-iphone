"""blender -b -P foliage_blender.py [-- NAME...]: photograph every species."""
import math
import os
import random
import sys

import bpy
import mathutils

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from species import SPECIES, TURN

ROOT = os.path.abspath(HERE + "/../../..")
WORK = os.path.join(ROOT, "build", "highroad")
OUT = os.path.join(WORK, "baked", "foliage")
os.makedirs(OUT, exist_ok=True)
only = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "METAL"
    p.get_devices()
    for d in p.devices:
        d.use = True
    s.cycles.device = "GPU"
    s.cycles.samples = 160
    s.cycles.use_denoising = True
    s.cycles.transparent_max_bounces = 24
    s.render.film_transparent = True
    s.view_settings.view_transform = "Raw"
    s.render.image_settings.file_format = "OPEN_EXR"
    s.render.image_settings.color_mode = "RGBA"
    w = bpy.data.worlds.new("sky")
    s.world = w
    w.use_nodes = True
    n = w.node_tree
    env = n.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(os.path.join(WORK, "baked", "turned.hdr"))
    n.links.new(env.outputs[0], n.nodes["Background"].inputs[0])
    # the ground around: unseen, but it throws light back up
    bpy.ops.mesh.primitive_plane_add(size=300)
    g = bpy.context.object
    g.visible_camera = False
    m = bpy.data.materials.new("ground")
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.09, 0.09, 0.05, 1)
    m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1
    g.data.materials.append(m)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type = "ORTHO"
    s.collection.objects.link(cam)
    s.camera = cam
    return s, cam


def append(path, names):
    with bpy.data.libraries.load(path) as (src, dst):
        dst.objects = [n for n in src.objects if n in names]
    return [o for o in dst.objects if o]


for name, file, obj, scale, w, h, views, metres in SPECIES:
    if only and name not in only:
        continue
    s, cam = scene()
    path = os.path.join(WORK, "assets", "models", file, file + ".blend")
    if obj.startswith("clump"):
        random.seed(int(obj[6:]))
        names = ["grass_medium_01_%s_LOD0" % k for k in ("large_a", "large_b", "large_c", "mid_a", "mid_b", "mid_c",
                                                         "tall_a", "tall_b", "tall_c")]
        kinds = append(path, names)
        for k in range(150):
            o = bpy.data.objects.new("g%d" % k, random.choice(kinds).data)
            r = random.random()
            o.location = (random.gauss(0, 0.22), random.gauss(0, 0.17), 0)
            o.rotation_euler = (0, 0, random.random() * 6.28)
            z = random.uniform(0.75, 1.35) * (1.15 - 0.3 * r)
            o.scale = (z, z, z)
            s.collection.objects.link(o)
    else:
        o = append(path, [obj])[0]
        s.collection.objects.link(o)
        o.scale = (scale,) * 3
        o.rotation_mode = "XYZ"
        o.rotation_euler = (o.rotation_euler[0], o.rotation_euler[1], math.radians(TURN.get(name, 0)))
        o.location = (0, 0, 0)
        bpy.context.view_layer.update()
        # stand it on its middle: its pictures turn about that
        c = [o.matrix_world @ mathutils.Vector(b) for b in o.bound_box]
        o.location = (-(min(p.x for p in c) + max(p.x for p in c)) / 2, -(min(p.y for p in c) + max(p.y for p in c)) / 2, 0)
    s.render.resolution_x, s.render.resolution_y = w, h
    s.render.resolution_percentage = 100
    cam.data.ortho_scale = metres * max(1.0, w / h)
    cam.data.clip_end = 500
    for v in range(views):
        a = 2 * math.pi * v / views * (0.5 if name.startswith("grass") else 1)
        e = math.radians(3)
        d = 60
        cam.location = (d * math.cos(e) * math.cos(a), d * math.cos(e) * math.sin(a), metres / 2 + d * math.sin(e))
        cam.rotation_euler = (math.pi / 2 - e, 0, a + math.pi / 2)
        s.render.filepath = os.path.join(OUT, "%s_%d.exr" % (name, v))
        bpy.ops.render.render(write_still=True)
    print("DONE", name, flush=True)
