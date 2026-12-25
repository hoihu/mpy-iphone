# The station's light, worked out once by Cycles, in four parts that the game
# mixes as it likes: lamps A, lamps B, the star (or the reactor's core), and the
# red emergency lamps.
#   blender -b -P light_blender.py -- [zone...] [-s SAMPLES] [-look]
# Writes build/magnetar/baked/light_NAME.npz: lm (4, n, n), probes (4, k, 6),
# where they are, and env (4, 256, 512, 3), what a mirror ball sees.
import bpy, sys, os, math
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import station
from station import STAR, CORE, V

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
LOOK = "-look" in args
if LOOK: args.remove("-look")
SPP = 1024
if "-s" in args:
    i = args.index("-s"); SPP = int(args[i + 1]); del args[i:i + 2]
B = os.path.join(HERE, "../../../build/magnetar")
G = lambda p: np.stack([p[..., 0], -p[..., 2], p[..., 1]], -1)            # the game's axes to Blender's

GROUPS = ("a", "b", "star", "red")


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "METAL"; p.get_devices()
    for d in p.devices: d.use = d.type == "METAL"
    sc.cycles.device = "GPU"
    sc.cycles.max_bounces = 8; sc.cycles.diffuse_bounces = 6; sc.cycles.glossy_bounces = 3
    sc.cycles.caustics_reflective = sc.cycles.caustics_refractive = False
    sc.cycles.sample_clamp_indirect = 6
    sc.cycles.use_adaptive_sampling = False
    w = bpy.data.worlds.new("W"); sc.world = w; w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[1].default_value = 0
    sc.view_settings.view_transform = "Raw"
    return sc


def material(name):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = nt.nodes["Principled BSDF"]
    if name == "glow":
        b.inputs["Base Color"].default_value = (.02, .02, .02, 1)
        return m
    t = nt.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load("%s/baked/%s_c.png" % (B, name), check_existing=True)
    t.image.alpha_mode = "CHANNEL_PACKED"
    uv = nt.nodes.new("ShaderNodeUVMap"); uv.uv_map = "uv"
    vc = nt.nodes.new("ShaderNodeVertexColor"); vc.layer_name = "col"
    mx = nt.nodes.new("ShaderNodeMix"); mx.data_type = "RGBA"; mx.blend_type = "MULTIPLY"; mx.inputs[0].default_value = 1
    L = nt.links.new
    L(uv.outputs[0], t.inputs["Vector"]); L(t.outputs["Color"], mx.inputs[6]); L(vc.outputs["Color"], mx.inputs[7]); L(mx.outputs[2], b.inputs["Base Color"])
    L(t.outputs["Alpha"], b.inputs["Roughness"])
    # (metal throws light back too: half of it counts as dull, so the baking sees it)
    b.inputs["Metallic"].default_value = {"floor": .55, "trim": .6}.get(name, 0)
    return m


def add(name, a, mats, sc):
    me = bpy.data.meshes.new(name)
    names = list(a["tri"]); t = np.concatenate([a["tri"][k] for k in names]); mi = np.concatenate([np.full(len(a["tri"][k]), i) for i, k in enumerate(names)])
    me.vertices.add(len(a["p"])); me.vertices.foreach_set("co", G(a["p"]).astype(np.float32).ravel())
    me.loops.add(t.size); me.loops.foreach_set("vertex_index", t.ravel().astype(np.int32))
    me.polygons.add(len(t)); me.polygons.foreach_set("loop_start", np.arange(0, t.size, 3, dtype=np.int32))
    for k in names: me.materials.append(mats[k])
    me.polygons.foreach_set("material_index", mi.astype(np.int32))
    for n, k in (("uv", "uv"), ("lm", "lm")):
        q = a[k][t.ravel()].astype(np.float32).copy(); q[:, 1] = 1 - q[:, 1]
        me.uv_layers.new(name=n).data.foreach_set("uv", q.ravel())
    col = me.color_attributes.new("col", "FLOAT_COLOR", "CORNER"); col.data.foreach_set("color", a["c"][t.ravel()].astype(np.float32).ravel())
    me.update(calc_edges=True); me.validate()
    me.normals_split_custom_set_from_vertices(G(a["n"]).astype(np.float32).tolist())
    ob = bpy.data.objects.new(name, me); sc.collection.objects.link(ob)
    return ob


def plate(sc, name, corners, mat):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(G(np.asarray(c, float))) for c in corners], [], [tuple(range(len(corners)))]); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); sc.collection.objects.link(o)
    return o


def emitter(name, col, power):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial"); e = nt.nodes.new("ShaderNodeEmission")
    e.inputs[0].default_value = (*col, 1); e.inputs[1].default_value = power
    nt.links.new(e.outputs[0], o.inputs[0])
    return m, e, power


