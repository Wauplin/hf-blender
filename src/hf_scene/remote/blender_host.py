"""Runs inside Blender (`blender -b --python blender_host.py -- <in fd> <out fd>`).

Reads one JSON command per line and answers with one JSON line, so that a single Blender process renders many frames:
    {"cmd": "load", "shot": {...}, "folder": ".../src", "allow_cpu": false}  -> {"ok": true, "info": {...}}
    {"cmd": "render", "frame": 12, "path": "/tmp/x.png"}                     -> {"ok": true, "seconds": 1.9}
Errors come back as {"ok": false, "kind": "...", "error": "..."}. Kind `scene` (the scene is wrong: trying again is
useless), `gpu` (this machine is wrong) or `render` (this frame failed).
"""

import contextlib
import faulthandler
import importlib
import importlib.util
import json
import os
import random
import re
import sys
import time
import traceback
from pathlib import Path

import bpy

from hf_scene.remote import frame_range, meshes, physics, picture, shipped, view

STUCK_SECONDS = 60
PRINTED_LINES = 100  # of build(ctx), kept for whoever launched the job
ENGINES = {"cycles": "CYCLES", "eevee": "BLENDER_EEVEE"}
PLAIN_SIZE = (1920, 1080)  # for which a script frames its scene when it does not say


class SceneError(Exception):
    """The scene cannot be rendered as it is. The message is for the person who wrote it."""


class GpuError(Exception):
    """No usable GPU on this machine."""


class Tee:
    """Sends what a script prints to the log, and keeps it for whoever launched the job."""

    def __init__(self, stream):
        self.stream, self.kept = stream, []

    def write(self, text: str) -> int:
        self.kept.append(text)
        return self.stream.write(text)

    def flush(self) -> None:
        self.stream.flush()

    def lines(self, last: int) -> list[str]:
        return [line for line in "".join(self.kept).splitlines() if line.strip()][-last:]


class Context:
    """What `build(ctx)` receives. A shot may replace it with its own (`context` in the shot)."""

    def __init__(self, shot: dict, folder: Path):
        self.name = shot.get("seed", shot["name"])  # the pictures of a scene show the same one, whatever their size
        self.scene = scene = bpy.context.scene
        self.opened = bool(shot.get("base"))  # the script starts from a .blend: what nobody asks is what that says
        first, last = shot["frames"] or ((scene.frame_start, scene.frame_end) if self.opened else (1, 120))
        size = {"width": scene.render.resolution_x, "height": scene.render.resolution_y, "fps": scene.render.fps}
        settings = {**(size if self.opened else {}), **shot["defaults"], **shot["settings"]}
        self.fps = settings["fps"]
        self.frame_start, self.frame_end = first, last
        self.frames = last - first + 1
        self.duration = self.frames / self.fps  # seconds
        self.width, self.height = settings["width"], settings["height"]
        self.params = shot["params"]
        self.root = folder  # folder of the scene file
        self.assets = folder / "assets" if (folder / "assets").is_dir() else folder
        self.rng = random.Random(self.name)  # same scene on every worker: never use unseeded randomness

    def frame(self, seconds: float) -> int:
        """Frame number at `seconds` from the start of the shot, to place keyframes."""
        return self.frame_start + round(seconds * self.fps)

    def asset(self, name: str) -> Path:
        """A file of assets/, or the model that `hf scene assets` made: ctx.asset("lamp") is assets/lamp/lamp.glb."""
        for path in (self.root / "assets" / name / f"{name}.glb", self.root / "assets" / name, self.root / name):
            if path.is_file():
                return path
        raise FileNotFoundError(f"no asset {name!r} next to the scene: give its file with --assets")


# ---- loading


