# A real flame for the torches: a small gas simulation, rendered as light only.
#   blender -b -P fire_blender.py -- OUTDIR [frames]
# Writes OUTDIR/f_000.png ...; fire.py puts them into the flipbook.
import bpy, sys, math, os

args = sys.argv[sys.argv.index("--") + 1:]
OUT = os.path.abspath(args[0])
N = int(args[1]) if len(args) > 1 else 64
WARM = 60                       # frames until the flame stands
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.frame_start = 1
sc.frame_end = WARM + N + 16
sc.render.fps = 30

# the gas domain
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.95))
dom = bpy.context.object
dom.scale = (1.0, 1.0, 2.1)
bpy.ops.object.transform_apply(scale=True)
m = dom.modifiers.new("Fluid", "FLUID")
m.fluid_type = "DOMAIN"
d = m.domain_settings
d.domain_type = "GAS"
d.resolution_max = 144
d.cache_directory = os.path.join(OUT, "cache")
d.cache_type = "ALL"
d.cache_frame_start = 1
d.cache_frame_end = sc.frame_end
d.use_adaptive_domain = False
d.alpha = 0.0
d.beta = 20.0
d.vorticity = 0.28
d.burning_rate = 0.3
d.flame_smoke = 0.0
d.flame_vorticity = 0.7
d.flame_max_temp = 2.6
d.flame_ignition = 1.4
d.time_scale = 2.6
d.use_dissolve_smoke = True
d.dissolve_speed = 8

# what burns: a rag round a stick
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.12, location=(0, 0, 0.12), segments=24, ring_count=16)
src = bpy.context.object
src.scale = (1, 1, 0.75)
f = src.modifiers.new("Fluid", "FLUID")
f.fluid_type = "FLOW"
fs = f.flow_settings
fs.flow_type = "FIRE"
fs.flow_behavior = "INFLOW"
fs.fuel_amount = 1.0
fs.surface_distance = 0.4
fs.use_initial_velocity = True
fs.velocity_coord = (0, 0, 0.6)
tex = bpy.data.textures.new("n", "CLOUDS")
tex.noise_scale = 0.16
fs.use_texture = True
fs.noise_texture = tex
fs.texture_size = 1.0
fs.texture_offset = 0.0
fs.keyframe_insert("texture_offset", frame=1)
fs.texture_offset = 9.0
fs.keyframe_insert("texture_offset", frame=sc.frame_end)
src.hide_render = True

# a breath of air, so that it leans and tears
bpy.ops.object.effector_add(type="TURBULENCE", location=(0, 0, 0.7))
t = bpy.context.object.field
t.strength = 7.0
t.size = 0.3
t.flow = 0.3

# light only: colour by temperature
mat = bpy.data.materials.new("Fire")
mat.use_nodes = True
nt = mat.node_tree
nt.nodes.clear()
out = nt.nodes.new("ShaderNodeOutputMaterial")
em = nt.nodes.new("ShaderNodeEmission")
at = nt.nodes.new("ShaderNodeAttribute")
at.attribute_name = "flame"
ramp = nt.nodes.new("ShaderNodeValToRGB")
cr = ramp.color_ramp
cr.elements[0].position = 0.02
cr.elements[0].color = (0, 0, 0, 1)
cr.elements[1].position = 1.0
cr.elements[1].color = (1.0, 0.72, 0.34, 1)
for p, c in ((0.18, (0.32, 0.03, 0.002, 1)), (0.42, (1.0, 0.2, 0.02, 1)), (0.7, (1.0, 0.45, 0.1, 1))):
    e = cr.elements.new(p)
    e.color = c
mul = nt.nodes.new("ShaderNodeMath")
mul.operation = "MULTIPLY"
mul.inputs[1].default_value = 7.0
nt.links.new(at.outputs["Fac"], ramp.inputs["Fac"])
nt.links.new(at.outputs["Fac"], mul.inputs[0])
nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
nt.links.new(mul.outputs[0], em.inputs["Strength"])
nt.links.new(em.outputs[0], out.inputs["Volume"])
dom.data.materials.append(mat)

w = bpy.data.worlds.new("W")
sc.world = w
w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
cam = bpy.data.objects.new("C", bpy.data.cameras.new("C"))
sc.collection.objects.link(cam)
cam.data.type = "ORTHO"
cam.data.ortho_scale = 1.24
cam.location = (0, -4, 0.60)
cam.rotation_euler = (math.pi / 2, 0, 0)
sc.camera = cam

bpy.context.view_layer.objects.active = dom
dom.select_set(True)
print("BAKE", flush=True)
with bpy.context.temp_override(scene=sc, active_object=dom, object=dom):
    bpy.ops.fluid.bake_all()
print("RENDER", flush=True)
sc.render.engine = "CYCLES"
try:
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "METAL"
    p.get_devices()
    for dev in p.devices:
        dev.use = True
    sc.cycles.device = "GPU"
except Exception as e:
    print("cpu", e)
sc.cycles.samples = 24
sc.cycles.volume_step_rate = 0.5
sc.cycles.use_denoising = False
sc.render.resolution_x = 128
sc.render.resolution_y = 256
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGB"
sc.view_settings.view_transform = "Standard"
sc.view_settings.look = "None"
for i in range(N + 16):
    sc.frame_set(WARM + 1 + i)
    sc.render.filepath = "%s/f_%03d.png" % (OUT, i)
    bpy.ops.render.render(write_still=True)
print("FIRE-DONE", flush=True)
