# The pictures before a pyramid: the desert, the pyramid, its door.
#   blender -b -P pictures_blender.py -- [title far near] [-quick]
import bpy, math, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
B = HERE + "/../../../build/pyramid"
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
quick = "-quick" in args
want = [a for a in args if a[0] != "-"] or ["title", "far", "near"]


def noise2(x, y, seed):
    r = np.random.default_rng(seed)
    t = r.random((256, 256)).astype(np.float32)
    xi, yi = np.floor(x).astype(int), np.floor(y).astype(int)
    u, v = x - xi, y - yi
    u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
    g = lambda a, b: t[a & 255, b & 255]
    return (g(xi, yi) * (1 - u) + g(xi + 1, yi) * u) * (1 - v) + (g(xi, yi + 1) * (1 - u) + g(xi + 1, yi + 1) * u) * v


def mesh(name, v, f, uv=None, smooth=True):
    me = bpy.data.meshes.new(name)
    v = np.asarray(v, np.float32); f = np.asarray(f, np.int32)
    me.from_pydata(v.tolist(), [], f.tolist())
    if uv is not None:
        l = me.uv_layers.new()
        l.data.foreach_set("uv", np.asarray(uv, np.float32).reshape(-1))
    if smooth:
        me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def image(path, data=False):
    im = bpy.data.images.load(os.path.abspath(path))
    if data:
        im.colorspace_settings.name = "Non-Color"
    return im