def load(shot: dict, folder: Path, allow_cpu: bool, measured: bool = False) -> dict:
    """`measured`: somebody opened this scene before and has its record (kit.record), which can take seconds."""
    if record := sys.modules.get("hf_scene.kit.record"):
        record.clear()
    printed, own_range, script, wish = [], None, shot["source"].endswith(".py"), shot.get("picture")
    if blend := shot.get("base") or (None if script else shot["source"]):
        bpy.ops.wm.open_mainfile(filepath=str(folder / blend), load_ui=False)
        if shot["scene"]:
            if shot["scene"] not in bpy.data.scenes:
                raise SceneError(f"No scene named {shot['scene']!r}. Scenes: {', '.join(bpy.data.scenes.keys())}.")
            bpy.context.window.scene = bpy.data.scenes[shot["scene"]]
        own_range = None if script else [bpy.context.scene.frame_start, bpy.context.scene.frame_end]
        for repaired in shipped.relink():
            print("relinked", repaired, flush=True)
        framed = picture.size_of(bpy.context.scene)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        apply_settings(bpy.context.scene, shot["defaults"])
        framed = PLAIN_SIZE
    if script:
        apply_settings(bpy.context.scene, shot["settings"])
        if "remote/frame_range.py" in shot.get("package", ()):
            frame_range.give(bpy.context.scene, shot["frames"])
        with contextlib.redirect_stdout(Tee(sys.stdout)) as tee:
            run_script(shot, folder)
        shipped.relink()  # what the script took from another .blend
        printed = tee.lines(PRINTED_LINES)
        framed = own_size(bpy.context.scene, shot) or framed
    scene = bpy.context.scene
    own = picture.own_settings(scene, shot["settings"]) if wish else {}
    apply_settings(scene, shot["settings"])
    if shot["frames"]:
        scene.frame_start, scene.frame_end = shot["frames"]
    prepare_output(scene)
    if wish:
        picture.find_camera(scene, wish)
    check_scene(scene, shot)
    made_of = None if measured else read_record(shot, scene)
    draft = make_draft(scene, shot["look"]) if shot.get("look") else None
    device = select_device(scene, allow_cpu)
    asked = picture.prepare(scene, wish, framed, (shot["only"] or [scene.frame_current])[0]) if wish else None
    visible = shot["only"] or list(range(scene.frame_start, scene.frame_end + 1, shot.get("step", 1)))
    return {
        "frames": [scene.frame_start, scene.frame_end],
        "device": device,
        "blender": bpy.app.version_string,
        "engine": scene.render.engine,
        "width": scene.render.resolution_x * scene.render.resolution_percentage // 100,
        "height": scene.render.resolution_y * scene.render.resolution_percentage // 100,
        "fps": round(scene.render.fps / scene.render.fps_base, 3),
        "percentage": scene.render.resolution_percentage,
        "samples": (draft and draft["samples"])
        or (scene.cycles.samples if scene.render.engine == "CYCLES" else scene.eevee.taa_render_samples),
        "look": draft and draft["look"],
        "camera": scene.camera.name if scene.camera else "chosen by markers",
        "own_range": own_range,  # what a .blend says, whatever --frames asks
        "warnings": physics.unbaked(scene) + meshes.remeshed(scene, visible) + view.hidden(scene, visible) + view.bent(scene),
        "printed": printed + [f"draft: {note}" for note in (draft or {}).get("notes", [])],
    } | ({"picture": {**asked, "own": own}} if asked else {}) | ({"made_of": made_of} if made_of else {})


def read_record(shot: dict, scene) -> dict | None:
    """What the script wrote down with kit.record, measured on the finished scene. A scene that is not what was given is not rendered."""
    record = sys.modules.get("hf_scene.kit.record")
    if not record or (shot.get("picture") or {}).get("lookup"):
        return None
    try:
        return record.read(shot["only"] or range(scene.frame_start, scene.frame_end + 1, shot.get("step", 1)))
    except record.Mismatch as error:
        raise SceneError(str(error)) from None


def own_size(scene, shot: dict) -> tuple[int, int] | None:
    """The size that a script gave its scene, when it is not the one that was asked."""
    now, asked = picture.size_of(scene), {**shot["defaults"], **shot["settings"]}
    return now if now != (asked.get("width"), asked.get("height")) else None


