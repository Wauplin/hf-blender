"""Animate a 3D asset without a rig, from a sentence: GLB -> picture -> short video -> animated GLB.

    python3 animate_video.py --asset robot.glb --motion "walks in place" --out robot-walk

Run it on your machine: it starts one GPU job (`hf` CLI, logged in), waits, and copies the result to --out. The job installs
prebuilt wheels only, downloads open weights without a token, and does four steps, each in its own process of this same file:
  render   Blender (CPU or GPU): the asset alone, upright, one GLB; a picture of it from its best side
  video    image-to-video model: the picture + the sentence -> 2 to 4 s of video, camera still, one per seed
  mesh     ActionMeshV2: the video + the mesh -> 256 moving joints and the weights of each vertex
  finish   loop, clean, write `animated.glb` (skin; UVs, textures and materials are those of the asset); a sheet to judge it
Inside a GPU machine that has Blender 5.x: add --here. Several assets at once share the loading: --items items.json, a list of
{"name", "asset", "motion", "subject", "seeds", "view", ...}, any option below.
Models: links in provenance.json. Check the licence of each for your use.
"""

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

IMAGE = "cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1"
PRICES = {"l4x1": 0.80, "a10g-small": 1.00, "a10g-large": 1.50, "l40sx1": 1.80, "a100-large": 2.50, "rtx-pro-6000": 2.75, "h200": 5.00}
MODELS = {
    "ltx23": {"repo": "diffusers/LTX-2.3-Distilled-Diffusers", "revision": "432e0d3c2d1769aaa4d295f9243f7062bf6b47ee", "grid": (32, 8, 1), "fps": 24},
    "h3": {"repo": "multimodalart/MiniMax-H3-Pruned", "revision": "1a0ef5e65b639e84af81d883817968532180e9c7", "grid": (32, 17, 5), "fps": 24, "files": ["*.json", "*.py", "text_encoder/*", "transformer/*"]},
    "wan5b": {"repo": "FastVideo/FastWan2.2-TI2V-5B-FullAttn-Diffusers", "revision": "3e187042a324f6f5fb68fd22110a78725253de8f", "grid": (32, 4, 1), "fps": 24},
}  # fmt: skip
H3_LORA = ("InstantX/MiniMax-H3-Turbo-Lora-Diffusers", "d290a021e3c927b9396f3d20fc8de4a567c603dd", "minimax_h3_turbo_4step_ckpt500_diffusers.safetensors")
AMV2_SPACE = ("facebook/ActionMeshV2", "3ae3b9e0dad4753e5bca857e39482faf710c9ee7")  # the code, with TripoSG's, as the authors' Space runs it
AMV2_WEIGHTS = ("facebook/ActionMeshV2", "72506f48bfa2f7179dd31c2f8cca6eafd29d113c")
PACKAGES = (
    "torch==2.11.0 torchvision==0.26.0 diffusers==0.43.0 transformers==5.15.0 accelerate safetensors sentencepiece protobuf ftfy huggingface_hub hf_transfer "
    "tensordict numpy pillow opencv-python-headless scipy trimesh fast_simplification tqdm scikit-image einops jaxtyping typeguard omegaconf av peft"
).split()
DEFAULTS = {
    "subject": "", "seeds": [1], "view": "auto", "seconds": 4.0, "size": 640, "model": "h3", "background": "auto", "loop": "auto", "clean": True, "in_place": True,
    "joints": 256, "stride": 1, "smoothing": 0.5, "prompt": "", "end": "free", "clip": "",
}  # fmt: skip


# ------------------------------------------------------------------ on your machine: one job


