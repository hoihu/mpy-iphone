# The machines' own shadows in their corners, and a look at them.
#   blender -b -P robots_blender.py -- [-look]
# Writes build/magnetar/baked/mesh_NAME.npz; -look: build/magnetar/robots.png
import bpy, sys, os, math
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import robots
from kit import weld, V, rot, move
B = os.path.join(HERE, "../../../build/magnetar")
G = lambda p: np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene; sc.render.engine = "CYCLES"
p = bpy.context.preferences.addons["cycles"].preferences; p.compute_device_type = "METAL"; p.get_devices()
for d in p.devices: d.use = d.type == "METAL"
sc.cycles.device = "GPU"; sc.cycles.samples = 256
w = bpy.data.worlds.new("W"); sc.world = w; w.use_nodes = True

mat = bpy.data.materials.new("hull"); mat.use_nodes = True
nt = mat.node_tree; b = nt.nodes["Principled BSDF"]; L = nt.links.new
def node(k, **kw):
    n = nt.nodes.new(k)
    for a, v in kw.items(): setattr(n, a, v)
    return n
t = node("ShaderNodeTexImage"); t.image = bpy.data.images.load(B + "/baked/hull_c.png"); t.image.alpha_mode = "CHANNEL_PACKED"
uv = node("ShaderNodeUVMap", uv_map="uv"); L(uv.outputs[0], t.inputs[0])
c, g, ao = node("ShaderNodeVertexColor", layer_name="col"), node("ShaderNodeVertexColor", layer_name="gm"), node("ShaderNodeVertexColor", layer_name="ao")
m1 = node("ShaderNodeMix", data_type="RGBA", blend_type="MULTIPLY"); m1.inputs[0].default_value = 1
L(t.outputs[0], m1.inputs[6]); L(c.outputs[0], m1.inputs[7]); L(m1.outputs[2], b.inputs["Base Color"])
sp = node("ShaderNodeSeparateColor"); L(g.outputs[0], sp.inputs[0]); L(sp.outputs[1], b.inputs["Metallic"])
rm = node("ShaderNodeMath", operation="MULTIPLY"); L(t.outputs[1], rm.inputs[0]); L(sp.outputs[0], rm.inputs[1]); L(rm.outputs[0], b.inputs["Roughness"])
gl = node("ShaderNodeMath", operation="SUBTRACT", use_clamp=False); gl.inputs[1].default_value = 1.5; L(sp.outputs[0], gl.inputs[0])
g2 = node("ShaderNodeMath", operation="MAXIMUM"); g2.inputs[1].default_value = 0; L(gl.outputs[0], g2.inputs[0])
L(c.outputs[0], b.inputs["Emission Color"]); L(g2.outputs[0], b.inputs["Emission Strength"])

objs = {}
for name, m in robots.PARTS.items():
    a = weld(m.arrays()); t = a["tri"]["hull"]
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(v) for v in G(a["p"])], [], t.tolist())
    me.uv_layers.new(name="uv").data.foreach_set("uv", np.stack([a["uv"][t.ravel(), 0], 1 - a["uv"][t.ravel(), 1]], 1).astype(np.float32).ravel())
    for n, d in (("col", a["c"]), ("gm", np.c_[a["gm"], np.zeros(len(a["p"])), np.ones(len(a["p"]))])):
        me.color_attributes.new(n, "FLOAT_COLOR", "POINT").data.foreach_set("color", d.astype(np.float32).ravel())
    q = me.color_attributes.new("ao", "FLOAT_COLOR", "POINT"); me.color_attributes.active_color = q
    me.normals_split_custom_set_from_vertices(G(a["n"]).astype(np.float32).tolist())
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me); sc.collection.objects.link(o); o.location = (0, 0, 0); objs[name] = o
    for k in objs.values(): k.hide_render = k is not o; k.select_set(False)
    o.select_set(True); bpy.context.view_layer.objects.active = o
    w.light_settings.distance = 6 if name.startswith("boss") else .5
    try:
        bpy.ops.object.bake(type="AO", target="VERTEX_COLORS")
        v = np.empty(len(a["p"]) * 4, np.float32); q.data.foreach_get("color", v); v = v.reshape(-1, 4)[:, 0]
    except RuntimeError as e:
        print("AO", name, e); v = np.ones(len(a["p"]))
    v = np.clip(v * 1.1, .12, 1); print("mesh", name, len(a["p"]), len(t), "ao %.2f" % v.mean(), flush=True)
    c4 = a["c"].copy(); c4[:, 3] = v
    np.savez("%s/baked/mesh_%s.npz" % (B, name), p=a["p"], n=a["n"], t=a["t"], uv=a["uv"], lm=a["gm"], c=c4, i=t)

