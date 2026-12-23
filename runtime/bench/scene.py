"""Neutral benchmark scene (Blender 4.5 and 5.x). blender -b --factory-startup -P scene.py -- '<json config>'
Config: engine cycles|eevee|workbench, device OPTIX|CUDA|CPU, samples, raytracing, frames, size, out, denoise."""
import json, math, os, sys, time

T_SCRIPT = time.time()
import bpy
from mathutils import Vector

cfg = dict(engine="cycles", device="OPTIX", samples=128, raytracing=False, frames=3, size=[1920, 1080], out="", denoise=True)
cfg.update(json.loads(sys.argv[sys.argv.index("--") + 1]))
res = dict(cfg=cfg, blender=bpy.app.version_string, t0_to_script_s=round(T_SCRIPT - float(os.environ.get("T0", T_SCRIPT)), 3))
sc = bpy.context.scene
for o in list(bpy.data.objects): bpy.data.objects.remove(o)


def mat(name, noise=False, **kw):
    m = bpy.data.materials.new(name)
    if not m.node_tree: m.use_nodes = True
    n = m.node_tree.nodes; b = n["Principled BSDF"]
    for k, v in kw.items(): b.inputs[k.replace("_", " ")].default_value = v
    if noise:
        t = n.new("ShaderNodeTexNoise"); t.inputs["Scale"].default_value = 6
        bump = n.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = .4
        r = n.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].color = (.05, .1, .2, 1); r.color_ramp.elements[1].color = (.9, .5, .2, 1)
        l = m.node_tree.links; l.new(t.outputs[0], bump.inputs["Height"]); l.new(bump.outputs[0], b.inputs["Normal"])
        l.new(t.outputs[0], r.inputs[0]); l.new(r.outputs[0], b.inputs["Base Color"])
    return m


mats = [mat("metal", Base_Color=(.9, .6, .3, 1), Metallic=1, Roughness=.2), mat("glass", Transmission_Weight=1, Roughness=.05, IOR=1.45),
        mat("coat", Base_Color=(.6, .03, .05, 1), Coat_Weight=1, Roughness=.5), mat("skin", Base_Color=(.8, .5, .4, 1), Subsurface_Weight=.6),
        mat("noise", noise=True), mat("emit", Emission_Color=(.3, .6, 1, 1), Emission_Strength=4)]
meshes = []
for m in mats:
    bpy.ops.mesh.primitive_monkey_add(); o = bpy.context.object
    s = o.modifiers.new("s", "SUBSURF"); s.levels = s.render_levels = 2
    dg = bpy.context.evaluated_depsgraph_get(); me = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
    me.materials.clear(); me.materials.append(m); me.polygons.foreach_set("use_smooth", [True] * len(me.polygons)); meshes.append(me)
    bpy.data.objects.remove(o)
N = 14
for i in range(N):
    for j in range(N):
        o = bpy.data.objects.new(f"m{i}_{j}", meshes[(i * 5 + j * 7 + i * j) % 6]); sc.collection.objects.link(o)
        o.location = ((i - N / 2) * 2.4, (j - N / 2) * 2.4, 1 + .5 * math.sin(i * 1.3 + j)); o.rotation_euler = (-.3, 0, i * .7 + j * 1.1)
bpy.ops.mesh.primitive_plane_add(size=200); bpy.context.object.data.materials.append(mat("floor", Base_Color=(.18, .18, .2, 1), Roughness=.35))
for loc, e, c in (((-14, -12, 16), 4000, (1, .85, .7)), ((16, 6, 12), 2500, (.6, .75, 1))):
    l = bpy.data.lights.new("a", "AREA"); l.energy = e; l.size = 8; l.color = c
    o = bpy.data.objects.new("a", l); sc.collection.objects.link(o); o.location = loc; o.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
w = sc.world or bpy.data.worlds.new("w"); sc.world = w
if not w.node_tree: w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (.05, .06, .09, 1)
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.lens = 40; cam.data.dof.use_dof = True; cam.data.dof.focus_distance = 14; cam.data.dof.aperture_fstop = 1.4

r = sc.render; r.resolution_x, r.resolution_y = cfg["size"]; r.use_persistent_data = True
r.image_settings.file_format = "PNG"; r.image_settings.compression = 15
if cfg["engine"] == "cycles":
    r.engine = "CYCLES"; c = sc.cycles; c.samples = cfg["samples"]; c.use_adaptive_sampling = False
    c.use_denoising = cfg["denoise"]; c.denoiser = "OPENIMAGEDENOISE"
    if cfg["device"] != "CPU":
        p = bpy.context.preferences.addons["cycles"].preferences; p.compute_device_type = cfg["device"]; p.get_devices()
        for d in p.devices: d.use = d.type == cfg["device"]
        res["devices"] = [d.name for d in p.devices if d.use]; c.device = "GPU"; c.denoising_use_gpu = True
elif cfg["engine"] == "eevee":
    r.engine = "BLENDER_EEVEE" if bpy.app.version >= (5, 0) else "BLENDER_EEVEE_NEXT"
    sc.eevee.taa_render_samples = cfg["samples"]; sc.eevee.use_raytracing = cfg["raytracing"]
else: r.engine = "BLENDER_WORKBENCH"; sc.display.shading.show_shadows = True
if cfg["engine"] != "cycles":
    import gpu
    try:
        if hasattr(gpu, "init"): gpu.init()
        res["gpu"] = [gpu.platform.backend_type_get(), gpu.platform.renderer_get(), gpu.platform.version_get()]
    except Exception as e: res["gpu"] = [repr(e)]
res["scene_build_s"] = round(time.time() - T_SCRIPT, 3); res["frames_s"] = []
for f in range(cfg["frames"]):
    a = .6 + f * .03; cam.location = (22 * math.sin(a), -22 * math.cos(a), 9); cam.rotation_euler = (Vector((0, 0, 1)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    r.filepath = f"{cfg['out'] or '/tmp/bench/f'}{f:03d}.png"
    t = time.time(); bpy.ops.render.render(write_still=True); res["frames_s"].append(round(time.time() - t, 3))
print("SCENE " + json.dumps(res), flush=True)
