"""Runs inside Blender, started by ../hardware/job.py: opens a .blend, makes it raw (or `final`), renders frames at one or more sizes.

Prints one `HFS {json}` line per event. The first frame of the process is a real one: it is timed apart, as the cost of a start.
"""

import json
import os
import shutil
import sys
import time

START = time.time()
import bpy  # noqa: E402

A = json.loads(sys.argv[sys.argv.index("--") + 1])
sys.path.insert(0, "/tmp/hw")
import raw  # noqa: E402
import render as kit_render  # noqa: E402

RES = {"360p": (640, 360), "480p": (854, 480)}


def say(event, **k):
    print("HFS " + json.dumps({"event": event, "block": A["block"], "proc": A.get("proc", 0), **k}), flush=True)


def device(cpu):
    p, s = bpy.context.preferences.addons["cycles"].preferences, bpy.context.scene
    p.compute_device_type = "NONE" if cpu else "OPTIX"
    if not cpu:
        p.refresh_devices()
        for d in p.devices:
            d.use = d.type == "OPTIX"
    s.cycles.device = "CPU" if cpu else "GPU"
    s.cycles.denoising_use_gpu = not cpu


def main():
    t, cpu = time.time(), os.environ.get("HF_JOB_FLAVOR", "cpu").startswith("cpu") or A.get("device") == "CPU"
    bpy.ops.wm.open_mainfile(filepath=A["blend"], load_ui=False)
    s = bpy.context.scene
    r = s.render
    r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.compression = "PNG", "RGB", 15
    opened = time.time() - t
    if A["look"] == "final":
        kit_render.quality("social", caustics=True if A["scene"] == "glass_caustics" else None)
        r.use_persistent_data = True
        report = {"notes": []}
    else:
        report = raw.make_raw(s, A["look"], A.get("samples"))
    raw_s = time.time() - t - opened
    device(cpu)
    name = "CPU" if cpu and r.engine == "CYCLES" else ""
    if r.engine != "CYCLES":
        import gpu
        gpu.init()
        name = gpu.platform.renderer_get()
    say("loaded", boot_s=round(START - A["t0"], 2), load_s=round(opened, 2), raw_s=round(raw_s, 2), device=name, notes=report["notes"],
        cycles_s=round(time.time() - t - opened - raw_s, 2))
    if A.get("barrier"):
        open(f"{A['barrier']}/{A['proc']}", "w").close()
        while len(os.listdir(A["barrier"])) < A["procs"]:
            time.sleep(0.05)
    first = True
    for step in A["steps"]:
        r.resolution_x, r.resolution_y = RES[step["size"]]
        r.resolution_percentage = 100
        frames, began = step["frames"], time.time()
        if first:
            frames = frames[:1] + frames
        for n, f in enumerate(frames):
            if n > 1 and time.time() - began > step.get("budget_s", 20):
                break
            wall, t = time.time(), time.perf_counter()
            s.frame_set(f)
            r.filepath = f"/tmp/out/{A['block']}-{A.get('proc', 0)}.png"
            bpy.ops.render.render(write_still=True)
            took = time.perf_counter() - t
            say("frame", frame=f, first=int(first), size=step["size"], s=round(took, 3), t=round(wall, 2), bytes=os.path.getsize(r.filepath))
            if A.get("keep") and f in A["keep"] and os.path.isdir("/keep"):
                path = f"/keep/{A['keep_as']}-{step['size']}-{f:03d}.png"
                os.makedirs(os.path.dirname(path), exist_ok=True)
                shutil.copy(r.filepath, path)
            first = False


try:
    main()
except Exception:
    import traceback

    say("failed", error=traceback.format_exc()[-600:])
    sys.exit(1)
