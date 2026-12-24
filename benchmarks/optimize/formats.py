"""Frame files: save time, size, loss. blender -b -P formats.py -- <scene>. Renders one frame, then saves it in each format with Blender."""

import json
import os
import statistics
import sys
import time

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "scenes"), HERE]
import _common as C  # noqa: E402

scene = sys.argv[sys.argv.index("--") + 1]
for size in ((1920, 1080), (3840, 2160)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    __import__(scene).build(C.make_ctx(24, 120, *size, 0))
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.refresh_devices()
    for d in p.devices:
        d.use = d.type == "OPTIX"
    s, r = bpy.context.scene, bpy.context.scene.render
    r.engine, s.cycles.device, s.cycles.samples, s.cycles.use_denoising, s.cycles.denoising_use_gpu = "CYCLES", "GPU", 64, True, True
    s.frame_set(52)
    bpy.ops.render.render()
    img, result = r.image_settings, bpy.data.images["Render Result"]
    cases = [("PNG", d, c, None) for d in ("8", "16") for c in (0, 15, 50, 90)]
    cases += [("OPEN_EXR", "16", None, k) for k in ("NONE", "ZIP", "PIZ", "DWAA", "DWAB")] + [("OPEN_EXR", "32", None, "ZIP")]
    cases += [("JPEG", "8", q, None) for q in (90, 95, 100)] + [("WEBP", "8", q, None) for q in (90, 100)] + [("TIFF", "16", None, None)]
    for fmt, depth, level, codec in cases:
        try:
            img.file_format, img.color_mode = fmt, "RGB"
            if fmt != "JPEG" and fmt != "WEBP":
                img.color_depth = depth
            if fmt == "PNG":
                img.compression = level
            elif level:
                img.quality = level
            if codec:
                img.exr_codec = codec
            path, times = f"/tmp/f.{fmt.lower()}", []
            for _ in range(5):
                t = time.perf_counter()
                result.save_render(path, scene=s)
                times.append(time.perf_counter() - t)
            print("OPT " + json.dumps({"scene": scene, "size": f"{size[0]}x{size[1]}", "format": fmt, "depth": depth, "level": level, "codec": codec, "save_s": round(statistics.median(times), 3), "mb": round(os.path.getsize(path) / 1e6, 2)}), flush=True)  # fmt: skip
        except Exception as e:  # noqa: BLE001
            print("OPT " + json.dumps({"format": fmt, "codec": codec, "error": repr(e)[:200]}), flush=True)
