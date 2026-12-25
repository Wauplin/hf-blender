"""Pictures to judge a motion: runs the very lines that the user will paste in a scene, and renders twelve moments of it.

    blender -b --factory-startup -P strip.py -- strips.json

strips.json: [{"name": "robot", "file": ".../rigged.glb", "lines": ["robot = kit.asset.load(...)", ...], "title": "...", "seconds": 4, "out": ".../motion.jpg"}].
Prints one line `STRIP {...}` per item: {"name", "seconds", "warnings"} or {"name", "error"}.
"""

import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # the package, wherever it lies

from hf_blender import kit  # noqa: E402

FPS, FIRST, LONGEST = 24, 1, 14  # frames per second, first frame, seconds
COLUMNS, ROWS, CELL, HEAD = 6, 2, 420, 64
SONG = "one two three four now I sing a looong note one two three four and I hold it so looong".split()


class Context:
    """The `ctx` of a film with one asset, and a song of 120 beats per minute."""

    def __init__(self, file, seconds):
        self.file, self.kit, self.fps, self.seconds = file, kit, FPS, seconds
        self.start, self.end = FIRST, FIRST + round(seconds * FPS) - 1
        self.beats = [round(FIRST + 0.5 * i * FPS) for i in range(int(2 * seconds) + 1)]
        self.words, at = [], 0.3
        while at < seconds:
            for word in SONG:
                long = 1.3 if word == "looong" else 0.28
                self.words.append((word, self.frame(at), self.frame(at + long)))
                at += long + (0.5 if word == "looong" else 0.12)

    def asset(self, name):
        return self.file

    def frame(self, seconds):
        return FIRST + round(seconds * FPS)


def main(path):
    for item in json.loads(Path(path).read_text()):
        start = time.time()
        try:
            warnings = strip(item)
            said = {"name": item["name"], "seconds": round(time.time() - start, 1), "warnings": warnings}
        except Exception as error:  # the others still get their pictures
            traceback.print_exc()
            said = {"name": item["name"], "error": f"{type(error).__name__}: {error}"}
        print("STRIP", json.dumps(said), flush=True)


