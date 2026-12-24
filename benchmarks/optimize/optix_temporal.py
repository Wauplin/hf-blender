"""OptiX temporal denoising (bpy.ops.cycles.denoise_animation) on 12 frames. blender -b -P optix_temporal.py -- <scene> <samples> <out root>"""

import json
import os
import shutil
import sys
import time

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "scenes"), HERE]
import _common as C  # noqa: E402

scene, samples, root = sys.argv[sys.argv.index("--") + 1 :]
bpy.ops.wm.read_factory_settings(use_empty=True)
__import__(scene).build(C.make_ctx(24, 120, 1920, 1080, 0))
p = bpy.context.preferences.addons["cycles"].preferences
p.compute_device_type = "OPTIX"
p.refresh_devices()
for d in p.devices:
    d.use = d.type == "OPTIX"
s, r = bpy.context.scene, bpy.context.scene.render
r.engine, s.cycles.device, s.cycles.samples = "CYCLES", "GPU", int(samples)
s.cycles.use_adaptive_sampling = s.cycles.use_denoising = False
s.cycles.use_animated_seed = True
s.cycles.denoiser = "OPTIX"
r.use_persistent_data, r.use_motion_blur = True, False
view = bpy.context.view_layer
view.cycles.denoising_store_passes = True
view.use_pass_vector = True
img = r.image_settings
if hasattr(img, "media_type"):
    img.media_type = "MULTI_LAYER_IMAGE"
img.file_format, img.color_depth, img.exr_codec = "OPEN_EXR_MULTILAYER", "16", "ZIP"
s.frame_start, s.frame_end = 49, 60
r.filepath = "/tmp/noisy/"
t = time.perf_counter()
bpy.ops.render.render(animation=True)
rendered = time.perf_counter() - t
print("OPT", sorted(os.listdir("/tmp/noisy"))[:3], flush=True)
shutil.copytree("/tmp/noisy", "/tmp/clean", dirs_exist_ok=True)
r.filepath = "/tmp/clean/"  # the operator reads and overwrites the files of the output path
t = time.perf_counter()
print("OPT", bpy.ops.cycles.denoise_animation(), flush=True)
cleaned = time.perf_counter() - t
if hasattr(img, "media_type"):
    img.media_type = "IMAGE"
img.file_format, img.color_mode, img.color_depth = "PNG", "RGB", "8"
out = f"{root}/{scene}/n{samples}_optixtemporal"
os.makedirs(out, exist_ok=True)
import numpy as np  # noqa: E402

for f in range(49, 61):
    src = bpy.data.images.load(f"/tmp/clean/{f:04d}.exr")
    if src.type == "MULTILAYER":  # keep the combined pass only: the compositor-free way is OpenImageIO
        import OpenImageIO as oiio

        spec = (i := oiio.ImageInput.open(f"/tmp/clean/{f:04d}.exr")).spec()
        names = list(spec.channelnames)
        base = [n for n in names if n.endswith("Combined.R")][0][:-1]
        px = i.read_image(format="float").reshape(spec.height, spec.width, -1)[:, :, [names.index(base + c) for c in "RGB"]]
        i.close()
        src = bpy.data.images.new("x", spec.width, spec.height, float_buffer=True)
        rgba = np.ones((spec.height, spec.width, 4), np.float32)
        rgba[:, :, :3] = px[::-1]
        src.pixels.foreach_set(rgba.ravel())
    src.save_render(f"{out}/{f:04d}.png", scene=s)
print("OPT " + json.dumps({"scene": scene, "samples": samples, "render_s_per_frame": round(rendered / 12, 2), "denoise_s_per_frame": round(cleaned / 12, 2)}), flush=True)
