"""Standalone runner for the benchmark scenes.

blender -b -P benchmarks/scenes/run.py -- --scene product --frames 1,60 --res 1280x720 --samples 64 --engine cycles --out DIR

Prints one JSON line per frame (prefix `HFB `) with sync / BVH / render / save seconds, peak memory, triangles, samples.
Frames: `1,60`, `1-120`, `1-120:15` or `all`. `--save-blend FILE` writes the built scene, `--no-render` stops there.
"""

import argparse
import importlib
import json
import os
import re
import resource
import subprocess
import sys
import threading
import time

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common as C  # noqa: E402

SCENES = ["motion_graphics", "product", "isometric_room", "interior", "glass_caustics", "forest_or_city", "volumetrics"]


def parse():
    p = argparse.ArgumentParser()
    p.add_argument("--scene", required=True, choices=SCENES)
    p.add_argument("--frames", default="1")
    p.add_argument("--length", type=int, default=120, help="length of the animation, in frames")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--res", default="1920x1080")
    p.add_argument("--samples", type=int, help="default: the scene's own SAMPLES")
    p.add_argument("--threshold", type=float, default=0.02, help="adaptive sampling noise threshold, 0 = off")
    p.add_argument("--engine", default="cycles", choices=["cycles", "eevee"])
    p.add_argument("--device", default="auto", choices=["auto", "OPTIX", "CUDA", "CPU"])
    p.add_argument("--denoise", default="auto", choices=["auto", "optix", "oidn", "none"], help="auto = OIDN on the GPU")
    p.add_argument("--no-persistent", action="store_true")
    p.add_argument("--no-stats", action="store_true", help="skip the triangle count")
    p.add_argument("--no-render", action="store_true")
    p.add_argument("--save-blend")
    p.add_argument("--format", default="png", choices=["png", "exr", "jpg"])
    p.add_argument("--out", default="/tmp/hfb")
    return p.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])


def frame_list(spec, length):
    if spec == "all":
        return list(range(1, length + 1))
    out = []
    for part in spec.split(","):
        m = re.fullmatch(r"(\d+)-(\d+)(?::(\d+))?", part)
        out += range(int(m[1]), int(m[2]) + 1, int(m[3] or 1)) if m else [int(part)]
    return out


def pick_device(want):
    """Enable every GPU of the first backend that has one; returns (backend, names)."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in [want] if want != "auto" else ["OPTIX", "CUDA"]:
        if kind == "CPU":
            break
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.refresh_devices()
        gpus = [d for d in prefs.devices if d.type == kind]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == kind
            return kind, [d.name for d in gpus]
    return "CPU", [f"{os.cpu_count()} threads"]


def triangles():
    """(instanced triangles, unique triangles, instances) of the evaluated scene."""
    dg = bpy.context.evaluated_depsgraph_get()
    cache, total, n = {}, 0, 0
    for i in dg.object_instances:
        o = i.object
        if o.type not in {"MESH", "CURVE", "FONT", "SURFACE"} or not i.show_self:
            continue
        k = o.data.as_pointer() if o.data else 0
        if k not in cache:
            try:
                me = o.data if o.type == "MESH" else o.to_mesh()
                cache[k] = sum(len(p.vertices) - 2 for p in me.polygons) if len(me.polygons) < 5000 else (len(me.loops) - 2 * len(me.polygons))
            except (RuntimeError, AttributeError):
                cache[k] = 0
        total += cache[k]
        n += 1
    return total, sum(cache.values()), n


def gpu_mem():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
        return sum(int(x) for x in r.stdout.split())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


class Phases:
    """Splits a render into sync / bvh / render from Cycles' own status messages."""

    def __init__(self):
        for h, fn in (("render_stats", self.stats), ("render_post", self.post), ("render_write", self.write)):
            getattr(bpy.app.handlers, h).append(fn)
        self.begin()
        threading.Thread(target=self.poll, daemon=True).start()

    def poll(self):
        """Peak VRAM of the machine's GPUs while a frame renders (nvidia-smi, twice a second)."""
        while True:
            if self.watch:
                self.vram = max(self.vram, gpu_mem() or 0)
            time.sleep(0.5)

    def begin(self):
        self.t0 = self.last = time.perf_counter()
        self.phase, self.sec, self.sample, self.vram = "sync", {"sync": 0.0, "bvh": 0.0, "render": 0.0}, 0, 0
        self.end = self.saved = None
        self.watch = True

    def tick(self, phase):
        now = time.perf_counter()
        self.sec[self.phase] += now - self.last
        self.last, self.phase = now, phase

    def stats(self, *a):
        s = next((x for x in a if isinstance(x, str)), "")
        m = re.search(r"Sample (\d+)/(\d+)", s)
        if m:
            self.sample = max(self.sample, int(m[1]))
        if "BVH" in s:
            self.tick("bvh")
        elif m or "Rendering" in s or "Denois" in s or "Finish" in s or "Sample" in s:
            self.tick("render")
        elif self.phase != "render":
            self.tick("sync")

    def post(self, *a):
        self.tick(self.phase)
        self.end = time.perf_counter()

    def write(self, *a):
        self.saved = time.perf_counter()