if "-look" in sys.argv:
    for o in objs.values(): o.hide_render = True
    def show(name, m):
        o = bpy.data.objects.new(name + "_", objs[name].data); sc.collection.objects.link(o)
        import mathutils
        C = np.array([[1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1.]])
        o.matrix_world = mathutils.Matrix((C @ m @ np.linalg.inv(C)).tolist())
    T = lambda x, y, z, yaw=25: move(x, y, z) @ rot("y", yaw)
    show("wasp", T(-3.3, 1.9, 0)); a = T(-1.7, .95, 0, 30); show("strider_body", a)
    for x, z in ((-1, 1), (1, 1), (-1, -1), (1, -1)):
        h = a @ move(x * .45, -.16, z * .30) @ rot("y", 90 - z * x * 35 if x > 0 else -90 + z * 35) @ rot("x", -38); show("strider_upper", h)
        show("strider_lower", h @ move(0, 0, .62) @ rot("x", 112))
    show("plate_side", a @ move(.43, .1, 0)); a = T(.1, 1.0, 0, 20); show("warden", a); show("shield", a @ move(-.1, .3, .75))
    show("mine", T(1.05, .4, .4)); show("cell", T(1.1, 0, -1.2)); a = T(3.0, 1.8, -1.5, -15); show("boss_body", a); show("boss_eye", a @ move(0, -.05, 1.16))
    for i in range(1, 6): show("boss_plate", a @ rot("y", i * 60))
    for s in (-1, 1): show("boss_gun", a @ move(s * 1.75, 0, 0) @ rot("x", 12))
    a = T(-.5, 1.75, 2.1, -62) @ np.diag([1.6, 1.6, 1.6, 1]); show("gun", a); show("coil", a @ move(0, .009, .47))
    for i in range(3): show("prong", a @ move(0, .009, .50) @ rot("z", i * 120) @ move(0, .05, 0) @ rot("x", -22))
    for i in range(6): show("shard%d" % i, T(-3.4 + i * .35, .15, 1.6, i * 50) @ rot("x", 60))
    show("junk", T(-1.2, .2, 1.8)); show("slug", T(-.9, .4, 1.9, 60)); show("medkit", T(.9, .15, 1.6))
    fl = bpy.data.materials.new("f"); fl.use_nodes = True; fb = fl.node_tree.nodes["Principled BSDF"]; fb.inputs["Base Color"].default_value = (.05, .055, .06, 1); fb.inputs["Roughness"].default_value = .28
    bpy.ops.mesh.primitive_plane_add(size=40); bpy.context.object.data.materials.append(fl)
    w.node_tree.nodes["Background"].inputs[0].default_value = (.35, .45, .6, 1); w.node_tree.nodes["Background"].inputs[1].default_value = .25
    for x, y, z, s, e in ((-4, -4, 5, 2.5, 260), (4, -3, 4.5, 1.5, 200), (0, 5, 5, 3, 300)):
        l = bpy.data.objects.new("l", bpy.data.lights.new("l", "AREA")); l.data.size = s; l.data.energy = e; l.location = (x, y, z); sc.collection.objects.link(l)
        import mathutils; l.rotation_euler = (l.location - mathutils.Vector((0, 0, 1))).to_track_quat("Z", "Y").to_euler()
    cam = bpy.data.objects.new("C", bpy.data.cameras.new("C")); sc.collection.objects.link(cam); sc.camera = cam
    cam.location = (0, -7.6, 1.9); cam.rotation_euler = (math.radians(86), 0, 0); cam.data.lens = 34
    sc.render.resolution_x, sc.render.resolution_y = 1600, 800; sc.cycles.samples = 128; sc.cycles.use_denoising = True
    sc.render.filepath = B + "/robots.png"; bpy.ops.render.render(write_still=True)
print("ROBOTS-DONE")
