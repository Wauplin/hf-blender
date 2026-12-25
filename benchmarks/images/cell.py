"""Runs inside Blender: builds one benchmark scene once, then renders the pictures of a list of steps.

    blender -b --gpu-backend vulkan -P cell.py -- '{"scene": "product", "out": "/out", "steps": [...]}'

A step: {"tag", "size": [w, h], "samples", "noise": 0, "engine": "cycles", "seed": 0, "crop": 1.0, "format": "png"}. `crop` 0.5 renders only the middle half
of the width and of the height: the pixels of a large picture for a quarter of its price. The first step is rendered twice: the first time
says what one picture alone pays for the warm-up. Prints one `IMG {json}` line for each.
"""

import importlib
import json
import os
import subprocess
import sys
import threading
import time

START = time.time()
import bpy  # noqa: E402

A = json.loads(sys.argv[sys.argv.index("--") + 1])
sys.path.insert(0, A.get("scenes", "/bench/code/scenes"))
import _common as C  # noqa: E402

FRAME = 60
vram = {"peak": 0}


def say(**row):
    print("IMG " + json.dumps({"scene": A["scene"], **row}), flush=True)


def watch():
    query = ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]
    while True:
        try:
            vram["peak"] = max(vram["peak"], int(subprocess.check_output(query, text=True).split()[0]))
        except (OSError, ValueError, subprocess.SubprocessError):
            return
        time.sleep(0.5)


def use_gpu(scene):
    preferences = bpy.context.preferences.addons["cycles"].preferences
    if A.get("cpu"):
        scene.cycles.device = "CPU"
        return "CPU"
    preferences.compute_device_type = "OPTIX"
    preferences.refresh_devices()
    for device in preferences.devices:
        device.use = device.type == "OPTIX"
    scene.cycles.device = "GPU"
    return ", ".join(device.name for device in preferences.devices if device.use)


def configure(scene, step):
    render, cycles = scene.render, scene.cycles
    render.engine = "CYCLES" if step.get("engine", "cycles") == "cycles" else "BLENDER_EEVEE"
    render.resolution_x, render.resolution_y = step["size"]
    render.resolution_percentage = 100
    crop = step.get("crop", 1.0)
    render.use_border = render.use_crop_to_border = crop < 1
    render.border_min_x = render.border_min_y = 0.5 - crop / 2
    render.border_max_x = render.border_max_y = 0.5 + crop / 2
    render.use_persistent_data = True
    render.image_settings.file_format = "PNG"
    render.image_settings.color_depth = str(step.get("depth", 8))
    render.image_settings.compression = 15
    cycles.samples = scene.eevee.taa_render_samples = step["samples"]
    cycles.use_adaptive_sampling = step.get("noise", 0) > 0
    cycles.adaptive_threshold = step.get("noise") or 0.01
    cycles.seed, cycles.use_animated_seed = step.get("seed", 0), False
    cycles.use_denoising = step.get("denoise", True)
    cycles.denoiser, cycles.denoising_use_gpu = "OPENIMAGEDENOISE", not A.get("cpu")
    cycles.denoising_input_passes, cycles.denoising_prefilter = "RGB_ALBEDO_NORMAL", "ACCURATE"
    cycles.tile_size = step.get("tile", 4096)
    scene.eevee.use_raytracing = scene.eevee.use_shadows = True


def main():
    threading.Thread(target=watch, daemon=True).start()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    module = importlib.import_module(A["scene"])
    width, height = A["steps"][0]["size"]
    started = time.time()
    module.build(C.make_ctx(24, 120, width, height, 0))
    scene = bpy.context.scene
    device = use_gpu(scene)
    say(
        event="scene",
        device=device,
        build_s=round(time.time() - started, 2),
        blender_s=round(started - START, 2),
        own_samples=getattr(module, "SAMPLES", 128),
    )
    os.makedirs(A["out"], exist_ok=True)
    steps = [{**A["steps"][0], "first": True}, *A["steps"]]
    for step in steps:
        configure(scene, step)
        if step.get("engine") == "eevee" and hasattr(module, "eevee"):
            module.eevee()
        path, vram["peak"] = os.path.join(A["out"], f"{step['tag']}.png"), 0
        started = time.time()
        scene.frame_set(FRAME)
        scene.render.filepath = path
        try:
            bpy.ops.render.render(write_still=True)
            say(
                event="picture",
                seconds=round(time.time() - started, 3),
                vram_mb=vram["peak"],
                bytes=os.path.getsize(path),
                **step,
            )
        except RuntimeError as error:
            say(event="failed", error=str(error)[:300], vram_mb=vram["peak"], **step)


main()