def launch(args, items):
    """One job for all items; the inputs and results travel through a bucket folder."""
    run = f"{args.bucket.rstrip('/')}/{args.run or time.strftime('4d-%m%d-%H%M%S')}"
    staging = Path(args.out).resolve() / "_job"
    staging.mkdir(parents=True, exist_ok=True)
    shutil.copy(__file__, staging / "animate_video.py")
    for item in items:
        source = str(item["asset"])
        if not source.startswith("/b/"):
            target = staging / "assets" / f"{item['name']}{Path(source).suffix}"
            target.parent.mkdir(exist_ok=True)
            shutil.copy(source, target)
            item["asset"] = f"/job/assets/{target.name}"
    (staging / "items.json").write_text(json.dumps(items, indent=1))
    subprocess.run(["hf", "buckets", "sync", str(staging), f"hf://buckets/{run}"], check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree(staging)
    command = ["hf", "jobs", "run", "--detach", "--flavor", args.flavor, "--timeout", args.timeout, "--scheduling-timeout", "10m"]
    for label in ["hf-blender=1", *args.label]:
        command += ["-l", label]
    command += ["-v", f"hf://buckets/{run}:/job"]
    for volume in args.volume:
        command += ["-v", volume]
    command += [IMAGE, "python3", "/job/animate_video.py", "--here", "--items", "/job/items.json", "--out", "/job", "--flavor", args.flavor]
    job = subprocess.run(command, check=True, capture_output=True, text=True).stdout.split()[-1].rsplit("/", 1)[-1]
    print(f"job {job}  https://huggingface.co/jobs/{run.split('/')[0]}/{job}\nresults hf://buckets/{run}", flush=True)
    if args.detach:
        return
    subprocess.run(["hf", "jobs", "wait", job], check=False)
    subprocess.run(["hf", "buckets", "sync", f"hf://buckets/{run}", str(args.out)], check=True, stdout=subprocess.DEVNULL)


# ------------------------------------------------------------------ in the job


class Clock(dict):
    def __call__(self, name, start):
        self[name] = round(self.get(name, 0) + time.time() - start, 2)
        print(f"[time] {name} {self[name]} s", flush=True)


def here(args, items):
    out, work = Path(args.out), Path("/tmp/animate4d")
    work.mkdir(parents=True, exist_ok=True)
    clock, begin = Clock(), time.time()
    for item in items:
        for key, value in DEFAULTS.items():
            item.setdefault(key, value)
    path = work / "items.json"
    path.write_text(json.dumps(items))
    me = [str(Path(__file__).resolve()), "--items", str(path), "--work", str(work)]
    env = dict(os.environ, HF_HOME="/tmp/hf", HF_XET_HIGH_PERFORMANCE="1", UV_CACHE_DIR="/tmp/uv", TOKENIZERS_PARALLELISM="false",
               PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True")  # fmt: skip
    python = work / "venv/bin/python"
    # The environment and the weights arrive while Blender renders the pictures.
    install = subprocess.Popen(
        "set -e; (command -v uv || python3 -m pip install -q uv --break-system-packages) >/dev/null; UV=$(command -v uv || echo python3 -m uv); "
        f"$UV venv -q --python 3.12 {work}/venv; $UV pip install -q --python {python} {' '.join(PACKAGES)}; date +%s.%N > {work}/env.done; "
        f"exec {python} {' '.join(me)} --stage weights",
        shell=True, env=env, executable="/bin/bash",
    )  # fmt: skip
    start = time.time()
    blender(me, "render")
    clock("render", start)
    if install.wait():
        sys.exit("the environment or the weights failed")
    clock["environment"] = round(float((work / "env.done").read_text()) - begin, 2)
    clock["environment_and_weights"] = round(time.time() - begin, 2)
    for stage in ("video", "mesh"):
        start = time.time()
        subprocess.run([str(python), *me, "--stage", stage], check=True, env=env)
        clock(stage, start)
        publish(work, out, items)
    start = time.time()
    subprocess.run([str(python), *me, "--stage", "finish"], check=True, env=env)
    blender(me, "judge")
    clock("finish", start)
    clock["total"] = round(time.time() - begin, 2)
    timings = {p.stem.split(".")[0]: json.loads(p.read_text()) for p in work.glob("*.timing.json")}
    import datetime

    provenance = {
        "date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "hardware": args.flavor, "seconds": clock, "steps": timings,
        "usd": round(PRICES.get(args.flavor, 0) * clock["total"] / 3600, 4), "usd_note": "job time x price; whole minutes are billed",
        "models": {"image-to-video": sorted({f"https://huggingface.co/{repo}" for i in items if i["model"] in MODELS for repo in ([MODELS[i["model"]]["repo"]] + (["MiniMaxAI/MiniMax-H3", H3_LORA[0]] if i["model"] == "h3" else []))}),
                   "video-to-motion": f"https://huggingface.co/{AMV2_WEIGHTS[0]}", "revision": AMV2_WEIGHTS[1], "mask": "https://huggingface.co/briaai/RMBG-1.4",
                   "note": "check the licence of each model for your use"},
        "items": items,
    }  # fmt: skip
    (work / "provenance.json").write_text(json.dumps(provenance, indent=1))
    publish(work, out, items)
    print(json.dumps({"seconds": clock, "steps": timings, "usd": provenance["usd"]}), flush=True)


def publish(work, out, items):
    """Copy what is worth keeping."""
    out.mkdir(parents=True, exist_ok=True)
    keep = ("picture.png", "static.glb", "camera.json", "video.mp4", "motion.npz", "animated.glb", "raw.glb", "sheet.jpg", "preview.mp4", "numbers.json", "mask.mp4")
    for item in items:
        for source in (work / item["name"]).rglob("*"):
            if source.name in keep:
                target = out / source.relative_to(work)
                if not target.exists() or target.stat().st_size != source.stat().st_size:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    if (work / "provenance.json").exists():
        shutil.copyfile(work / "provenance.json", out / "provenance.json")


def blender(me, stage):
    subprocess.run(["blender", "-b", "--factory-startup", "--python-exit-code", "1", "-P", me[0], "--", *me[1:], "--stage", stage], check=True,
                   stdout=subprocess.DEVNULL if stage == "x" else None)  # fmt: skip


def takes(items, work):
    for item in items:
        for seed in item["seeds"]:
            yield item, seed, work / item["name"] / f"s{seed}"


# ------------------------------------------------------------------ render (Blender)


def stage_render(items, work):
    import bpy
    import numpy as np

    timing = {}
    for item in items:
        start = time.time()
        folder = work / item["name"]
        folder.mkdir(exist_ok=True)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        bpy.ops.import_scene.gltf(filepath=item["asset"])
        meshes = [o for o in scene.objects if o.type == "MESH" and len(o.data.polygons) and not o.name.startswith("Icosphere")]
        for obj in meshes:  # rest pose, no skeleton, no shape keys, transforms applied
            obj.modifiers.clear()
            obj.vertex_groups.clear()
            if obj.data.shape_keys:
                obj.shape_key_clear()
            world = obj.matrix_world.copy()
            obj.parent = None
            obj.data = obj.data.copy()
            obj.data.transform(world)
            obj.matrix_world.identity()
        bpy.ops.object.select_all(action="DESELECT")
        for obj in list(scene.objects):
            if obj not in meshes:
                bpy.data.objects.remove(obj)
        for obj in meshes:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = meshes[0]
        if len(meshes) > 1:
            bpy.ops.object.join()
        asset = bpy.context.view_layer.objects.active
        for block in list(bpy.data.actions):
            bpy.data.actions.remove(block)
        asset.animation_data_clear()
        item["hidden_faces_removed"] = drop_hidden(asset) if item["clean"] else 0
        bpy.ops.export_scene.gltf(filepath=str(folder / "static.glb"), export_format="GLB", use_selection=True, export_animations=False, export_yup=True)
        points = np.empty(len(asset.data.vertices) * 3, np.float32)
        asset.data.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3)
        looks = {}
        if item["view"] == "auto":
            view, looks = best_view(scene, asset, points, folder)
        else:
            view = float(item["view"])
        camera = place_camera(scene, points, view, fill=item.get("fill", 0.8))
        light(scene)
        r = scene.render
        r.engine = "BLENDER_EEVEE"
        scene.eevee.taa_render_samples = 64
        r.resolution_x = r.resolution_y = 1024
        r.film_transparent = True
        scene.view_settings.view_transform = "Standard"
        r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGBA"
        r.filepath = str(folder / "cut.png")
        bpy.ops.render.render(write_still=True)
        (folder / "camera.json").write_text(json.dumps({"view": view, **camera, "looks": looks, "hidden_faces_removed": item["hidden_faces_removed"]}))
        background(folder, item)
        timing[item["name"]] = round(time.time() - start, 2)
    (work / "render.timing.json").write_text(json.dumps(timing))


def silhouette(points, azimuth, cells=96):
    """Area of the outline of the asset seen from this side, share of the square of its largest dimension."""
    import numpy as np

    a = math.radians(azimuth)
    x, y = points[:, 0] * math.cos(a) + points[:, 1] * math.sin(a), points[:, 2]
    size = float(np.ptp(points, axis=0).max())
    grid = np.zeros((cells, cells), bool)
    i = np.clip(((x - x.mean()) / size * 0.7 + 0.5) * cells, 0, cells - 1).astype(int)
    j = np.clip(((y - y.mean()) / size * 0.7 + 0.5) * cells, 0, cells - 1).astype(int)
    grid[i, j] = True
    return float(grid.mean()) / 0.49


def detail(scene, points, azimuth, folder):
    """How much there is to see from this side: the sum of the edges inside the outline of a small render (a face has more than a back)."""
    import bpy
    import numpy as np
    from PIL import Image

    before = set(bpy.data.objects)
    place_camera(scene, points, azimuth, 0.9)
    light(scene)
    r, path = scene.render, folder / "look.png"
    r.engine, scene.eevee.taa_render_samples = "BLENDER_EEVEE", 8
    r.resolution_x = r.resolution_y = 192
    r.film_transparent, scene.view_settings.view_transform = True, "Standard"
    r.image_settings.file_format, r.image_settings.color_mode, r.filepath = "PNG", "RGBA", str(path)
    bpy.ops.render.render(write_still=True)
    for obj in set(bpy.data.objects) - before:
        bpy.data.objects.remove(obj)
    pixels = np.asarray(Image.open(path).convert("RGBA")).astype(float) / 255
    path.unlink()
    solid = pixels[..., 3] > 0.99
    for _ in range(3):
        solid = solid & np.roll(solid, 1, 0) & np.roll(solid, -1, 0) & np.roll(solid, 1, 1) & np.roll(solid, -1, 1)
    edges = np.abs(np.diff(pixels[..., :3], axis=0, prepend=0)).sum(2) + np.abs(np.diff(pixels[..., :3], axis=1, prepend=0)).sum(2)
    return round(float((edges * solid).sum()), 1)


def best_view(scene, asset, points, folder):
    """The side with the largest outline (front or back of a person, flank of an animal), 25 degrees off it, whichever of the four such views shows
    the most detail: that is the one with the face. It does not matter which way the asset was exported."""
    areas = {az: silhouette(points, az) for az in range(0, 180, 15)}
    flat = max(areas, key=areas.get)
    looks = {(flat + turn + 180) % 360 - 180: 0 for turn in (-25, 25, 155, 205)}
    looks = {az: detail(scene, points, az, folder) for az in looks}
    return float(max(looks, key=looks.get)), looks


def drop_hidden(obj, rays=64):
    """Delete the faces nothing outside can see (sleeve linings, inner shells of generated meshes): the motion model leaves them behind as shards."""
    import bmesh
    import numpy as np
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    tree = BVHTree.FromBMesh(bm)
    k = np.arange(rays) + 0.5
    z, turn = 1 - 2 * k / rays, math.pi * (1 + 5**0.5) * k
    sphere = [Vector(v) for v in np.stack([np.sqrt(1 - z * z) * np.cos(turn), np.sqrt(1 - z * z) * np.sin(turn), z], 1)]
    epsilon, hidden = max(obj.dimensions) * 1e-4, []
    for face in bm.faces:
        if face.calc_area() < 1e-12:
            continue
        middle, normal = face.calc_center_median(), face.normal
        # two sided: generated meshes do not always point their normals outwards
        if not any(tree.ray_cast(middle + (normal if ray.dot(normal) > 0 else -normal) * epsilon, ray)[0] is None for ray in sphere):
            hidden.append(face)
    share = len(hidden) / max(1, len(bm.faces))
    if hidden and share < 0.6:
        bmesh.ops.delete(bm, geom=hidden, context="FACES")
        bm.to_mesh(obj.data)
    bm.free()
    return len(hidden) if share < 0.6 else 0


def place_camera(scene, points, azimuth, fill, elevation=8.0):
    import bpy
    import numpy as np
    from mathutils import Vector

    lo, hi = points.min(0), points.max(0)
    middle = (lo + hi) / 2
    radius = float(np.linalg.norm(points - middle, axis=1).max())
    data = bpy.data.cameras.new("Camera")
    data.lens, data.sensor_width = 60, 36
    camera = bpy.data.objects.new("Camera", data)
    scene.collection.objects.link(camera)
    a, e = math.radians(azimuth), math.radians(elevation)
    direction = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])
    side = np.array([math.cos(a), math.sin(a), 0])
    up = np.cross(direction, side)
    # as large as `fill` of the frame allows, from the outline and not the sphere
    flat = points - middle
    half = max(np.abs(flat @ side).max(), np.abs(flat @ up).max())
    distance = float(half / fill / math.tan(data.angle / 2) + radius * 0.3)
    where = middle + direction * distance
    camera.location = Vector(where)
    camera.rotation_euler = (Vector(middle) - Vector(where)).to_track_quat("-Z", "Y").to_euler()
    data.clip_start, data.clip_end = distance * 0.01, distance * 10
    scene.camera = camera
    return {"location": [float(v) for v in where], "target": [float(v) for v in middle], "distance": distance}


