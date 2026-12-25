# Explosions: a burst of burning gas, simulated and rendered with its smoke.
#   blender -b -P boom_blender.py -- OUTDIR SEED [resolution]
# Writes OUTDIR/b_00.png ... b_63.png (light and cover, straight alpha).
import bpy, sys, math, os, random, shutil

args = sys.argv[sys.argv.index("--") + 1:]
OUT = os.path.abspath(args[0]); SEED = int(args[1]); RES = int(args[2]) if len(args) > 2 else 128
N = 64
os.makedirs(OUT, exist_ok=True)
R = random.Random(SEED)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.frame_start = 1; sc.frame_end = N + 1; sc.render.fps = 30

bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.35))
dom = bpy.context.object
dom.scale = (4.4, 4.4, 4.6)
bpy.ops.object.transform_apply(scale=True)
m = dom.modifiers.new("Fluid", "FLUID"); m.fluid_type = "DOMAIN"
d = m.domain_settings
d.domain_type = "GAS"; d.resolution_max = RES
d.cache_directory = os.path.join(OUT, "cache"); d.cache_type = "ALL"
d.cache_frame_start = 1; d.cache_frame_end = sc.frame_end
d.use_adaptive_domain = False
d.alpha = -0.05; d.beta = 0.7; d.vorticity = 0.10
d.burning_rate = 0.36; d.flame_smoke = 2.2; d.flame_vorticity = 0.25
d.flame_max_temp = 3.0; d.flame_ignition = 1.3
d.time_scale = 1.45
d.use_dissolve_smoke = True; d.dissolve_speed = 75; d.use_dissolve_smoke_log = True
d.use_noise = True; d.noise_scale = 2; d.noise_strength = 1.6; d.noise_pos_scale = 1.6; d.noise_time_anim = .15
for s in ("front", "back", "left", "right", "top", "bottom"):
    setattr(d, "use_collision_border_" + s, False)

# the charge: lumps that fly apart, gone after a few frames
for i in range(34):
    a, e = R.uniform(0, 6.283), math.asin(R.uniform(-.75, 1))
    v = (math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e))
    q = 0 if i == 0 else R.uniform(.18, .62)
    bpy.ops.mesh.primitive_ico_sphere_add(radius=.34 if i == 0 else R.uniform(.07, .20), subdivisions=3, location=[c * q for c in v])
    o = bpy.context.object
    f = o.modifiers.new("Fluid", "FLUID"); f.fluid_type = "FLOW"
    fs = f.flow_settings
    fs.flow_type = "BOTH"; fs.flow_behavior = "INFLOW"
    fs.fuel_amount = R.uniform(2.6, 3.8); fs.density = .7; fs.temperature = 1.6
    fs.smoke_color = (.05, .05, .055)
    fs.use_initial_velocity = True
    sp = 0 if i == 0 else R.uniform(3.0, 15)
    fs.velocity_coord = [c * sp for c in v]
    fs.velocity_normal = R.uniform(5, 8) if i == 0 else R.uniform(2, 5)
    last = R.choice((4, 5, 6)) if i else 7
    fs.use_inflow = True; fs.keyframe_insert("use_inflow", frame=1); fs.keyframe_insert("use_inflow", frame=last)
    fs.use_inflow = False; fs.keyframe_insert("use_inflow", frame=last + 1)
    o.hide_render = True
bpy.ops.object.effector_add(type="TURBULENCE", location=(0, 0, 0))
t = bpy.context.object.field; t.strength = 1.6; t.size = .9; t.flow = .4; t.seed = SEED

# soot that catches the light, fire coloured by its heat
mat = bpy.data.materials.new("Boom"); mat.use_nodes = True
nt = mat.node_tree; nt.nodes.clear()
nw = lambda k: nt.nodes.new(k)
out = nw("ShaderNodeOutputMaterial")
pv = nw("ShaderNodeVolumePrincipled")
pv.inputs["Color"].default_value = (.20, .185, .175, 1)
pv.inputs["Anisotropy"].default_value = .25
dn = nw("ShaderNodeAttribute"); dn.attribute_name = "density"
fl = nw("ShaderNodeAttribute"); fl.attribute_name = "flame"
mu = nw("ShaderNodeMath"); mu.operation = "MULTIPLY"; mu.inputs[1].default_value = 11.0
ramp = nw("ShaderNodeValToRGB"); cr = ramp.color_ramp
cr.elements[0].position = .04; cr.elements[0].color = (0, 0, 0, 1)
cr.elements[1].position = 1.0; cr.elements[1].color = (1, .66, .30, 1)
for p, c in ((.16, (.50, .035, .003, 1)), (.36, (1, .17, .018, 1)), (.66, (1, .33, .06, 1))):
    cr.elements.new(p).color = c
pw = nw("ShaderNodeMath"); pw.operation = "POWER"; pw.inputs[1].default_value = 2.4
ms = nw("ShaderNodeMath"); ms.operation = "MULTIPLY"; ms.inputs[1].default_value = 26.0
L = nt.links.new
L(dn.outputs["Fac"], mu.inputs[0]); L(mu.outputs[0], pv.inputs["Density"])
L(fl.outputs["Fac"], ramp.inputs["Fac"]); L(fl.outputs["Fac"], pw.inputs[0]); L(pw.outputs[0], ms.inputs[0])
L(ramp.outputs["Color"], pv.inputs["Emission Color"]); L(ms.outputs[0], pv.inputs["Emission Strength"])
L(pv.outputs[0], out.inputs["Volume"])
dom.data.materials.append(mat)

w = bpy.data.worlds.new("W"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (.35, .40, .50, 1)
w.node_tree.nodes["Background"].inputs[1].default_value = .5
sun = bpy.data.objects.new("S", bpy.data.lights.new("S", "SUN")); sc.collection.objects.link(sun)
sun.data.energy = 2.4; sun.rotation_euler = (math.radians(28), math.radians(24), 0)
cam = bpy.data.objects.new("C", bpy.data.cameras.new("C")); sc.collection.objects.link(cam)
cam.data.type = "ORTHO"; cam.data.ortho_scale = 3.7
cam.location = (0, -9, .25); cam.rotation_euler = (math.pi / 2, 0, 0); sc.camera = cam

bpy.context.view_layer.objects.active = dom; dom.select_set(True)
print("BAKE", flush=True)
with bpy.context.temp_override(scene=sc, active_object=dom, object=dom):
    bpy.ops.fluid.bake_all()
print("RENDER", flush=True)
sc.render.engine = "CYCLES"
p = bpy.context.preferences.addons["cycles"].preferences
p.compute_device_type = "METAL"; p.get_devices()
for dev in p.devices: dev.use = dev.type == "METAL"
sc.cycles.device = "GPU"; sc.cycles.samples = 64; sc.cycles.use_denoising = True
sc.cycles.volume_bounces = 2
sc.render.film_transparent = True
sc.render.resolution_x = sc.render.resolution_y = 256
sc.render.image_settings.file_format = "PNG"; sc.render.image_settings.color_mode = "RGBA"
sc.view_settings.view_transform = "Standard"; sc.view_settings.look = "None"
for i in range(N):
    sc.frame_set(2 + i)
    sc.render.filepath = "%s/b_%02d.png" % (OUT, i)
    bpy.ops.render.render(write_still=True)
shutil.rmtree(os.path.join(OUT, "cache"), ignore_errors=True)
print("BOOM-DONE", flush=True)
