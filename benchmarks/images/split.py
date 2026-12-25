"""Runs inside Blender: one heavy picture shared between several GPUs. Is it worth it?

-- '{"scene": "interior", "size": [w, h], "samples": 2048, "part": 0, "parts": 4, "out": "/bench/out/split"}'    one range of the samples, not denoised
-- '{..., "merge": true}'                                                                                        adds the ranges, denoises once
"""

import glob
import importlib
import json
import os
import sys
import time

START = time.time()
import bpy  # noqa: E402

A = json.loads(sys.argv[sys.argv.index("--") + 1])
sys.path.insert(0, "/bench/code/scenes")
import _common as C  # noqa: E402


def say(**row):
    print("IMG " + json.dumps({"scene": A["scene"], "parts": A["parts"], **row}), flush=True)


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    width, height = A["size"]
    importlib.import_module(A["scene"]).build(C.make_ctx(24, 120, width, height, 0))
    scene = bpy.context.scene
    render, cycles = scene.render, scene.cycles
    render.engine = "CYCLES"
    render.resolution_x, render.resolution_y, render.resolution_percentage = width, height, 100
    cycles.samples, cycles.use_adaptive_sampling, cycles.seed, cycles.tile_size = A["samples"], False, 0, 4096
    preferences = bpy.context.preferences.addons["cycles"].preferences
    preferences.compute_device_type = "OPTIX"
    preferences.refresh_devices()
    for device in preferences.devices:
        device.use = device.type == "OPTIX"
    cycles.device = "GPU"
    cycles.denoiser, cycles.denoising_use_gpu = "OPENIMAGEDENOISE", True
    cycles.denoising_input_passes, cycles.denoising_prefilter = "RGB_ALBEDO_NORMAL", "ACCURATE"
    scene.frame_set(60)
    return scene


def part(scene):
    cycles, each = scene.cycles, A["samples"] // A["parts"]
    cycles.use_denoising = A["parts"] == 1
    cycles.use_sample_subset, cycles.sample_offset, cycles.sample_subset_length = True, A["part"] * each, each
    scene.view_layers[0].cycles.denoising_store_passes = True
    settings = scene.render.image_settings
    if A["parts"] > 1:
        if hasattr(settings, "media_type"):
            settings.media_type = "MULTI_LAYER_IMAGE"
        settings.file_format, settings.color_depth, settings.exr_codec = "OPEN_EXR_MULTILAYER", "16", "ZIP"
    scene.render.filepath = os.path.join(
        A["out"], f"part{A['parts']}-{A['part']}" + (".exr" if A["parts"] > 1 else ".png")
    )
    started = time.time()
    bpy.ops.render.render(write_still=True)
    say(
        event="picture",
        part=A["part"],
        seconds=round(time.time() - started, 2),
        bytes=os.path.getsize(scene.render.filepath),
        tag=f"split{A['parts']}",
    )


def merge(scene):
    parts = sorted(glob.glob(os.path.join(A["out"], f"part{A['parts']}-*.exr")))
    total, started = os.path.join(A["out"], "sum.exr"), time.time()
    current = parts[0]
    for path in parts[1:]:
        bpy.ops.cycles.merge_images(input_filepath1=current, input_filepath2=path, output_filepath=total)
        current = total
    merged = time.time()
    clean = os.path.join(A["out"], "clean.exr")
    bpy.ops.cycles.denoise_animation(input_filepath=total, output_filepath=clean)
    denoised = time.time()
    image = bpy.data.images.load(clean)
    say(event="layers", layers=image.is_multiview, size=list(image.size))
    say(
        event="merge",
        merge_s=round(merged - started, 1),
        denoise_s=round(denoised - merged, 1),
        blender_s=round(started - START, 1),
    )


merge(setup()) if A.get("merge") else part(setup())