def strip(item):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    walks = any(line.startswith("there") for line in item["lines"])
    ctx = Context(item["file"], LONGEST if walks else item["seconds"])
    scene.render.fps, scene.frame_start, scene.frame_end = FPS, ctx.start, ctx.end
    names = {"kit": kit, "ctx": ctx}
    exec("\n".join(item["lines"]), names)
    model = next(v for v in names.values() if isinstance(v, kit.asset.Model))
    end = min(names["there"] + round(item["seconds"] * FPS), ctx.end) if walks else ctx.end
    frames = np.linspace(FIRST, end, COLUMNS * ROWS).round().astype(int).tolist()
    boxes, still = [], []
    for frame in frames:
        scene.frame_set(frame)
        points = kit.asset.places(model)
        boxes.append((points.min(0), points.max(0)))
        still.append(points[:: max(1, len(points) // 2000)] - [*model.place[model.frame(frame)][:2], 0])
    low, high = np.array([b[0] for b in boxes]), np.array([b[1] for b in boxes])
    light(model.height)
    cells = render(item, scene, model, frames, low, high)
    sheet(item, cells, frames, ctx).save(item["out"], quality=88)
    return judge(model, np.array(still), low)


def judge(model, still, low):
    warnings = []
    if np.linalg.norm(still - still[0], axis=2).max() < 0.02 * model.height and np.ptp(model.place, axis=0).max() < 0.02 * model.height:
        warnings.append("it hardly moves: look at the strip")
    if low[:, 2].min() < -0.06 * model.height:
        warnings.append(f"it goes {-low[:, 2].min() / model.height:.0%} of its height under the floor: look at the strip")
    return warnings


def light(size):
    scene = bpy.context.scene
    world = scene.world = bpy.data.worlds.new("World")
    background = world.node_tree.nodes["Background"]
    background.inputs[0].default_value, background.inputs[1].default_value = (0.93, 0.95, 1, 1), 0.75
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", "SUN"))
    sun.data.energy, sun.data.angle, sun.rotation_euler = 2.6, 0.15, (0.75, 0.2, -0.6)
    scene.collection.objects.link(sun)
    bpy.ops.mesh.primitive_plane_add(size=300 * size)
    material = bpy.data.materials.new("Tiles")
    tree = material.node_tree
    checker, place = tree.nodes.new("ShaderNodeTexChecker"), tree.nodes.new("ShaderNodeTexCoord")
    checker.inputs["Scale"].default_value = 2 / size  # tiles of half its height: sliding feet show
    checker.inputs["Color1"].default_value, checker.inputs["Color2"].default_value = (0.72, 0.72, 0.7, 1), (0.6, 0.6, 0.58, 1)
    tree.links.new(place.outputs["Object"], checker.inputs["Vector"])
    tree.links.new(checker.outputs["Color"], tree.nodes["Principled BSDF"].inputs["Base Color"])
    tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.9
    bpy.context.object.data.materials.append(material)


def render(item, scene, model, frames, low, high):
    """The camera stands still for what stays in place, and goes along with what travels: the tiles show the way."""
    camera = scene.camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    scene.collection.objects.link(camera)
    camera.data.lens, camera.data.clip_end = 70, 1000 * model.height
    middle = (low + high) / 2
    travels = np.ptp(middle[:, :2], axis=0).max() > 0.8 * model.height
    if not travels:
        middle = np.tile((low.min(0) + high.max(0)) / 2, (len(frames), 1))
    room = np.linalg.norm(high - low, axis=1).max() if travels else np.linalg.norm(high.max(0) - low.min(0))
    away = np.array([0.32, -1, 0.3]) / np.linalg.norm([0.32, -1, 0.3]) * room * 0.5 / np.tan(camera.data.angle / 2) * 1.02
    r = scene.render
    r.engine, r.resolution_x, r.resolution_y, r.resolution_percentage = "BLENDER_EEVEE", CELL, CELL, 100
    scene.eevee.taa_render_samples = 16
    scene.view_settings.view_transform = "Standard"
    r.image_settings.file_format, r.filepath = "PNG", str(Path(tempfile.mkdtemp()) / "cell.png")
    cells = []
    for frame, target in zip(frames, middle):
        scene.frame_set(frame)
        camera.location = target + away
        camera.rotation_euler = Vector(-away).to_track_quat("-Z", "Y").to_euler()
        bpy.ops.render.render(write_still=True)
        cells.append(Image.open(r.filepath).convert("RGB").copy())
    return cells


def sheet(item, cells, frames, ctx):
    page = Image.new("RGB", (COLUMNS * CELL, HEAD + ROWS * CELL), "white")
    draw = ImageDraw.Draw(page)
    draw.text((18, 16), item["title"], fill="#222222", font=font(28))
    sings = any(".sing(" in line for line in item["lines"])
    for i, (cell, frame) in enumerate(zip(cells, frames)):
        x, y = i % COLUMNS * CELL, HEAD + i // COLUMNS * CELL
        page.paste(cell, (x, y))
        word = next((f"  {w}" for w, a, b in ctx.words if a <= frame <= b), "") if sings else ""
        draw.text((x + 12, y + 8), f"{(frame - FIRST) / FPS:.1f} s{word}", fill="#222222", font=font(22))
        draw.line([(x, y), (x, y + CELL)], fill="white", width=3)
    return page


def font(size):
    found = [p for p in ("/usr/share/fonts/opentype/inter/Inter-Regular.otf", "/usr/share/fonts/truetype/lato/Lato-Regular.ttf") if Path(p).exists()]
    return ImageFont.truetype(found[0], size) if found else ImageFont.load_default(size)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