def main():
    a = parse()
    w, h = map(int, a.res.lower().split("x"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ctx = C.make_ctx(a.fps, a.length, w, h, a.seed)
    mod = importlib.import_module(a.scene)
    s = bpy.context.scene
    t = time.perf_counter()
    mod.build(ctx)
    build = time.perf_counter() - t

    r = s.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, 100
    r.use_persistent_data = not a.no_persistent
    fmt = {"png": "PNG", "exr": "OPEN_EXR", "jpg": "JPEG"}[a.format]
    r.image_settings.file_format = fmt
    if fmt == "PNG":
        r.image_settings.color_mode, r.image_settings.compression = "RGB", 15
    elif fmt == "JPEG":
        r.image_settings.quality = 95
    samples = a.samples or getattr(mod, "SAMPLES", 128)
    if a.engine == "cycles":
        r.engine = "CYCLES"
        dev, names = pick_device(a.device)
        s.cycles.device = "CPU" if dev == "CPU" else "GPU"
        s.cycles.samples = samples
        s.cycles.use_adaptive_sampling, s.cycles.adaptive_threshold = a.threshold > 0, a.threshold or 0.01
        s.cycles.use_denoising = a.denoise != "none"
        if a.denoise != "none":
            s.cycles.denoiser = "OPTIX" if a.denoise == "optix" and dev == "OPTIX" else "OPENIMAGEDENOISE"
            s.cycles.denoising_use_gpu = dev != "CPU"
            s.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    else:
        r.engine = "BLENDER_EEVEE"
        dev, names = "EEVEE", ["GPU via EGL"]
        s.eevee.taa_render_samples = samples
        s.eevee.use_raytracing = True
        s.eevee.use_shadows = True
        if hasattr(mod, "eevee"):
            mod.eevee()
    if a.save_blend:
        os.makedirs(os.path.dirname(os.path.abspath(a.save_blend)), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.save_blend), compress=True)
    tri = (None, None, None) if a.no_stats else triangles()
    head = dict(scene=a.scene, engine=a.engine, device=dev, gpus=names, res=a.res, samples=samples, build_s=round(build, 2),
                triangles=tri[0], unique_triangles=tri[1], instances=tri[2], blender=bpy.app.version_string)  # fmt: skip
    print("HFB " + json.dumps({"event": "scene", **head}), flush=True)
    if a.no_render:
        return
    os.makedirs(a.out, exist_ok=True)
    ph = Phases()
    for f in frame_list(a.frames, a.length):
        ph.begin()
        s.frame_set(f)
        r.filepath = os.path.join(a.out, f"{f:04d}")
        bpy.ops.render.render(write_still=True)
        done, ph.watch = time.perf_counter(), False
        row = dict(event="frame", scene=a.scene, frame=f, engine=a.engine, device=dev, res=a.res, samples=samples,
                   total_s=round(done - ph.t0, 3), sync_s=round(ph.sec["sync"], 3), bvh_s=round(ph.sec["bvh"], 3),
                   render_s=round(ph.sec["render"], 3), save_s=round(done - (ph.end or done), 3), last_sample=ph.sample,
                   peak_ram_mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024), peak_vram_mb=ph.vram, triangles=tri[0])  # fmt: skip
        print("HFB " + json.dumps(row), flush=True)


main()
