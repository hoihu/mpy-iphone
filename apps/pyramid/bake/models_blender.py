# The scanned models, made light enough for the phone.
#   blender -b -P models_blender.py
import bpy, os, numpy as np, mathutils

HERE = os.path.dirname(os.path.abspath(__file__))
A = HERE + "/../../../build/pyramid/assets/models"
OUT = HERE + "/../../../build/pyramid/baked"
# name in the game, model, triangles, height in metres (0: as it is)
LIST = [("cat", "concrete_cat_statue", 2800, 0.95), ("lion", "lion_head", 1500, 0.34), ("vase1", "brass_vase_01", 1200, 0.42),
        ("vase3", "brass_vase_03", 1300, 0.40), ("pot", "planter_pot_clay", 800, 0.26),
        ("chest", "treasure_chest", 3000, 0.42), ("bowl", "brass_pot_02", 900, 0.15), ("rubble", "sand_rocks_small_01", 1800, 0)]
for name, model, tris, height in LIST:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath="%s/%s/%s.gltf" % (A, model, model))
    obs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    if len(obs) > 1:
        bpy.ops.object.join()
    o = bpy.context.object
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    n = sum(len(p.vertices) - 2 for p in o.data.polygons)
    if n > tris:
        m = o.modifiers.new("d", "DECIMATE")
        m.ratio = tris / n
    m = o.modifiers.new("t", "TRIANGULATE")
    dg = bpy.context.evaluated_depsgraph_get()
    me = o.evaluated_get(dg).to_mesh()
    me.calc_tangents()
    L = len(me.loops)
    co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    vi = np.empty(L, np.int32); me.loops.foreach_get("vertex_index", vi)
    no = np.empty(L * 3, np.float32); me.loops.foreach_get("normal", no)
    ta = np.empty(L * 3, np.float32); me.loops.foreach_get("tangent", ta)
    uv = np.empty(L * 2, np.float32); me.uv_layers.active.data.foreach_get("uv", uv)
    p = co[vi]
    sw = lambda a: np.stack([a[:, 0], a[:, 2], -a[:, 1]], -1)
    p, no, ta, uv = sw(p), sw(no.reshape(-1, 3)), sw(ta.reshape(-1, 3)), uv.reshape(-1, 2)
    uv[:, 1] = 1 - uv[:, 1]
    lo, hi = p.min(0), p.max(0)
    p -= [(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2]
    if height:
        p *= height / (hi[1] - lo[1])
    if name == "lion":                                   # hung on a wall: its middle at the origin, its back in the stone
        p[:, 1] -= height * 0.42
        p[:, 2] -= p[:, 2].min() + 0.02
    if name == "rubble":
        p *= 0.62 / max(hi[0] - lo[0], hi[2] - lo[2])
    # weld what is the same
    key = np.concatenate([np.round(p, 5), np.round(no, 2), np.round(uv, 5)], 1)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    k = len(first)
    np.savez(OUT + "/mesh_%s.npz" % name, p=p[first], n=no[first], t=ta[first], uv=uv[first], lm=np.tile(np.float32([1, 0]), (k, 1)),
             c=np.ones((k, 4), np.float32), i=inv.reshape(-1).astype(np.uint32))
    print("MODEL", name, k, L // 3, (hi - lo).round(3), flush=True)