def light(scene):
    import bpy

    world = bpy.data.worlds.new("World")
    scene.world = world
    node = world.node_tree.nodes["Background"]
    node.inputs[0].default_value, node.inputs[1].default_value = (1, 1, 1, 1), 0.7
    camera = scene.camera
    for turn, energy in ((-35, 2.2), (50, 0.8)):
        sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
        sun.data.energy, sun.data.angle = energy, 0.4
        sun.rotation_euler = (math.radians(50), 0, camera.rotation_euler.z + math.radians(turn))
        scene.collection.objects.link(sun)


def background(folder, item):
    """A plain background the asset stands out from: white, or a blue grey when the asset itself is light."""
    import numpy as np
    from PIL import Image

    cut = Image.open(folder / "cut.png").convert("RGBA")
    pixels = np.asarray(cut).reshape(-1, 4).astype(float)
    solid = pixels[pixels[:, 3] > 200][:, :3]
    light = float((solid.min(1) > 200).mean())
    colours = {"white": (255, 255, 255), "grey": (150, 160, 172), "green": (60, 160, 90)}
    name = item["background"] if item["background"] != "auto" else ("grey" if light > 0.08 else "white")
    item["background_used"] = name
    picture = Image.new("RGBA", cut.size, (*colours[name], 255))
    picture.alpha_composite(cut)
    picture.convert("RGB").save(folder / "picture.png")


# ------------------------------------------------------------------ weights and video (torch)


def fetch(repo, revision, kind="model", patterns=None):
    from huggingface_hub import snapshot_download

    return snapshot_download(repo, revision=revision, repo_type=kind, allow_patterns=patterns, max_workers=16)


def stage_weights(items, work):
    from concurrent.futures import ThreadPoolExecutor

    start = time.time()
    used = sorted({i["model"] for i in items} & set(MODELS))
    wanted = [(MODELS[m]["repo"], MODELS[m]["revision"], "model", MODELS[m].get("files")) for m in used]
    if "h3" in used:
        wanted += [("MiniMaxAI/MiniMax-H3", "12253298adb81e36757eabebb81d2ba1c0cc70cc", "model", ["vae/*", "audio_vae/*", "tokenizer/*", "processor/*", "*scheduler/*", "*.json"]), H3_LORA[:2]]
    wanted += [(*AMV2_WEIGHTS, "model", ["config.json", "motion_diffusion_model/*", "mesh/*"]), ("facebook/dinov2-large", "47b73eefe95e8d44ec3623f8890bd894b6ea2d6c", "model", ["*.json", "*.safetensors"]),
               ("VAST-AI/TripoSG", "2c1c516d22d58db486a058d98d31bb6177344e06", "model", ["vae/*", "*.json"]), ("briaai/RMBG-1.4", "da1d078376e6691105a5530a374a010627fc60b5", "model", ["*.json", "*.py", "model.safetensors"]),
               (*AMV2_SPACE, "space", ["actionmeshv2/*", "triposg/*", "wheels/*"])]  # fmt: skip
    with ThreadPoolExecutor(8) as pool:
        folders = list(pool.map(lambda w: fetch(*w), wanted))
    (work / "folders.json").write_text(json.dumps({f"{w[2] if len(w) > 2 else 'model'}:{w[0]}": f for w, f in zip(wanted, folders)}))
    (work / "weights.timing.json").write_text(json.dumps({"download": round(time.time() - start, 2)}))