def probe_places(z):
    out = []
    ys = (.9, 2.6) if not z.room else (.9, 2.8, min(5.2, z.h - .8)) if z.h < 9 else (.9, 2.8, 5.6, 9.)
    st = 1.75
    nx, nz = int(math.ceil((z.x1 - z.x0) / st)), int(math.ceil((z.z1 - z.z0) / st))
    for y in ys:
        for j in range(nz):
            for i in range(nx):
                out.append((z.x0 + (i + .5) * (z.x1 - z.x0) / nx, y, z.z0 + (j + .5) * (z.z1 - z.z0) / nz))
    return np.array(out), (nx, len(ys), nz), ys


def bake(i):
    sc = setup()
    z = station.Zone(i)
    n = 1024 if z.room else 512
    pr, dim, ys = probe_places(z)
    z.m.pack(n, probes=len(pr) * 6)
    a = z.m.arrays()
    mats = {k: material(k) for k in a["tri"]}
    ob = add(z.name, a, mats, sc)
    # the probes: cubes of 3 mm whose six sides feel the light, on the first rows of the map
    white = bpy.data.materials.new("white"); white.use_nodes = True
    per = n // 24; vs, fs, uv = [], [], []
    ax = np.eye(3)
    for k, p in enumerate(pr):
        for f in range(6):
            nrm = ax[f // 2] * (1 if f % 2 == 0 else -1); t = ax[(f // 2 + 1) % 3]; b = np.cross(nrm, t); h = .0015
            q = k * 6 + f; col = (q % per) + (q // per % 6) * 0; x0, y0 = (q % (per * 6)) * 4, (q // (per * 6)) * 4
            base = len(vs)
            for s, r in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                vs.append(G(p + (nrm + t * s + b * r) * h)); uv.append(((x0 + 2 + s * 2) / n, 1 - (y0 + 2 + r * 2) / n))
            fs.append((base, base + 1, base + 2, base + 3))
    me = bpy.data.meshes.new("probes"); me.from_pydata([tuple(v) for v in vs], [], fs)
    me.uv_layers.new(name="lm").data.foreach_set("uv", np.array(uv, np.float32).ravel()); me.materials.append(white)
    po = bpy.data.objects.new("probes", me); sc.collection.objects.link(po)
    for v in ("visible_diffuse", "visible_glossy", "visible_shadow", "visible_transmission", "visible_camera"): setattr(po, v, False)
    grey = bpy.data.materials.new("grey"); grey.use_nodes = True; grey.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.12, .12, .13, 1)
    for k, q in enumerate(z.plugs): plate(sc, "plug%d" % k, q, grey)
    # what shines
    grp = {g: [] for g in GROUPS}
    for g, e in (("a", emitter("a", (1, 1, 1), 34)), ("b", emitter("b", (1, 1, 1), 34))):
        grp[g].append(e)
        for k, (x, y, zz, hx, hz, bank) in enumerate(z.lamps):
            if bank == (g == "b"): plate(sc, "lamp%s%d" % (g, k), [(x - hx, y - .002, zz - hz), (x + hx, y - .002, zz - hz), (x + hx, y - .002, zz + hz), (x - hx, y - .002, zz + hz)], e[0])
    e = emitter("red", (1, 1, 1), 420); grp["red"].append(e)
    for k, (p, nr) in enumerate(z.red):
        t = np.cross(V(0, 1, 0), nr); o = p + nr * .004
        plate(sc, "red%d" % k, [o - t * .11 - V(0, .05, 0), o + t * .11 - V(0, .05, 0), o + t * .11 + V(0, .05, 0), o - t * .11 + V(0, .05, 0)], e[0])
    sun = None
    if z.windows:
        sun = bpy.data.objects.new("star", bpy.data.lights.new("star", "SUN")); sc.collection.objects.link(sun)
        sun.data.angle = math.radians(1.6)
        import mathutils
        sun.rotation_euler = mathutils.Vector(G(STAR)).to_track_quat("Z", "Y").to_euler()
        # and the glow of the sky round it: faint panes in the windows
        e = emitter("pane", (1, 1, 1), 1.1); grp["star"].append(e)
        for k, (w, nr) in enumerate(z.windows):
            o = plate(sc, "pane%d" % k, [c - nr * .03 for c in w], e[0]); o.visible_shadow = False; o.visible_glossy = False; o.visible_camera = False
    if z.name == "reactor":
        e = emitter("core", (1, 1, 1), 26); grp["star"].append(e)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=CORE[3], segments=48, ring_count=24, location=G(V(*CORE[:3]))); bpy.context.object.data.materials.append(e[0])

    def only(g):
        for k in GROUPS:
            for m, nd, pw in grp[k]: nd.inputs[1].default_value = pw if k == g else 0
        if sun: sun.data.energy = 9.0 if g == "star" else 0

    # --- the light map
    img = bpy.data.images.new("bake", n, n, alpha=False, float_buffer=True); img.colorspace_settings.name = "Non-Color"
    for m in [*mats.values(), white]:
        t = m.node_tree.nodes.new("ShaderNodeTexImage"); t.image = img; m.node_tree.nodes.active = t; t.select = True
    out = {"lm": [], "env": [], "probe": []}
    for o in sc.objects: o.select_set(False)
    ob.select_set(True); po.select_set(True); bpy.context.view_layer.objects.active = ob
    for o in (ob, po): o.data.uv_layers.active = o.data.uv_layers["lm"]; 
    ob.data.uv_layers["uv"].active_render = True
    sc.render.bake.use_pass_direct = sc.render.bake.use_pass_indirect = True; sc.render.bake.use_pass_color = False
    sc.render.bake.margin = 3; sc.render.bake.margin_type = "EXTEND"
    sc.cycles.samples = SPP
    for g in GROUPS:
        if (g == "star" and not z.windows and z.name != "reactor") or (g == "b" and not any(l[5] for l in z.lamps)):
            out["lm"].append(np.zeros((n, n), np.float32)); continue
        only(g)
        bpy.ops.object.bake(type="DIFFUSE", save_mode="INTERNAL")
        q = np.empty(n * n * 4, np.float32); img.pixels.foreach_get(q)
        out["lm"].append(q.reshape(n, n, 4)[::-1, :, 0].copy())
        print("baked", z.name, g, float(out["lm"][-1].mean()), flush=True)
    per6 = per * 6
    for q in out["lm"]:
        v = np.zeros((len(pr), 6), np.float32)
        for k in range(len(pr) * 6):
            x, y = (k % per6) * 4, (k // per6) * 4
            v[k // 6, k % 6] = q[y + 1:y + 3, x + 1:x + 3].mean()
        out["probe"].append(v)
    # --- what mirrors see
    po.hide_render = True
    cam = bpy.data.objects.new("C", bpy.data.cameras.new("C")); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.type = "PANO"
    try: cam.data.panorama_type = "EQUIRECTANGULAR"
    except Exception: cam.data.cycles.panorama_type = "EQUIRECTANGULAR"
    if z.room: c = V((z.x0 + z.x1) / 2, 1.9, (z.z0 + z.z1) / 2)
    else: r = max(z.rects, key=lambda r: (r[2] - r[0]) * (r[3] - r[1])); c = V((r[0] + r[2]) / 2, 1.5, (r[1] + r[3]) / 2)
    if z.name == "reactor": c = V(CORE[0] + 6.5, 1.9, CORE[2] + 5.0)
    if z.name == "assembly": c = V(11, 1.9, -36.4)
    cam.location = G(c); cam.rotation_euler = (math.pi / 2, 0, 0)             # looks north, up is up
    sc.render.resolution_x, sc.render.resolution_y = 1024, 512
    sc.cycles.samples = 192; sc.cycles.use_denoising = True
    sc.render.image_settings.file_format = "OPEN_EXR"; sc.render.image_settings.color_depth = "32"
    for g in GROUPS:
        only(g)
        sc.render.filepath = "%s/env_tmp.exr" % B
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(sc.render.filepath, check_existing=False); im.colorspace_settings.name = "Non-Color"
        q = np.empty(1024 * 512 * 4, np.float32); im.pixels.foreach_get(q); bpy.data.images.remove(im)
        out["env"].append(q.reshape(512, 1024, 4)[::-1, :, :3].astype(np.float16))
    os.remove("%s/env_tmp.exr" % B)
    np.savez_compressed("%s/baked/light_%s.npz" % (B, z.name), lm=np.array(out["lm"], np.float32), probe=np.array(out["probe"]), dim=np.array(dim), ys=np.array(ys), at=c, env=np.array(out["env"]))
    if LOOK:
        for g in GROUPS:
            for m, nd, pw in grp[g]: nd.inputs[1].default_value = pw
        if sun: sun.data.energy = 9
        cam.data.type = "PERSP"; cam.data.lens = 18
        cam.location = G(V((z.x0 + z.x1) / 2 + 3, 1.6, z.z1 - 1)); cam.rotation_euler = (math.radians(92), 0, math.radians(12))
        sc.render.resolution_x, sc.render.resolution_y = 1334, 750; sc.view_settings.view_transform = "AgX"; sc.view_settings.exposure = -1.6
        sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_depth = "8"; sc.render.filepath = "%s/look_%s.png" % (B, z.name)
        bpy.ops.render.render(write_still=True)
    print("LIGHT-DONE", z.name, flush=True)


names = [z["name"] for z in station.ZONES]
for q in args or names:
    bake(names.index(q))
