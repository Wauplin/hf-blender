"""Renders many setting variants of one benchmark scene in one Blender process, with per-frame timings.

blender -b --gpu-backend vulkan -P sweep.py -- plan.json

plan = {"scene": "product", "res": [1920, 1080], "frames": [49, 60], "out": "/b/frames/product", "log": "/b/logs/x.jsonl",
        "variants": [{"name": "s128", "engine": "cycles", "set": {"cycles.samples": 128}, "frames": [..], "step": 1, "pct": 100, "pre": "python"}]}

Settings are restored to the scene's own between variants. Frames are written to local disk, then copied to `out` by a thread,
so `total_s` never contains the bucket. One JSON line per frame.
"""

import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "scenes"), HERE]
import _common as C  # noqa: E402

COMMON = {
    "render.use_persistent_data": True,
    "render.image_settings.file_format": "PNG",
    "render.image_settings.color_mode": "RGB",
    "render.image_settings.compression": 15,
    "render.use_motion_blur": False,
}
CYCLES = {
    "render.engine": "CYCLES",
    "cycles.device": "GPU",
    "cycles.use_adaptive_sampling": True,
    "cycles.adaptive_threshold": 0.02,
    "cycles.use_denoising": True,
    "cycles.denoiser": "OPENIMAGEDENOISE",
    "cycles.denoising_use_gpu": True,
    "cycles.denoising_input_passes": "RGB_ALBEDO_NORMAL",
    "cycles.use_animated_seed": True,
}
EEVEE = {"render.engine": "BLENDER_EEVEE", "eevee.use_raytracing": True, "eevee.use_shadows": True, "eevee.taa_render_samples": 64}


def snapshot(owner):
    out = {}
    for p in owner.bl_rna.properties:
        if p.is_readonly or p.type in {"POINTER", "COLLECTION"}:
            continue
        v = getattr(owner, p.identifier)
        out[p.identifier] = tuple(v) if getattr(p, "is_array", False) else v
    return out


def restore(owner, saved):
    for k, v in saved.items():
        try:
            if getattr(owner, k) != v:
                setattr(owner, k, v)
        except (TypeError, AttributeError, ValueError):
            pass


def assign(scene, path, value):
    owner = scene
    *head, last = path.split(".")
    for h in head:
        owner = getattr(owner, h)
    setattr(owner, last, value)


def use_gpu():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.refresh_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"


class Clock:
    """Seconds of a render before the first sample (sync, BVH) and after (samples, denoising)."""

    def __init__(self):
        bpy.app.handlers.render_stats.append(self.stats)
        self.begin()

    def begin(self):
        self.t0, self.first, self.sample = time.perf_counter(), None, 0

    def stats(self, *a):
        s = next((x for x in a if isinstance(x, str)), "")
        m = re.search(r"Sample (\d+)/(\d+)", s)
        if m:
            self.first = self.first or time.perf_counter()
            self.sample = max(self.sample, int(m[1]))


def main():
    plan = json.load(open(sys.argv[sys.argv.index("--") + 1]))
    w, h = plan.get("res", (1920, 1080))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = C.make_ctx(plan.get("fps", 24), plan.get("length", 120), w, h, 0)
    module = __import__(plan["scene"])
    module.build(ctx)
    use_gpu()
    s = bpy.context.scene
    r = s.render
    r.resolution_x, r.resolution_y = w, h
    owners = {"render": r, "cycles": s.cycles, "eevee": s.eevee, "image": r.image_settings, "view": s.view_settings, "rt": s.eevee.ray_tracing_options}
    saved = {k: snapshot(o) for k, o in owners.items()}
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()
    clock = Clock()
    os.makedirs(os.path.dirname(plan["log"]), exist_ok=True)
    pool, pending, rows = ThreadPoolExecutor(4), [], []
    lock = threading.Lock()

    def ship(src, dst):
        with lock:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        os.remove(src)

    for v in plan["variants"]:
        for k, o in owners.items():
            restore(o, saved[k])
        engine = v.get("engine", "cycles")
        settings = {**COMMON, **(CYCLES if engine == "cycles" else EEVEE), "render.resolution_percentage": v.get("pct", 100)}
        if engine == "cycles":
            settings["cycles.samples"] = getattr(module, "SAMPLES", 128)
        elif hasattr(module, "eevee") and not v.get("bare"):
            module.eevee()
        settings.update(v.get("set", {}))
        try:
            for k, x in settings.items():
                assign(s, k, x)
            if v.get("pre"):
                exec(v["pre"], {"bpy": bpy, "scene": s, "C": C, "ctx": ctx, "module": module})
        except Exception as e:  # noqa: BLE001 - one bad variant must not lose the others
            print("OPT " + json.dumps({"variant": v["name"], "scene": plan["scene"], "error": repr(e)}), flush=True)
            continue
        a, b = v.get("frames") or plan["frames"]
        ext = {"PNG": "png", "OPEN_EXR": "exr", "OPEN_EXR_MULTILAYER": "exr", "JPEG": "jpg", "WEBP": "webp"}[r.image_settings.file_format]
        times = []
        for f in range(a, b + 1, v.get("step", 1)):
            clock.begin()
            s.frame_set(f)
            tmp = f"/tmp/opt/{v['name']}/{f:04d}.{ext}"
            r.filepath = tmp
            bpy.ops.render.render(write_still=True)
            total = time.perf_counter() - clock.t0
            before = (clock.first or clock.t0) - clock.t0
            size = os.path.getsize(tmp)
            rows.append(dict(scene=plan.get("tag", plan["scene"]), variant=v["name"], engine=engine, frame=f, total_s=round(total, 3), before_first_sample_s=round(before, 3),
                             last_sample=clock.sample, bytes=size, gpu=gpu, w=w * r.resolution_percentage // 100, h=h * r.resolution_percentage // 100))  # fmt: skip
            times.append(total)
            if v.get("keep", True):
                pending.append(pool.submit(ship, tmp, f"{plan['out']}/{v['name']}/{f:04d}.{ext}"))
        print("OPT " + json.dumps({"scene": plan["scene"], "variant": v["name"], "first_s": round(times[0], 2), "median_s": round(statistics.median(times[1:] or times), 3), "last_sample": clock.sample}), flush=True)
        with open("/tmp/log.jsonl", "w") as fh:
            fh.writelines(json.dumps(x) + "\n" for x in rows)
        shutil.copyfile("/tmp/log.jsonl", plan["log"])
    for p in pending:
        p.result()


main()