def sentence(item):
    """The prompt of the video: what moves, and that nothing else does."""
    if item["prompt"]:
        return item["prompt"]
    subject = item["subject"] or "the toy figure"
    place = {"white": "pure white", "grey": "flat blue-grey", "green": "flat green"}[item.get("background_used", "white")]
    text = (f"Full shot of {subject} on a seamless {place} studio background. {subject[0].upper() + subject[1:]} {item['motion'].rstrip('.')}, with large, clear, "
            "continuous movements at normal speed. The whole body stays in the frame, at the same place and at the same size. The camera is locked on a tripod: no camera "
            "movement, no zoom, one continuous shot. Even soft light. The empty background never changes. Smooth 3D animation of a solid toy, its shape and colours do not change.")  # fmt: skip
    return text + (" The movement ends exactly in the pose where it began." if item["end"] == "first" else "")


def stage_video(items, work):
    import torch
    from PIL import Image

    start, timing = time.time(), {"generate": {}}
    folders = json.loads((work / "folders.json").read_text())
    for model in sorted({i["model"] for i in items}):
        if model == "file":
            continue
        mine = [i for i in items if i["model"] == model]
        step, every, extra = MODELS[model]["grid"]
        requests, pictures = [], {}
        for item in mine:
            size = item["size"] // step * step
            pictures[item["name"]] = Image.open(work / item["name"] / "picture.png").convert("RGB").resize((size, size), Image.LANCZOS)
            requests.append((item["name"], sentence(item), pictures[item["name"]], item["end"] == "first", size))
        run = {"ltx23": ltx, "h3": h3, "wan5b": wan}[model](folders[f"model:{MODELS[model]['repo']}"], requests, timing)
        timing["load"] = round(time.time() - start, 2)
        for item, seed, folder in takes(mine, work):
            folder.mkdir(parents=True, exist_ok=True)
            begin = time.time()
            picture = pictures[item["name"]]
            frames = round((item["seconds"] * 24 - extra) / every) * every + extra
            video = run(item["name"], picture, picture.width, frames, seed, item)
            torch.cuda.synchronize()
            took = round(time.time() - begin, 2)
            timing["generate"][f"{item['name']}/s{seed}"] = took
            write_video(folder / "video.mp4", video, 24)
            print(f"[video] {item['name']} seed {seed}: {frames} frames in {took} s", flush=True)
        del run
        torch.cuda.empty_cache()
    for item, _, folder in takes([i for i in items if i["model"] == "file"], work):
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item["video"], folder / "video.mp4")
    timing["peak_gb"] = round(torch.cuda.max_memory_reserved() / 1e9, 1)
    (work / "video.timing.json").write_text(json.dumps(timing))


def ltx(folder, requests, timing):
    """LTX-2 family, distilled: 8 steps, first (and last) picture given. The text encoder leaves the GPU before the transformer comes."""
    import torch
    from diffusers import LTX2ConditionPipeline
    from diffusers.pipelines.ltx2.pipeline_ltx2_condition import LTX2VideoCondition
    from diffusers.pipelines.ltx2.utils import DISTILLED_SIGMA_VALUES

    kind = json.loads((Path(folder) / "model_index.json").read_text())["text_encoder"][1]
    start = time.time()
    encoder = getattr(__import__('transformers'), kind).from_pretrained(folder, subfolder="text_encoder", dtype=torch.bfloat16, device_map="cuda")
    pipe = LTX2ConditionPipeline.from_pretrained(folder, text_encoder=encoder, transformer=None, torch_dtype=torch.bfloat16)
    timing["load_text_encoder"] = round(time.time() - start, 2)
    start = time.time()
    with torch.inference_mode():
        texts = {p: [None if t is None else t.cpu() for t in pipe.encode_prompt(p, do_classifier_free_guidance=False, device="cuda")[:2]] for p in {r[1] for r in requests}}
        known = {r[0]: texts[r[1]] for r in requests}
    timing["encode_text"] = round(time.time() - start, 2)
    pipe.text_encoder = None
    del encoder
    import gc

    gc.collect()
    torch.cuda.empty_cache()
    from diffusers import LTX2VideoTransformer3DModel

    start = time.time()
    pipe.transformer = LTX2VideoTransformer3DModel.from_pretrained(folder, subfolder="transformer", torch_dtype=torch.bfloat16, device_map="cuda")
    pipe.to("cuda")
    pipe.set_progress_bar_config(disable=True)
    timing["load_transformer"] = round(time.time() - start, 2)

    def run(key, picture, size, frames, seed, item):
        conditions = [LTX2VideoCondition(frames=picture, index=0, strength=1.0)]
        if item["end"] == "first":
            conditions.append(LTX2VideoCondition(frames=picture, index=-1, strength=1.0))
        embeds, mask = known[key]
        with torch.inference_mode():
            return pipe(conditions=conditions, prompt_embeds=embeds.to("cuda"), prompt_attention_mask=mask.to("cuda"), width=size, height=size, num_frames=frames,
                        frame_rate=24.0, num_inference_steps=8, sigmas=DISTILLED_SIGMA_VALUES, guidance_scale=1.0, stg_scale=0.0, modality_scale=1.0, guidance_rescale=0.0,
                        audio_guidance_scale=1.0, audio_stg_scale=0.0, audio_modality_scale=1.0, audio_guidance_rescale=0.0, spatio_temporal_guidance_blocks=None,
                        generator=torch.Generator("cuda").manual_seed(seed), output_type="np", return_dict=False)[0][0]  # fmt: skip

    return run


def h3(folder, requests, timing):
    """MiniMax-H3 (pruned AdaLN) with a 4-step LoRA, run at 8 steps. The text encoder (52 GB) reads every request first and leaves; then 52 GB of
    transformer and decoders: 80 GB of GPU memory."""
    import gc

    import torch
    from diffusers.modular_pipelines import SequentialPipelineBlocks
    from diffusers.modular_pipelines.minimax_h3.modular_blocks_minimax_h3 import MiniMaxH3Blocks
    from diffusers.modular_pipelines.minimax_h3.modular_pipeline import MiniMaxH3ModularPipeline

    MiniMaxH3ModularPipeline.min_duration = property(lambda self: 1.0)

    class Part(SequentialPipelineBlocks):
        model_name = "minimax-h3"

    steps = dict(MiniMaxH3Blocks().get_workflow("fl2va").sub_blocks)
    cut = next(i for i, name in enumerate(steps) if name.startswith("text_encoder"))
    names = list(steps)
    start = time.time()
    text = Part.from_blocks_dict({n: steps[n] for n in names[: cut + 1]}).init_pipeline(folder)
    text.load_components(dtype=torch.bfloat16, trust_remote_code=True, device_map="cuda")
    timing["load_text_encoder"], start = round(time.time() - start, 2), time.time()
    known = {}
    for key, prompt, picture, last, size in requests:
        state = text(prompt=prompt, image=picture, height=size, width=size, **({"last_image": picture} if last else {}))
        known[key] = {k: state.get(k) for k in ("prompt_embeds", "text_token_tags")}
    timing["encode_text"], start = round(time.time() - start, 2), time.time()
    del text, state
    gc.collect()
    torch.cuda.empty_cache()
    pipe = Part.from_blocks_dict({n: steps[n] for i, n in enumerate(names) if i != cut}).init_pipeline(folder)
    pipe.load_components(dtype=torch.bfloat16, trust_remote_code=True)
    pipe.load_lora_weights(fetch(*H3_LORA[:2]), weight_name=H3_LORA[2])
    pipe.to("cuda")
    timing["load_transformer"] = round(time.time() - start, 2)

    def run(key, picture, size, frames, seed, item):
        last = {"last_image": picture} if item["end"] == "first" else {}
        return pipe(**known[key], image=picture, **last, height=size, width=size, num_frames=frames, num_inference_steps=item.get("steps", 8),
                    generator=torch.Generator().manual_seed(seed), output_type="np", output="videos")[0]  # fmt: skip

    return run


