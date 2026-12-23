"""Fills the shader and kernel caches (EEVEE + Workbench + Cycles) with a tiny generic scene. blender -b --factory-startup --gpu-backend vulkan -P warm.py"""
import bpy, time
sc = bpy.context.scene; r = sc.render; r.resolution_x, r.resolution_y = 320, 180; r.filepath = "/tmp/warm.png"
sc.world.node_tree.nodes["Background"].inputs[0].default_value = (.1, .1, .15, 1)
cam = sc.camera.data; cam.dof.use_dof = True; cam.dof.focus_distance = 5


def mat(kw, surface=None, tex=False):
    m = bpy.data.materials.new("m"); n = m.node_tree.nodes; b = n["Principled BSDF"]
    for k, v in kw.items(): b.inputs[k].default_value = v
    if tex:
        t = n.new("ShaderNodeTexNoise"); bp = n.new("ShaderNodeBump")
        m.node_tree.links.new(t.outputs[0], bp.inputs["Height"]); m.node_tree.links.new(bp.outputs[0], b.inputs["Normal"]); m.node_tree.links.new(t.outputs[1], b.inputs["Base Color"])
    return m


kinds = [mat({}), mat({"Metallic": 1.}), mat({"Transmission Weight": 1.}), mat({"Subsurface Weight": .5}), mat({"Coat Weight": 1.}), mat({"Emission Strength": 3.}), mat({"Alpha": .5}), mat({}, tex=True)]
vol = bpy.data.materials.new("v"); n = vol.node_tree.nodes; n.remove(n["Principled BSDF"]); v = n.new("ShaderNodeVolumePrincipled"); v.inputs["Density"].default_value = .02
vol.node_tree.links.new(v.outputs[0], n["Material Output"].inputs["Volume"])
for i, m in enumerate(kinds):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=.5, location=(i % 4 - 1.5, i // 4, 0)); bpy.context.object.data.materials.append(m); bpy.ops.object.shade_smooth()
for t in ("AREA", "SUN", "SPOT"): bpy.ops.object.light_add(type=t, location=(2, -3, 4))
bpy.ops.mesh.primitive_cube_add(size=12); fog = bpy.context.object; fog.data.materials.append(vol)
for eng in ("BLENDER_WORKBENCH", "BLENDER_EEVEE"):
    r.engine = eng; sc.eevee.taa_render_samples = 4
    for rt, fg, mb in ((False, False, False), (True, False, False), (True, True, True)):
        sc.eevee.use_raytracing = rt; fog.hide_render = not fg; r.use_motion_blur = mb
        t = time.time(); bpy.ops.render.render(write_still=True); print("WARM", eng, rt, fg, round(time.time() - t, 2), flush=True)
r.engine = "CYCLES"; sc.cycles.samples = 4; sc.cycles.device = "GPU"; sc.cycles.use_denoising = True; sc.cycles.denoiser = "OPENIMAGEDENOISE"; sc.cycles.denoising_use_gpu = True
p = bpy.context.preferences.addons["cycles"].preferences
for k in ("CUDA", "OPTIX"):
    p.compute_device_type = k; p.get_devices()
    for d in p.devices: d.use = d.type == k
    t = time.time(); bpy.ops.render.render(write_still=True); print("WARM", k, round(time.time() - t, 2), flush=True)