def stone(scale, tint=(1, 1, 1), brick=None, name="sandstone_cracks"):
    m = bpy.data.materials.new("stone")
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    b = n["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.92
    b.inputs["Specular IOR Level"].default_value = 0.2
    uv = n.new("ShaderNodeUVMap")
    mp = n.new("ShaderNodeMapping"); mp.inputs["Scale"].default_value = (scale, scale, scale)
    l.new(uv.outputs[0], mp.inputs[0])
    t = n.new("ShaderNodeTexImage"); t.image = image(B + "/assets/tex/%s_diff.jpg" % name)
    d = n.new("ShaderNodeTexImage"); d.image = image(B + "/assets/tex/%s_disp.png" % name, True)
    l.new(mp.outputs[0], t.inputs[0]); l.new(mp.outputs[0], d.inputs[0])
    mix = n.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"; mix.inputs[0].default_value = 1
    l.new(t.outputs[0], mix.inputs[6]); mix.inputs[7].default_value = (*tint, 1)
    col = mix.outputs[2]
    bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.7; bump.inputs["Distance"].default_value = 0.05 if brick is None else 0.12
    l.new(d.outputs[0], bump.inputs["Height"])
    if brick:
        k = n.new("ShaderNodeTexBrick")
        k.inputs["Scale"].default_value = 1; k.inputs["Brick Width"].default_value = brick[0]; k.inputs["Row Height"].default_value = brick[1]
        k.inputs["Mortar Size"].default_value = 0.035; k.inputs["Mortar Smooth"].default_value = 0.4; k.inputs["Bias"].default_value = -0.1
        k.inputs["Color1"].default_value = (1.12, 1.08, 1.0, 1); k.inputs["Color2"].default_value = (0.62, 0.56, 0.50, 1); k.inputs["Mortar"].default_value = (0.20, 0.15, 0.11, 1)
        l.new(uv.outputs[0], k.inputs["Vector"])
        m2 = n.new("ShaderNodeMix"); m2.data_type = "RGBA"; m2.blend_type = "MULTIPLY"; m2.inputs[0].default_value = 1
        l.new(col, m2.inputs[6]); l.new(k.outputs["Color"], m2.inputs[7]); col = m2.outputs[2]
        b2 = n.new("ShaderNodeBump"); b2.inputs["Strength"].default_value = .55; b2.inputs["Distance"].default_value = 0.05; b2.invert = True
        l.new(k.outputs["Fac"], b2.inputs["Height"]); l.new(bump.outputs[0], b2.inputs["Normal"]); bump = b2
    l.new(col, b.inputs["Base Color"]); l.new(bump.outputs[0], b.inputs["Normal"])
    return m


def sand():
    m = stone(0.35, (1.75, 1.25, 0.86), name="dense_sand")
    n, l = m.node_tree.nodes, m.node_tree.links
    w = n.new("ShaderNodeTexWave"); w.inputs["Scale"].default_value = 1.15; w.inputs["Distortion"].default_value = 5.5; w.inputs["Detail"].default_value = 3; w.inputs["Detail Scale"].default_value = 0.8
    g = n.new("ShaderNodeNewGeometry")
    l.new(g.outputs["Position"], w.inputs["Vector"])
    b = n.new("ShaderNodeBump"); b.inputs["Strength"].default_value = 0.55; b.inputs["Distance"].default_value = 0.06
    l.new(w.outputs["Fac"], b.inputs["Height"])
    p = n["Principled BSDF"]
    l.new(p.inputs["Normal"].links[0].from_socket, b.inputs["Normal"]); l.new(b.outputs[0], p.inputs["Normal"])
    return m


def dunes(size, n, height, flat):
    s = np.linspace(-1, 1, n)
    s = np.sign(s) * np.abs(s) ** 1.9 * size                 # fine near the middle
    x, y = np.meshgrid(s, s, indexing="ij")
    def h(x, y):
        a = noise2(x / 47 + 9, y / 61 + 3, 1); b = noise2(x / 19 + a * 2, y / 27, 2); c = noise2(x / 6.5, y / 8, 3)
        r = 1 - np.abs(2 * noise2(x / 38 + b * .5, y / 80 + 7, 5) - 1)
        return height * (0.62 * a + 0.75 * r ** 2.2 + 0.18 * b) + 0.16 * c - height * .7
    z = h(x, y) * flat(x, y)
    v = np.stack([x, y, z], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)
    f = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
    uv = v[f.reshape(-1)][:, :2]
    o = mesh("dunes", v, f, uv)
    o.data.materials.append(sand())
    return o, lambda X, Y: float(h(np.float32([X]), np.float32([Y]))[0] * flat(np.float32([X]), np.float32([Y]))[0])


def pyramid(x, y, z, half, courses, rot=0.0, door=False, seed=1):
    """Course upon course of blocks, worn at the edges, some missing."""
    r = np.random.default_rng(seed)
    H = half * 1.24
    ch = H / courses
    V, F, U = [], [], []
    seg = 90
    for k in range(courses):
        w0 = half * (1 - k / courses)
        if w0 < .4:
            break
        for s in range(4):
            a = s * math.pi / 2 + rot
            c, si = math.cos(a), math.sin(a)
            t = np.linspace(-1, 1, seg + 1)
            inn = half * (1 - (k + 1) / courses) - ch * .4
            j = r.normal(0, ch * .10, seg + 1) + np.repeat(r.normal(0, ch * .10, seg // 3 + 1), 3)[:seg + 1]
            gone = np.repeat(r.random(seg // 3 + 1) < .035, 3)[:seg + 1] * ch * .75
            d = w0 + j - gone
            top = ch * (k + 1) + r.normal(0, ch * .05, seg + 1) - gone * .35
            rows = [(d, np.full(seg + 1, ch * k - .02), 0.0), (d - ch * .03, top - ch * .06, ch), (d - ch * .10, top, ch * 1.1), (np.full(seg + 1, inn), np.full(seg + 1, ch * (k + 1) - .01), ch * 2.0)]
            b0 = len(V)
            for q, (dd, zz, vv) in enumerate(rows):
                for i in range(seg + 1):
                    u = t[i] * (w0 if q < 3 else max(inn, .01))
                    V.append((x + c * dd[i] - si * u, y + si * dd[i] + c * u, z + zz[i]))
            for q in range(3):
                for i in range(seg):
                    a0 = b0 + q * (seg + 1) + i
                    F.append((a0, a0 + 1, a0 + seg + 2, a0 + seg + 1))
                    v0, v1 = rows[q][2], rows[q + 1][2]
                    for ii, vv in ((i, v0), (i + 1, v0), (i + 1, v1), (i, v1)):
                        U.append((t[ii] * w0 + s * 131 + (k % 2) * 1.1, ch * k + vv * .98 if q < 2 else ch * k + ch * .5 + (vv - ch) * .3))
    o = mesh("pyramid", V, F, U, False)
    o.data.materials.append(stone(0.22, (1.12, 0.98, 0.84), (ch * 2.3, ch)))
    return o


def sculpted(name, x, y, z, yaw, s):
    q = np.load(B + "/baked/mesh_%s.npz" % name)
    p = q["p"] * s
    c, si = math.cos(yaw), math.sin(yaw)
    X, Y, Z = p[:, 0], -p[:, 2], p[:, 1]
    v = np.stack([x + X * c - Y * si, y + X * si + Y * c, z + Z], 1)
    o = mesh(name, v, q["i"].reshape(-1, 3))
    col = o.data.color_attributes.new("c", "FLOAT_COLOR", "POINT")
    a = np.column_stack([q["c"][:, :3] ** 2, q["lm"][:, 1]]).astype(np.float32)
    col.data.foreach_set("color", a.reshape(-1))
    m = bpy.data.materials.new(name); m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    at = n.new("ShaderNodeAttribute"); at.attribute_name = "c"
    b = n["Principled BSDF"]
    l.new(at.outputs["Color"], b.inputs["Base Color"]); l.new(at.outputs["Alpha"], b.inputs["Metallic"])
    b.inputs["Roughness"].default_value = .32
    o.data.materials.append(m)
    return o


def boxes(lst, mat):
    V, F, U = [], [], []
    for (x0, y0, z0, x1, y1, z1) in lst:
        k = len(V)
        V += [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
        for f, ax in (((0, 2, 3, 1), 2), ((4, 5, 7, 6), 2), ((0, 1, 5, 4), 1), ((2, 6, 7, 3), 1), ((0, 4, 6, 2), 0), ((1, 3, 7, 5), 0)):
            F.append([k + i for i in f])
            for i in f:
                p = V[k + i]
                U.append({0: (p[1], p[2]), 1: (p[0], p[2]), 2: (p[0], p[1])}[ax])
    o = mesh("boxes", V, F, U, False)
    o.data.materials.append(mat)
    m = o.modifiers.new("b", "BEVEL"); m.width = .03; m.segments = 2
    return o


def world(name, turn, strength, sun=None):
    sc = bpy.context.scene
    w = bpy.data.worlds.new("W"); sc.world = w; w.use_nodes = True
    n, l = w.node_tree.nodes, w.node_tree.links
    e = n.new("ShaderNodeTexEnvironment"); e.image = bpy.data.images.load(os.path.abspath(B + "/assets/hdri/%s.hdr" % name))
    c = n.new("ShaderNodeTexCoord"); m = n.new("ShaderNodeMapping"); m.inputs["Rotation"].default_value = (0, 0, turn)
    l.new(c.outputs["Generated"], m.inputs[0]); l.new(m.outputs[0], e.inputs[0])
    # warmer towards the ground, as before sunset
    mix = n.new("ShaderNodeMix"); mix.data_type = "RGBA"; mix.blend_type = "MULTIPLY"; mix.inputs[0].default_value = 1
    sx = n.new("ShaderNodeSeparateXYZ"); l.new(c.outputs["Generated"], sx.inputs[0])
    r = n.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].color = (1.5, .92, .55, 1); r.color_ramp.elements[1].color = (.80, .86, 1.0, 1); r.color_ramp.elements[1].position = .45
    l.new(sx.outputs["Z"], r.inputs[0]); l.new(e.outputs[0], mix.inputs[6]); l.new(r.outputs[0], mix.inputs[7])
    l.new(mix.outputs[2], n["Background"].inputs[0]); n["Background"].inputs[1].default_value = strength
    if sun:
        L = bpy.data.lights.new("sun", "SUN"); L.energy = sun[2]; L.angle = .012; L.color = (1, .66, .36)
        o = bpy.data.objects.new("sun", L); sc.collection.objects.link(o)
        o.rotation_euler = (math.pi / 2 - sun[1], 0, sun[0])


def shoot(name, at, to, lens):
    from mathutils import Vector
    sc = bpy.context.scene
    cam = bpy.data.objects.new("C", bpy.data.cameras.new("C")); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.lens = lens; cam.data.clip_end = 4000
    cam.location = at
    cam.rotation_euler = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y").to_euler()
    sc.render.engine = "CYCLES"
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "METAL"; p.get_devices()
    for d in p.devices: d.use = True
    sc.cycles.device = "GPU"
    sc.cycles.samples = 24 if quick else 220
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 1334, 750
    sc.render.resolution_percentage = 50 if quick else 100
    sc.view_settings.view_transform = "AgX"
    try: sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError: pass
    sc.render.filepath = os.path.abspath(B + "/baked/pic_%s.png" % name)
    bpy.ops.render.render(write_still=True)
    print("PICTURE", name, flush=True)


for w in want:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if w == "title":
        world("kloofendal_48d_partly_cloudy_puresky", 2.2, .55, (math.radians(-38), math.radians(14), 5.5))
        flat = lambda x, y: np.clip((np.hypot(x - 20, y - 250) - 70) / 70, 0.08, 1)
        o, h = dunes(1500, 700, 9.5, flat)
        pyramid(30, 260, -3, 78, 62, .42, seed=1)
        pyramid(-150, 420, -4, 62, 50, .42, seed=2)
        pyramid(240, 560, -4, 48, 40, .42, seed=3)
        z = h(0, -30)
        shoot("title", (-6, -34, z + 3.4), (14, 200, 32), 30)
    if w == "far":
        world("kloofendal_48d_partly_cloudy_puresky", 1.0, .5, (math.radians(64), math.radians(17), 5.5))
        flat = lambda x, y: np.clip((np.hypot(x - 0, y - 190) - 78) / 60, 0.06, 1)
        o, h = dunes(1200, 700, 7.0, flat)
        pyramid(0, 195, -2, 84, 58, .60, seed=5)
        z = h(4, -26)
        shoot("far", (4, -30, z + 2.6), (0, 160, 27), 27)
    if w == "near":
        world("kloofendal_48d_partly_cloudy_puresky", 1.0, .26, (math.radians(38), math.radians(24), 3.0))
        o, h = dunes(260, 500, 1.2, lambda x, y: np.clip((np.abs(y - 3) + np.abs(x) * .3) / 24, .10, 1))
        ch = 1.35
        big = stone(.30, (1.1, .96, .82), (3.0, ch))
        r = np.random.default_rng(3)
        L = []
        for k in range(15):                              # the slope, one huge step after another
            y0 = 6 + k * ch * .80
            x = -34
            while x < 34:
                wd = r.uniform(2.2, 3.6)
                for a, b in (((x, min(x + wd, -2.6)), (max(x, 2.6), x + wd)) if k < 4 else ((x, x + wd),)):      # leave the door free
                    if b - a > .1:
                        j = r.normal(0, .07)
                        L.append((a + .015, y0 + j, k * ch, b - .015, y0 + 3.2, (k + 1) * ch + r.normal(0, .02)))
                x += wd
        boxes(L, big)
        s2 = stone(.45, (1.15, 1.0, .86))
        boxes([(-2.75, 4.6, 0, -1.35, 12, 4.1), (1.35, 4.6, 0, 2.75, 12, 4.1), (-3.1, 4.3, 4.1, 3.1, 12, 5.2), (-3.4, 4.05, 5.2, 3.4, 12, 5.65), (-1.35, 4.9, -.1, 1.35, 14, .06), (-2.2, 2.6, -.2, 2.2, 5, .04), (-1.35, 13.5, 0, 1.35, 14, 4.1), (-1.35, 5, 3.6, 1.35, 14, 4.1), (-1.5, 9, 0, -1.2, 14, 4), (1.2, 9, 0, 1.5, 14, 4)], s2)
        for s in (-1, 1):
            sculpted("jackal", s * 3.4, 2.3, .0, 0, 1.75).rotation_euler = (0, 0, 0)
            sculpted("brazier", s * 1.75, 3.6, .04, 0, 1.0)
            li = bpy.data.lights.new("f", "POINT"); li.energy = 170; li.color = (1, .48, .16); li.shadow_soft_size = .15
            lo = bpy.data.objects.new("f", li); lo.location = (s * 1.75, 3.55, 1.55); bpy.context.scene.collection.objects.link(lo)
            me = bpy.data.materials.new("fire"); me.use_nodes = True
            n, l = me.node_tree.nodes, me.node_tree.links
            t = n.new("ShaderNodeTexImage"); t.image = image(B + "/fire/f_0%d.png" % (12 + s * 3 + 10))
            e = n.new("ShaderNodeEmission"); e.inputs[1].default_value = 26; tr = n.new("ShaderNodeBsdfTransparent"); ad = n.new("ShaderNodeAddShader")
            l.new(t.outputs[0], e.inputs[0]); l.new(e.outputs[0], ad.inputs[0]); l.new(tr.outputs[0], ad.inputs[1]); l.new(ad.outputs[0], n["Material Output"].inputs[0])
            q = mesh("fl", [(s * 1.75 - .42, 3.5, .95), (s * 1.75 + .42, 3.5, .95), (s * 1.75 + .42, 3.5, 2.63), (s * 1.75 - .42, 3.5, 2.63)], [(0, 1, 2, 3)], [(0, 0), (1, 0), (1, 1), (0, 1)])
            q.data.materials.append(me); q.visible_shadow = False
        for k, y in enumerate((8.5, 12.0)):
            li = bpy.data.lights.new("in", "POINT"); li.energy = 26; li.color = (1, .45, .15); li.shadow_soft_size = .2
            lo = bpy.data.objects.new("in", li); lo.location = (.9 * (1 if k else -1), y, 2.4); bpy.context.scene.collection.objects.link(lo)
        shoot("near", (-1.1, -9.5, 1.75), (.25, 6, 3.25), 24)