def wan(folder, requests, timing):
    """Wan 2.2 5B distilled to 3 steps (FastWan): fits a 24 GB GPU."""
    import torch
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline

    vae = AutoencoderKLWan.from_pretrained(folder, subfolder="vae", torch_dtype=torch.float32)
    pipe = WanImageToVideoPipeline.from_pretrained(folder, vae=vae, torch_dtype=torch.bfloat16, image_encoder=None, image_processor=None, transformer_2=None, expand_timesteps=True)
    pipe.enable_model_cpu_offload()
    pipe.set_progress_bar_config(disable=True)

    prompts = {r[0]: r[1] for r in requests}

    def run(key, picture, size, frames, seed, item):
        return pipe(image=picture, prompt=prompts[key], height=size, width=size, num_frames=frames, guidance_scale=1.0, num_inference_steps=item.get("steps", 5),
                    generator=torch.Generator("cuda").manual_seed(seed), output_type="np").frames[0]  # fmt: skip

    return run


def write_video(path, frames, fps):
    import av
    import numpy as np

    with av.open(str(path), "w") as file:
        stream = file.add_stream("libx264", rate=int(round(fps)))
        stream.height, stream.width, stream.pix_fmt = frames[0].shape[0], frames[0].shape[1], "yuv420p"
        stream.options = {"crf": "12"}
        for frame in frames:
            if frame.dtype != np.uint8:
                frame = (np.clip(frame, 0, 1) * 255).round().astype(np.uint8)
            for packet in stream.encode(av.VideoFrame.from_ndarray(np.ascontiguousarray(frame), format="rgb24")):
                file.mux(packet)
        for packet in stream.encode():
            file.mux(packet)


# ------------------------------------------------------------------ mesh (ActionMeshV2)


def remover(folder):
    """RMBG-1.4 through its own class: `AutoModel...(trust_remote_code)` breaks with the current transformers."""
    import importlib.util

    import torch
    from safetensors.torch import load_file

    package = Path("/tmp/animate4d/rmbg")
    shutil.copytree(folder, package, dirs_exist_ok=True)
    (package / "__init__.py").write_text("")
    spec = importlib.util.spec_from_file_location("rmbg", package / "__init__.py", submodule_search_locations=[str(package)])
    module = importlib.util.module_from_spec(spec)
    sys.modules["rmbg"] = module
    from rmbg.briarmbg import BriaRMBG
    from rmbg.MyConfig import RMBGConfig

    model = BriaRMBG(RMBGConfig())
    model.load_state_dict(load_file(package / "model.safetensors"))
    return model.to("cuda", torch.float32).eval()


def pin_last_frame(models, windows):
    """Give ActionMeshV2 the last pose too: the one of the asset, as in the video. Its sampler can already hold known frames; the pipeline uses that at the start only."""
    plain, seen = type(models.sampler).sample, {"window": 0}

    def sample(model, noise, video, known, known_values, pinned, progress=False):
        if seen["window"] == 0:
            seen["rest"] = known_values[:, 0].clone()
        seen["window"] += 1
        if seen["window"] == windows:
            known_values, pinned = known_values.clone(), pinned.clone()
            known_values[:, -1], pinned[:, -1] = seen["rest"], True
        return plain(models.sampler, model, noise, video, known, known_values, pinned, progress)

    models.sampler.sample = sample


def stage_mesh(items, work):
    import numpy as np
    import torch
    import trimesh

    start, timing = time.time(), {"animate": {}, "mask": {}}
    folders = json.loads((work / "folders.json").read_text())
    sys.path.insert(0, folders[f"space:{AMV2_SPACE[0]}"])
    import diffusers.models.normalization

    diffusers.models.normalization.LayerNorm = torch.nn.LayerNorm  # TripoSG's code imports it from there; diffusers moved it
    from actionmeshv2.pipeline import ActionMeshV2
    from actionmeshv2.representations.mesh.deformation import MeshDeformation
    from actionmeshv2.video import BackgroundRemover, load_frames, preprocess_frames

    models = ActionMeshV2(folders[f"model:{AMV2_WEIGHTS[0]}"], folders["model:facebook/dinov2-large"], folders["model:VAST-AI/TripoSG"], "mesh", "cuda")
    models.config.motion_dtype = torch.bfloat16
    models.load_models()
    mask = BackgroundRemover("cuda")
    mask._model = remover(folders["model:briaai/RMBG-1.4"])
    timing["load"] = round(time.time() - start, 2)
    for item, seed, folder in takes(items, work):
        begin = time.time()
        positions, faces, _ = read_static(work / item["name"] / "static.glb")
        turn = math.radians(item.get("turn", 0))  # only to test how much the model cares about the side the video shows
        spin = np.array([[math.cos(turn), 0, math.sin(turn)], [0, 1, 0], [-math.sin(turn), 0, math.cos(turn)]])
        frames = load_frames(str(folder / "video.mp4"), 0, item["stride"], item.get("max_frames"))
        whole = [mask(f) for f in frames]
        alphas = np.stack([np.asarray(f.getchannel("A").resize((256, 256))) for f in whole])
        frames = preprocess_frames(whole, mask)
        timing["mask"][f"{item['name']}/s{seed}"] = round(time.time() - begin, 2)
        begin = time.time()
        models.config.mesh.smoothing = item["smoothing"]
        models.config.mesh.deformation = MeshDeformation(num_joints=item["joints"])
        models.config.seed = item.get("motion_seed", 42)
        models.sampler.__dict__.pop("sample", None)
        if item["end"] == "first":
            pin_last_frame(models, 1 + max(0, math.ceil((len(frames) - 16) / 15)))
        result = models.animate(frames, trimesh.Trimesh(positions @ spin.T, faces, process=False))
        torch.cuda.synchronize()
        skin = result.skinning.cpu()
        rotations = np.einsum("ji,tmjk,kl->tmil", spin, skin.rotations.numpy().astype(np.float64), spin)
        np.savez(folder / "motion.npz", indices=skin.indices.numpy(), weights=skin.weights.numpy(), rest=skin.rest_positions.numpy() @ spin,
                 positions=(skin.positions.numpy() @ spin).astype(np.float32), rotations=rotations.astype(np.float32), alphas=alphas, fps=24 / item["stride"])  # fmt: skip
        timing["animate"][f"{item['name']}/s{seed}"] = round(time.time() - begin, 2)
        print(f"[mesh] {item['name']} seed {seed}: {len(frames)} frames, {len(positions)} vertices in {timing['animate'][item['name'] + f'/s{seed}']} s", flush=True)
    timing["peak_gb"] = round(torch.cuda.max_memory_reserved() / 1e9, 1)
    (work / "mesh.timing.json").write_text(json.dumps(timing))