def make_draft(scene, look: dict) -> dict:
    """The raw look: engine and samples are its own from here on."""
    from hf_scene.remote.raw import make_raw

    if short := look.get("short_side"):  # never larger than the scene
        render = scene.render
        size = [side * render.resolution_percentage / 100 for side in (render.resolution_x, render.resolution_y)]
        factor = min(1.0, short / min(size))
        render.resolution_x, render.resolution_y = (round(side * factor / 2) * 2 for side in size)
        render.resolution_percentage = 100
    name, why = look["name"], []
    if name == "auto":
        name, counted = "cycles", geometry()
        if scene.render.engine == "BLENDER_EEVEE":
            name = "eevee"
        elif any(counted[what] >= limit for what, limit in HEAVY.items()):
            name, why = (
                "eevee",
                ["look eevee: so much geometry takes Cycles seconds per frame, light and metal are less exact"],
            )
            if counted["instances"] >= CROWD:
                why.append(f"{counted['instances']} instances: --flavor cpu-upgrade is cheaper for this scene")
    report = make_raw(scene, name, look.get("samples"))
    return {**report, "notes": why + report["notes"]}


# From which point Cycles needs 2 to 15 times longer than EEVEE for a raw frame: preparing the scene takes all the time.
# Measured on the shots of examples/films, see benchmarks/data/draft_films.json.
HEAVY = {"instances": 1000, "meshes": 300, "vertices": 600_000}
CROWD = 20_000


def geometry() -> dict:
    """What Blender prepares for each frame, modifiers and instances included."""
    objects = instances = vertices = 0
    seen = set()
    for instance in bpy.context.evaluated_depsgraph_get().object_instances:
        instances += 1
        data = instance.object.data
        if instance.object.type == "MESH" and data and data.as_pointer() not in seen:
            seen.add(data.as_pointer())
            vertices += len(data.vertices)
            objects += 1
    return {"instances": instances, "meshes": objects, "vertices": vertices}


