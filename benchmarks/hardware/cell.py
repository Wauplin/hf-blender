"""Runs inside Blender: opens a .blend, renders a list of frames, prints one `HFB {json}` line per event.

    blender -b [--gpu-backend vulkan] -P cell.py -- '{"blend": ..., "engine": "cycles", "steps": [...], ...}'

A step is {"tag", "res": [w, h], "samples", "threshold", "frames": [...], "budget_s", "min_frames", "rounds"}. The first frame of the
process is rendered twice: the difference is the warm-up (kernels, shaders, first sync). With `once` it is not: a CPU has no
kernels to load, and a frame takes minutes.
"""

import json
import os
import re
import sys
import time

START = time.time()
import bpy  # noqa: E402

A = json.loads(sys.argv[sys.argv.index("--") + 1])
S = {"phase": "sync", "last": 0.0, "sync": 0.0, "bvh": 0.0, "render": 0.0, "sample": 0}


def say(event, **k):
    print("HFB " + json.dumps({"event": event, "block": A["block"], "proc": A.get("proc", 0), **k}), flush=True)


def tick(phase):
    now = time.perf_counter()
    S[S["phase"]] += now - S["last"]
    S["last"], S["phase"] = now, phase


def stats(*a):  # Cycles' own status messages split a frame into sync, BVH and render (sampling + denoising)
    s = next((x for x in a if isinstance(x, str)), "")
    if m := re.search(r"Sample (\d+)/(\d+)", s):
        S["sample"] = max(S["sample"], int(m[1]))
    if "BVH" in s:
        tick("bvh")
    elif m or re.search("Rendering|Denois|Finish|Sample", s):
        tick("render")
    elif S["phase"] != "render":
        tick("sync")


def device(kind):
    p = bpy.context.preferences.addons["cycles"].preferences
    if kind == "CPU":
        p.compute_device_type = "NONE"
        return ["CPU"]
    p.compute_device_type = kind
    p.refresh_devices()
    for d in p.devices:
        d.use = d.type == kind
    return [d.name for d in p.devices if d.use]


def main():
    t = time.time()
    if A["engine"] == "eevee" and A.get("gpu") is not None:  # EEVEE ignores CUDA_VISIBLE_DEVICES
        import gpu
        gpu.init()
        prefs = bpy.context.preferences.system
        say("vulkan", chosen=prefs.gpu_preferred_device, devices=[d.name for d in gpu.platform.devices_get()], used=gpu.platform.renderer_get())
    bpy.ops.wm.open_mainfile(filepath=A["blend"], load_ui=False)
    s = bpy.context.scene
    r = s.render
    r.use_persistent_data = True
    r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.compression = "PNG", "RGB", 15
    if A["engine"] == "cycles":
        r.engine = "CYCLES"
        names = device(A.get("device", "OPTIX"))
        cpu = names == ["CPU"]
        s.cycles.device = "CPU" if cpu else "GPU"
        s.cycles.use_denoising, s.cycles.denoiser, s.cycles.denoising_use_gpu = True, "OPENIMAGEDENOISE", not cpu
        s.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        bpy.app.handlers.render_stats.append(stats)
    else:
        import gpu
        gpu.init()
        r.engine, names = "BLENDER_EEVEE", [gpu.platform.renderer_get()]
        s.eevee.use_raytracing = s.eevee.use_shadows = True
    if A.get("sweep"):  # the subject leaves the picture along the shot: frame times vary a lot
        cam = s.camera.data
        for f, x in ((1, 0.0), (50, 0.15), (85, 1.1), (120, 0.4)):
            cam.shift_x = x
            cam.keyframe_insert("shift_x", frame=f)
    say("loaded", boot_s=round(START - A["t0"], 2), load_s=round(time.time() - t, 2), devices=names, blender=bpy.app.version_string)
    if A.get("barrier"):  # every process of the job starts to render at the same time
        open(f"{A['barrier']}/{A['proc']}", "w").close()
        while len(os.listdir(A["barrier"])) < A["procs"]:
            time.sleep(0.05)
    first = True
    for step in A["steps"]:
        r.resolution_x, r.resolution_y = step["res"]
        r.resolution_percentage = 100
        if "preset" in step:  # one of our quality presets, instead of samples and threshold
            sys.path.insert(0, "/tmp/hw")
            import render as kit_render

            if A["engine"] == "cycles":
                kit_render.quality(step["preset"], caustics=step.get("caustics"))
                s.cycles.tile_size = 4096
                s.cycles.denoising_use_gpu = not cpu
                if step["samples"]:
                    s.cycles.samples = step["samples"]
                step |= {"samples": s.cycles.samples, "threshold": round(s.cycles.adaptive_threshold, 4)}
            else:
                step["samples"] = kit_render.eevee_quality(step["preset"])
        elif A["engine"] == "cycles":
            s.cycles.samples = step["samples"]
            s.cycles.use_adaptive_sampling = step["threshold"] > 0
            s.cycles.adaptive_threshold = step["threshold"] or 0.01
        else:
            s.eevee.taa_render_samples = step["samples"]
        if A["engine"] == "cycles":
            if "denoiser" in step:  # none, optix, or oidn (the default)
                s.cycles.use_denoising = step["denoiser"] != "none"
                s.cycles.denoiser = "OPTIX" if step["denoiser"] == "optix" else "OPENIMAGEDENOISE"
            if "tile" in step:  # above 2048 px Blender splits the picture in tiles that go through the disk; 0 = never
                s.cycles.use_auto_tile, s.cycles.tile_size = step["tile"] > 0, step["tile"] or 2048
        frames = list(step["frames"]) * step.get("rounds", 1)
        if first and not A.get("once"):
            frames.insert(0, frames[0])
        began = time.time()
        for n, f in enumerate(frames):
            if n >= step.get("min_frames", 1) and time.time() - began > step.get("budget_s", 1e9):
                break
            for k in ("sync", "bvh", "render"):
                S[k] = 0.0
            S.update(phase="sync", sample=0)
            wall, t = time.time(), time.perf_counter()
            S["last"] = t
            s.frame_set(f)
            S["phase"] = "sync"
            r.filepath = f"/tmp/out/{A['block']}-{A.get('proc', 0)}.png"
            bpy.ops.render.render(write_still=True)
            tick(S["phase"])
            split = {f"{k}_s": round(S[k], 3) for k in ("sync", "bvh", "render")} if A["engine"] == "cycles" else {}
            say("frame", tag=step["tag"], frame=f, first=int(first), res="x".join(map(str, step["res"])), samples=step["samples"],
                threshold=step["threshold"], s=round(time.perf_counter() - t, 3), t=round(wall, 2), last_sample=S["sample"], **split)  # fmt: skip
            first = False


main()