# ------------------------------------------------------------------ finish (numpy): loop and GLB


def unpack(path):
    blob = Path(path).read_bytes()
    length = struct.unpack("<I", blob[12:16])[0]
    return json.loads(blob[20 : 20 + length]), blob[20 + length + 8 :]


def accessor(gltf, binary, index):
    import numpy as np

    a = gltf["accessors"][index]
    view = gltf["bufferViews"][a["bufferView"]]
    kind = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[a["componentType"]]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    offset, stride = view.get("byteOffset", 0) + a.get("byteOffset", 0), view.get("byteStride", 0)
    if stride and stride != kind().itemsize * width:
        rows = np.frombuffer(binary, np.uint8, offset=offset, count=stride * a["count"]).reshape(a["count"], stride)
        return rows[:, : kind().itemsize * width].copy().view(kind).reshape(-1, width)
    return np.frombuffer(binary, kind, count=a["count"] * width, offset=offset).reshape(-1, width)


def read_static(path):
    """All primitives of the asset as one mesh: positions, faces, and where each primitive starts."""
    import numpy as np

    gltf, binary = unpack(path)
    positions, faces, starts = [], [], []
    for mesh in gltf["meshes"]:
        for primitive in mesh["primitives"]:
            starts.append(sum(len(p) for p in positions))
            positions.append(accessor(gltf, binary, primitive["attributes"]["POSITION"]).astype(np.float64))
            faces.append(accessor(gltf, binary, primitive["indices"]).reshape(-1, 3).astype(np.int64) + starts[-1])
    return np.concatenate(positions), np.concatenate(faces), starts


def find_loop(positions, fps, shortest=0.8):
    """The two moments of the clip whose poses AND speeds are closest, at least `shortest` seconds apart. Returns first, last, gap (mean steps)."""
    import numpy as np

    x = positions - positions.mean(1, keepdims=True) * np.array([1, 0, 1])  # where it stands does not count
    speed = np.gradient(x, axis=0)
    step = np.linalg.norm(np.diff(x, axis=0), axis=2).mean() + 1e-9
    frames, best = len(x), None
    active = np.linalg.norm(x - x.mean(0), axis=2).mean()
    for i in range(2, frames - 2):
        for j in range(i + int(shortest * fps), frames - 1):
            gap = np.linalg.norm(x[i] - x[j], axis=1).mean() / step + 1.5 * np.linalg.norm(speed[i] - speed[j], axis=1).mean() / step
            span = np.linalg.norm(x[i:j] - x[i:j].mean(0), axis=2).mean() / (active + 1e-9)  # a loop without motion is worthless
            score = gap + (4 * max(0, 0.85 - span) if span > 0.5 else 1000) - 0.15 * (j - i) / fps
            if best is None or score < best[0]:
                best = (score, i, j, gap)
    return best[1], best[2], float(best[3])


def orthonormal(m):
    import numpy as np

    u, _, v = np.linalg.svd(m)
    sign = np.sign(np.linalg.det(u @ v))
    u[..., :, 2] *= sign[..., None]
    return u @ v


def one_way(motion):
    """Steps played backwards look wrong, a nod does not."""
    return any(word in motion.lower() for word in ("walk", "run", "march", "step", "trot", "gallop", "crawl", "jump", "swim", "fl"))


def ping_pong(positions, rotations, fps):
    """A gesture that never comes back to where it began plays forwards, then backwards; its still ends are cut."""
    import numpy as np

    step = np.linalg.norm(np.diff(positions, axis=0), axis=2).mean(1)
    moving = np.flatnonzero(step > 0.2 * np.percentile(step, 90))
    i, j = int(moving[0]), int(moving[-1]) + 1
    order = [*range(i, j + 1), *range(j - 1, i - 1, -1)]
    return positions[order], rotations[order], {"kind": "pingpong", "from": i, "to": j, "gap": 0.0, "seconds": round((len(order) - 1) / fps, 2)}