def run_script(shot: dict, folder: Path, function: str = "build", out: Path | None = None) -> None:
    """Execute the scene file, then its `build(ctx)` if it has one. `hf scene bake` calls `bake(ctx)` instead."""
    path = folder / shot["source"]
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location("scene_" + re.sub(r"\W", "_", shot["key"]), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if build := getattr(module, function, None):
        context = Context(shot, folder)
        context.out = out  # where bake(ctx) writes, None in build(ctx)
        if shot["context"]:
            name, _, maker = shot["context"].partition(":")
            context = getattr(importlib.import_module(name), maker)(context)
        build(context)


def apply_settings(scene, settings: dict) -> None:
    """Only touches what `settings` names."""
    render, cycles = scene.render, scene.cycles
    if "engine" in settings:
        render.engine = ENGINES[settings["engine"]]
    if "width" in settings:
        render.resolution_x, render.resolution_percentage = settings["width"], 100
    if "height" in settings:
        render.resolution_y, render.resolution_percentage = settings["height"], 100
    if "scale" in settings:
        render.resolution_percentage = settings["scale"]
    if "fps" in settings:
        render.fps, render.fps_base = settings["fps"], 1.0
    if "samples" in settings:
        cycles.samples = settings["samples"]
        scene.eevee.taa_render_samples = settings["samples"]
    if "noise_threshold" in settings:
        cycles.use_adaptive_sampling = settings["noise_threshold"] > 0
        if settings["noise_threshold"] > 0:
            cycles.adaptive_threshold = settings["noise_threshold"]
    if "denoiser" in settings:
        cycles.use_denoising = settings["denoiser"] != "none"
        if settings["denoiser"] == "oidn":
            cycles.denoiser, cycles.denoising_use_gpu = "OPENIMAGEDENOISE", True
        elif settings["denoiser"] == "optix":
            cycles.denoiser = "OPTIX"
    image = render.image_settings
    if "format" in settings:
        image.media_type = "IMAGE"
        image.file_format = {"png": "PNG", "jpg": "JPEG", "exr": "OPEN_EXR"}[settings["format"]]
    if "color_depth" in settings and image.file_format == "PNG":
        image.color_depth = str(settings["color_depth"])


def prepare_output(scene) -> None:
    """One image file per frame, whatever the scene was saved with, and data kept in memory between frames."""
    render, image = scene.render, scene.render.image_settings
    if image.media_type != "IMAGE":
        image.media_type = "IMAGE"
    if image.file_format not in ("PNG", "JPEG", "OPEN_EXR"):
        image.file_format = "PNG"
    if image.file_format == "PNG":
        image.compression = 15
    elif image.file_format == "JPEG":
        image.quality = 95
    render.use_file_extension = False
    render.use_persistent_data = True
    # Above tile_size squared pixels (2048 by default, so at 4K), Cycles renders in tiles that go through the disk: 2 s
    # more per frame, for 0.1 GB of GPU memory saved. use_auto_tile = False does not prevent it. See docs/hardware.md.
    scene.cycles.tile_size = max(scene.cycles.tile_size, 4096)
    render.use_overwrite, render.use_placeholder = True, False


def check_scene(scene, shot: dict) -> None:
    if shot["camera"]:
        camera = bpy.data.objects.get(shot["camera"])
        if not camera or camera.type != "CAMERA":
            cameras = [o.name for o in bpy.data.objects if o.type == "CAMERA"]
            raise SceneError(f"No camera named {shot['camera']!r}. Cameras: {', '.join(cameras) or 'none'}.")
        scene.camera = camera
        for marker in scene.timeline_markers:
            marker.camera = None  # camera switches of the timeline would win over the choice
    if not scene.camera and not any(marker.camera for marker in scene.timeline_markers):
        cameras = [o.name for o in scene.objects if o.type == "CAMERA"]
        hint = f"Choose one with --camera: {', '.join(cameras)}." if cameras else "Add one and set scene.camera."
        raise SceneError(f"The scene has no active camera. {hint}")
    if scene.render.engine not in ENGINES.values():
        raise SceneError(f"Engine {scene.render.engine} is not supported: use --engine cycles or eevee.")
    if scene.frame_start > scene.frame_end:
        raise SceneError(f"The frame range of the scene is empty ({scene.frame_start}-{scene.frame_end}).")
    if missing := missing_files():
        listed = "\n".join(f"  {path}" for path in missing[:20])
        raise SceneError(
            f"{len(missing)} external file(s) of the scene are missing:\n{listed}\n"
            "Send them with --assets <file or folder> (kept at the same place relative to the scene file), or pack them "
            "in Blender: File > External Data > Pack Resources."
        )


def missing_files() -> list[str]:
    """External files that the scene uses and that do not exist. Paths relative to the .blend start with //."""

    def absolute(path: str) -> str:
        return os.path.normpath(bpy.path.abspath(path))

    unused = {
        absolute(item.filepath) for items in (bpy.data.images, bpy.data.fonts) for item in items if not item.users
    }
    for modifier in (m for o in bpy.data.objects for m in o.modifiers if m.type == "OCEAN" and not m.is_cached):
        unused.add(absolute(modifier.filepath))  # where it would be baked, never read otherwise
    unused |= {absolute(lib.filepath) for lib in bpy.data.libraries if not shipped.missing_from(lib)}
    missing = []
    for path in sorted(set(bpy.utils.blend_paths(absolute=True, packed=False, local=False))):
        if not path or path.startswith("<") or os.path.normpath(path) in unused:
            continue
        pattern = re.sub(r"<UDIM>|<UVTILE>|#+", "*", os.path.basename(path))
        folder = Path(os.path.normpath(os.path.dirname(path)))
        found = any(folder.glob(pattern)) if "*" in pattern else Path(path).exists()
        if not found:
            missing.append(bpy.path.relpath(path) if bpy.data.filepath else path)
    return missing


# ---- devices


def select_device(scene, allow_cpu: bool) -> str:
    """Use the GPU, whatever the scene says. Never fall back to the CPU silently: it is 10 to 50 times slower."""
    if scene.render.engine != "CYCLES":
        name = gl_renderer()
        if not allow_cpu and re.search("llvmpipe|softpipe|lavapipe|swiftshader", name, re.IGNORECASE):
            raise GpuError(f"EEVEE would render in software on this machine ({name}).")
        return f"EEVEE {name}"
    preferences = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            preferences.compute_device_type = kind
        except TypeError:  # this build of Blender does not know the backend
            continue
        preferences.refresh_devices()
        for device in preferences.devices:
            device.use = device.type == kind
        if names := [device.name for device in preferences.devices if device.use]:
            scene.cycles.device = "GPU"
            scene.cycles.denoising_use_gpu = True  # same result as on the CPU, up to 10 times faster
            if kind != "OPTIX" and scene.cycles.denoiser == "OPTIX":
                scene.cycles.denoiser = "OPENIMAGEDENOISE"
            return f"{kind} {', '.join(names)}"
    if not allow_cpu:
        raise GpuError("Cycles found no OPTIX or CUDA device: it would render on the CPU.")
    preferences.compute_device_type = "NONE"
    scene.cycles.device = "CPU"
    if scene.cycles.denoiser == "OPTIX":
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
    return "CPU"


def gl_renderer() -> str:
    """Name of the device behind OpenGL or Vulkan, which EEVEE uses."""
    import gpu

    try:
        if hasattr(gpu, "init"):
            gpu.init()
        return gpu.platform.renderer_get()
    except Exception as error:  # background mode without any graphics device
        return f"unknown ({error})"


# ---- rendering


def render(frame: int, path: str, scale: float = 1.0, samples: float = 1.0) -> dict:
    """`scale` and `samples` multiply the settings of the scene for this frame only: probes use them."""
    scene = bpy.context.scene
    sampler, name = (
        (scene.cycles, "samples") if scene.render.engine == "CYCLES" else (scene.eevee, "taa_render_samples")
    )
    before = scene.render.resolution_percentage, getattr(sampler, name)
    if scale != 1.0:
        scene.render.resolution_percentage = max(1, round(before[0] * scale))
    if samples != 1.0:
        setattr(sampler, name, max(1, round(before[1] * samples)))
    started = time.monotonic()
    scene.frame_set(frame)
    scene.render.filepath = path
    try:
        bpy.ops.render.render(write_still=True)
    finally:
        if scale != 1.0:
            scene.render.resolution_percentage = before[0]
        if samples != 1.0:
            setattr(sampler, name, before[1])
    if not os.path.exists(path) or not os.path.getsize(path):
        raise RuntimeError("Blender ended the render without writing an image.")
    return {"seconds": round(time.monotonic() - started, 4)}


def answer(command: dict) -> dict:
    faulthandler.dump_traceback_later(STUCK_SECONDS, repeat=True)  # shows in the log where a stuck script is
    try:
        if command["cmd"] == "load":
            started = time.monotonic()
            info = load(command["shot"], Path(command["folder"]), command["allow_cpu"], command.get("measured", False))
            return {"ok": True, "seconds": round(time.monotonic() - started, 3), "info": info}
        done = render(**{key: value for key, value in command.items() if key != "cmd"})
        return {"ok": True, **done, **picture.watch.read()}
    except GpuError as error:
        return {"ok": False, "kind": "gpu", "error": str(error)}
    except SceneError as error:
        return {"ok": False, "kind": "scene", "error": str(error)}
    except (Exception, SystemExit) as error:
        kind = "scene" if command["cmd"] == "load" else "render"
        return {"ok": False, "kind": kind, "error": short_traceback(error)}
    finally:
        faulthandler.cancel_dump_traceback_later()


def short_traceback(error: BaseException) -> str:
    """The traceback without our own functions: only the lines of the scene script."""
    frames = [f for f in traceback.extract_tb(error.__traceback__) if f.filename != __file__]
    lines = traceback.format_list(frames[-6:]) + traceback.format_exception_only(error)
    return "".join(lines).strip()


def main() -> None:
    faulthandler.enable()
    if "BLENDER_USER_CONFIG" in os.environ:  # several GPUs: open ours now, loading a scene may reset the preferences
        print("EEVEE device:", gl_renderer(), flush=True)
    commands_fd, answers_fd = map(int, sys.argv[sys.argv.index("--") + 1 :])
    with os.fdopen(commands_fd) as commands, os.fdopen(answers_fd, "w") as answers:
        for line in commands:  # ends when the worker closes the pipe
            print(json.dumps(answer(json.loads(line))), file=answers, flush=True)


if __name__ == "__main__":
    main()