def make_loop(positions, rotations, fps, in_place, back_and_forth=1e9, blend=6):
    """Cut the clip at its best pair of poses and melt the end into the frames before the start, so that it repeats without a jump."""
    import numpy as np

    i, j, gap = find_loop(positions, fps)
    if gap > back_and_forth:
        return ping_pong(positions, rotations, fps)
    p, r = positions[i : j + 1].astype(np.float64).copy(), rotations[i : j + 1].astype(np.float64).copy()
    length = j - i
    if in_place:  # what is left of a drift over the ground is spread over the loop
        drift = (p[-1] - p[0]).mean(0) * np.array([1, 0, 1])
        p -= np.linspace(0, 1, length + 1)[:, None, None] * drift
    b = min(blend, i, length // 3)
    shift = (p[0] - positions[i]).mean(0)
    for k in range(1, b + 1):
        t = k / b
        t = t * t * (3 - 2 * t)
        before = positions[i - b + k] + shift
        p[length - b + k] = (1 - t) * p[length - b + k] + t * before
        r[length - b + k] = orthonormal((1 - t) * r[length - b + k] + t * rotations[i - b + k])
    p[-1], r[-1] = p[0], r[0]
    return p, r, {"kind": "cut", "from": i, "to": j, "gap": round(gap, 2), "blend": b, "seconds": round(length / fps, 2)}


def close(positions, rotations, over=8):
    """The clip already ends where it began: the small gap that is left goes into its last frames."""
    import numpy as np

    p, r = positions.astype(np.float64).copy(), rotations.astype(np.float64).copy()
    gap = float(np.linalg.norm(p[-1] - p[0], axis=1).mean() / (np.linalg.norm(np.diff(p, axis=0), axis=2).mean() + 1e-9))
    over = min(over, len(p) // 3)
    delta = p[0] - p[-1]
    for k in range(1, over + 1):
        t = k / over
        t = t * t * (3 - 2 * t)
        p[k - over - 1] += t * delta
        r[k - over - 1] = orthonormal((1 - t) * r[k - over - 1] + t * r[0])
    p[-1], r[-1] = p[0], r[0]
    return p, r, {"kind": "closed", "from": 0, "to": len(p) - 1, "gap": round(gap, 2), "blend": over}


def write_glb(source, target, motion, positions, rotations, fps, name):
    """The asset's own GLB plus a skin: a still root and one free joint per ActionMeshV2 joint."""
    import numpy as np
    from scipy.spatial.transform import Rotation

    gltf, binary = unpack(source)
    chunks = [binary.ljust((len(binary) + 3) // 4 * 4, b"\0")]
    size = len(chunks[0])

    def add(array, kind, bounds=False, target_=None):
        nonlocal size
        data = np.ascontiguousarray(array).tobytes()
        view = {"buffer": 0, "byteOffset": size, "byteLength": len(data)}
        if target_:
            view["target"] = target_
        gltf["bufferViews"].append(view)
        entry = {"bufferView": len(gltf["bufferViews"]) - 1, "componentType": {"f": 5126, "u": 5123}[array.dtype.kind], "count": len(array), "type": kind}
        if bounds:
            entry["min"], entry["max"] = [float(array.min())], [float(array.max())]
        gltf["accessors"].append(entry)
        chunks.append(data + b"\0" * (-len(data) % 4))
        size += len(chunks[-1])
        return len(gltf["accessors"]) - 1

    rest = motion["rest"].astype(np.float32)
    joints = np.concatenate([motion["indices"] + 1, np.zeros((len(motion["indices"]), 1), int)], 1)
    weights = np.concatenate([motion["weights"], np.clip(1 - motion["weights"].sum(1, keepdims=True), 0, 1)], 1).astype(np.float64)
    order = np.argsort(-weights, 1, kind="stable")[:, :4]
    joints, weights = np.take_along_axis(joints, order, 1).astype(np.uint16), np.take_along_axis(weights, order, 1)
    weights = (weights / weights.sum(1, keepdims=True)).astype(np.float32)
    first = 0
    for mesh in gltf["meshes"]:
        for primitive in mesh["primitives"]:
            count = gltf["accessors"][primitive["attributes"]["POSITION"]]["count"]
            primitive["attributes"]["JOINTS_0"] = add(joints[first : first + count], "VEC4", target_=34962)
            primitive["attributes"]["WEIGHTS_0"] = add(weights[first : first + count], "VEC4", target_=34962)
            first += count
    root = len(gltf["nodes"])
    nodes = list(range(root + 1, root + 1 + len(rest)))
    gltf["nodes"].append({"name": "joints", "children": nodes})
    gltf["nodes"] += [{"name": f"j{m}", "translation": [float(v) for v in p]} for m, p in enumerate(rest)]
    gltf["scenes"][gltf.get("scene", 0)]["nodes"].append(root)
    inverse = np.tile(np.eye(4, dtype=np.float32), (len(rest) + 1, 1, 1))
    inverse[1:, 3, :3] = -rest
    gltf["skins"] = [{"joints": [root, *nodes], "inverseBindMatrices": add(inverse.reshape(-1, 16), "MAT4"), "skeleton": root}]
    for node in gltf["nodes"][:root]:
        if "mesh" in node:
            node["skin"] = 0
    times = add(np.arange(len(positions), dtype=np.float32) / np.float32(fps), "SCALAR", bounds=True)
    quaternions = Rotation.from_matrix(orthonormal(rotations.astype(np.float64)).reshape(-1, 3, 3)).as_quat().reshape(*rotations.shape[:2], 4)
    for t in range(1, len(quaternions)):
        quaternions[t] *= np.where((quaternions[t] * quaternions[t - 1]).sum(-1, keepdims=True) < 0, -1, 1)
    samplers, channels = [], []
    for m, node in enumerate(nodes):
        for path, values, kind in (("translation", positions[:, m], "VEC3"), ("rotation", quaternions[:, m], "VEC4")):
            channels.append({"sampler": len(samplers), "target": {"node": node, "path": path}})
            samplers.append({"input": times, "output": add(values.astype(np.float32), kind), "interpolation": "LINEAR"})
    gltf["animations"] = [{"name": name, "samplers": samplers, "channels": channels}]
    gltf["buffers"][0]["byteLength"] = size
    head = json.dumps(gltf, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    body = b"".join(chunks)
    Path(target).write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(head) + 8 + len(body)) + struct.pack("<I4s", len(head), b"JSON") + head
                             + struct.pack("<I4s", len(body), b"BIN\0") + body)  # fmt: skip


def stage_finish(items, work):
    import numpy as np

    timing = {}
    for item, seed, folder in takes(items, work):
        start = time.time()
        motion = dict(np.load(folder / "motion.npz"))
        fps, name = float(motion["fps"]), item["clip"] or "_".join("".join(c if c.isalpha() else " " for c in item["motion"].lower()).split()[:2]) or "motion"
        numbers = {"frames": len(motion["positions"]), "fps": fps}
        source = work / item["name"] / "static.glb"
        write_glb(source, folder / "raw.glb", motion, motion["positions"], motion["rotations"], fps, name)
        positions, rotations = motion["positions"], motion["rotations"]
        if item["loop"] in ("auto", "cut") and item["end"] == "first":
            positions, rotations, numbers["loop"] = close(positions, rotations)
        elif item["loop"] in ("auto", "cut"):
            positions, rotations, numbers["loop"] = make_loop(positions, rotations, fps, item["in_place"], 5 if item["loop"] == "auto" and not one_way(item["motion"]) else 1e9)
        elif item["loop"] == "pingpong":
            positions, rotations, numbers["loop"] = ping_pong(positions, rotations, fps)
        numbers["loop_frames"] = len(positions)
        write_glb(source, folder / "animated.glb", motion, positions, rotations, fps, name)
        x = motion["positions"]
        size = float(np.ptp(motion["rest"], axis=0).max())
        numbers |= {
            "megabytes": round((folder / "animated.glb").stat().st_size / 1e6, 2), "asset_megabytes": round(source.stat().st_size / 1e6, 2),
            "vertices": len(motion["indices"]), "joints": len(motion["rest"]),
            # how far the joints move from their mean, and how much of the speed changes direction from one frame to the next
            "motion": round(float(np.linalg.norm(x - x.mean(0), axis=2).mean() / size), 4),
            "jitter": round(float(np.linalg.norm(np.diff(x, 2, axis=0), axis=2).mean() / (np.linalg.norm(np.diff(x, axis=0), axis=2).mean() + 1e-9)), 3),
        }  # fmt: skip
        (folder / "numbers.json").write_text(json.dumps(numbers))
        timing[f"{item['name']}/s{seed}"] = round(time.time() - start, 2)
    (work / "finish.timing.json").write_text(json.dumps(timing))


# ------------------------------------------------------------------ judge (Blender): the mesh next to the video


def stage_judge(items, work):
    """sheet.jpg: the video, the mesh from the same camera, the mesh from the other side, then the loop from a third side (last frame = first)."""
    import bpy
    import numpy as np
    from PIL import Image

    cell, columns, timing = 256, 9, {}
    for item, seed, folder in takes(items, work):
        start = time.time()
        camera = json.loads((work / item["name"] / "camera.json").read_text())
        numbers = json.loads((folder / "numbers.json").read_text())
        alphas = np.load(folder / "motion.npz")["alphas"]
        rows = [video_cells(folder / "video.mp4", item["stride"], len(alphas), columns, cell)]
        for file, views in (("raw.glb", (0, 100)), ("animated.glb", (-50,))):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            scene = bpy.context.scene
            scene.render.fps = int(round(numbers["fps"]))
            begin = time.time()
            bpy.ops.import_scene.gltf(filepath=str(folder / file))
            numbers["blender_import_s"] = round(time.time() - begin, 2)
            mesh = next(o for o in scene.objects if o.type == "MESH" and not o.name.startswith("Icosphere"))
            for o in scene.objects:
                if o.type != "MESH" or o != mesh:
                    o.hide_render = True
            points = np.empty(len(mesh.data.vertices) * 3, np.float32)
            mesh.data.vertices.foreach_get("co", points)
            place_camera(scene, points.reshape(-1, 3), 0, 0.6)
            r = scene.render
            r.engine, scene.eevee.taa_render_samples = "BLENDER_EEVEE", 8
            r.resolution_x = r.resolution_y = cell
            scene.view_settings.view_transform = "Standard"
            r.film_transparent = True
            r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGBA"
            total = numbers["frames"] if file == "raw.glb" else numbers["loop_frames"]
            for view in views:
                look(scene, camera, view)
                if not any(o.type == "LIGHT" for o in scene.objects):
                    light(scene)
                cells, overlaps = [], []
                for k in range(columns):
                    t = round(k * (total - 1) / (columns - 1))
                    begin = time.time()
                    scene.frame_set(t + int(bpy.context.scene.frame_start * 0))
                    numbers["frame_set_ms"] = round((time.time() - begin) * 1000)
                    r.filepath = str(folder / "cell.png")
                    bpy.ops.render.render(write_still=True)
                    tile = Image.open(folder / "cell.png").convert("RGBA")
                    if file == "raw.glb" and view == 0:
                        a, b = np.asarray(tile)[..., 3] > 100, np.asarray(Image.fromarray(alphas[t]).resize((cell, cell))) > 100
                        overlaps.append(float((a & b).sum() / max((a | b).sum(), 1)))
                    white = Image.new("RGBA", tile.size, (225, 230, 236, 255))
                    white.alpha_composite(tile)
                    cells.append(white.convert("RGB"))
                if overlaps:
                    numbers["overlap"], numbers["overlap_worst"] = round(float(np.mean(overlaps)), 3), round(min(overlaps), 3)
                rows.append(cells)
            if file == "animated.glb":
                clip(scene, folder, total, numbers["fps"], mesh)
        sheet = Image.new("RGB", (columns * cell, len(rows) * cell))
        for y, row in enumerate(rows):
            for x, tile in enumerate(row):
                sheet.paste(tile, (x * cell, y * cell))
        sheet.save(folder / "sheet.jpg", quality=88)
        (folder / "numbers.json").write_text(json.dumps(numbers))
        print("[judge]", item["name"], seed, json.dumps(numbers), flush=True)
        timing[f"{item['name']}/s{seed}"] = round(time.time() - start, 2)
    (work / "judge.timing.json").write_text(json.dumps(timing))


def look(scene, camera, turn):
    from mathutils import Matrix, Vector

    middle = Vector(camera["target"])
    where = middle + Matrix.Rotation(math.radians(turn), 3, "Z") @ (Vector(camera["location"]) - middle)
    obj = scene.camera
    obj.data.lens = 60
    obj.location = where
    obj.rotation_euler = (middle - where).to_track_quat("-Z", "Y").to_euler()
    obj.data.clip_start, obj.data.clip_end = camera["distance"] * 0.01, camera["distance"] * 10


def clip(scene, folder, total, fps, mesh):
    """preview.mp4: the loop, three times."""
    r = scene.render
    r.resolution_x = r.resolution_y = 384
    r.film_transparent = False
    frames = folder / "clip"
    frames.mkdir(exist_ok=True)
    for t in range(total - 1):
        scene.frame_set(t)
        r.filepath = str(frames / f"{t:04d}.png")
        import bpy

        bpy.ops.render.render(write_still=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "2", "-framerate", str(fps), "-i", str(frames / "%04d.png"), "-c:v", "libx264", "-crf", "20",
                    "-pix_fmt", "yuv420p", str(folder / "preview.mp4")], check=True)  # fmt: skip


def video_cells(path, stride, total, columns, cell):
    import cv2
    from PIL import Image

    capture, frames = cv2.VideoCapture(str(path)), []
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        frames.append(frame)
    frames = frames[::stride][:total]
    return [Image.fromarray(cv2.cvtColor(frames[round(k * (len(frames) - 1) / (columns - 1))], cv2.COLOR_BGR2RGB)).resize((cell, cell)) for k in range(columns)]


# ------------------------------------------------------------------


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--asset", help="GLB, upright; which way it faces does not matter")
    parser.add_argument("--motion", help='what it does: "walks in place", "waves hello"')
    parser.add_argument("--subject", default="", help='what it is, for the video model: "a small orange robot"')
    parser.add_argument("--out", default="animated")
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    parser.add_argument("--set", nargs="*", default=[], metavar="KEY=VALUE", help=f"any of {', '.join(DEFAULTS)}")
    parser.add_argument("--items", help="JSON list, several assets and motions in one job")
    parser.add_argument("--flavor", default="rtx-pro-6000", choices=PRICES)
    parser.add_argument("--timeout", default="30m")
    parser.add_argument("--bucket", default="", help="user/bucket/folder that carries the files of the job")
    parser.add_argument("--run", default="")
    parser.add_argument("--volume", action="append", default=[], help="passed to hf jobs run -v")
    parser.add_argument("--label", action="append", default=[])
    parser.add_argument("--detach", action="store_true")
    parser.add_argument("--here", action="store_true", help="this machine is the GPU machine")
    parser.add_argument("--stage", choices=["render", "weights", "video", "mesh", "finish", "judge"])
    parser.add_argument("--work", type=Path)
    args = parser.parse_args(argv)
    if args.items:
        items = json.loads(Path(args.items).read_text())
    else:
        extra = {k: json.loads(v) if v[:1] in "0123456789[tf-" and v not in ("free", "first", "file") else v for k, v in (s.split("=", 1) for s in args.set)}
        items = [{"name": Path(args.asset).stem, "asset": args.asset, "motion": args.motion, "subject": args.subject, "seeds": args.seeds, **extra}]
    if args.stage:
        globals()[f"stage_{args.stage}"](items, args.work)
        if args.stage == "render":  # what was chosen for each asset goes on with it
            Path(args.items).write_text(json.dumps(items))
    elif args.here:
        here(args, items)
    else:
        if not args.bucket:
            sys.exit("--bucket user/bucket/folder: where the job reads the asset and writes the result")
        launch(args, items)


if __name__ == "__main__":
    main()
