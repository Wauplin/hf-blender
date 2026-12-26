"""A finished picture (`Shot.picture`, see images/): its framing, its transparent background, and how long its samples took. Runs inside Blender.

The code that changes pixels here is part of `spec.ENVIRONMENT`, like blender_host.py.
"""

import re
import time

import bpy
from mathutils import Vector

CORNERS = ((-0.985, 0.985), (0.985, 0.985), (-0.985, -0.985), (0.985, -0.985))  # of the picture
LAYERS = 12  # things behind each other in a corner
SHAPES = ("MESH", "CURVE", "SURFACE", "META", "FONT")


def find_camera(scene, look: dict) -> None:
    """A file saved without an active camera, which has only one: no question to ask. To list the cameras, any will do."""
    cameras = [thing for thing in scene.objects if thing.type == "CAMERA"]
    by_markers = any(marker.camera for marker in scene.timeline_markers)
    if not scene.camera and not by_markers and (len(cameras) == 1 or cameras and look.get("lookup")):
        scene.camera = cameras[0]


def own_settings(scene, asked: dict) -> dict:
    """What the scene itself says, without what was asked of it: the price of its next pictures starts from that."""
    cycles, eevee = scene.render.engine == "CYCLES", scene.eevee
    width, height = size_of(scene)
    found = {"engine": "cycles" if cycles else "eevee", "width": width, "height": height}
    found["samples"] = scene.cycles.samples if cycles else eevee.taa_render_samples
    found["noise_threshold"] = noise_of(scene)
    return {key: value for key, value in found.items() if asked.get(key) != value}


def noise_of(scene) -> float:
    adaptive = scene.render.engine == "CYCLES" and scene.cycles.use_adaptive_sampling
    return round(scene.cycles.adaptive_threshold, 5) if adaptive else 0


def prepare(scene, look: dict, before: tuple[int, int], frame: int) -> dict:
    """Everything that a picture asks of a loaded scene. `before`: the size for which the scene was framed. Returns what the
    launcher wants to know, for the price and for the provenance."""
    view = {key: getattr(scene.view_settings, key) for key in ("view_transform", "look", "exposure", "gamma")}
    report = {
        "cameras": sorted(thing.name for thing in scene.objects if thing.type == "CAMERA"),
        "current": scene.frame_current,
        "seed": scene.cycles.seed,
        "view": view | {"display_device": scene.display_settings.display_device},
    }
    if look.get("lookup"):
        return report
    if frame != scene.frame_current:
        scene.frame_set(frame)
    if look.get("keep") and scene.camera:
        report |= reframe(scene.camera, look["keep"], before, size_of(scene))
    if look.get("transparent"):
        report["cutout"] = cut_out(scene, look["transparent"])
    elif not scene.render.film_transparent and scene.render.image_settings.color_mode == "RGBA":
        scene.render.image_settings.color_mode = "RGB"  # nothing to see through: no fourth channel that says so
    if draft := look.get("draft"):
        make_small(scene, draft)
    watch.start()
    return report | {"noise": noise_of(scene)}


def size_of(scene) -> tuple[int, int]:
    render = scene.render
    return tuple(side * render.resolution_percentage // 100 for side in (render.resolution_x, render.resolution_y))


# ---- another shape


def reframe(camera, keep: bool | str, before: tuple[int, int], now: tuple[int, int]) -> dict:
    """An orthographic camera has a scale, so many metres across: a script that makes one keeps it (`keep` is "perspective"). Else it is
    changed like the others, and the picture says so."""
    if camera.data.type != "ORTHO":
        keep_middle(camera.data, before, now)
        return {}
    width = camera.data.ortho_scale
    if keep != "perspective":
        keep_middle(camera.data, before, now)
    after = camera.data.ortho_scale
    return {} if abs(after - width) < 1e-6 * width else {"rescaled": [round(width, 4), round(after, 4)]}


def keep_middle(camera, before: tuple[int, int], now: tuple[int, int]) -> None:
    """The square in the middle of the picture shows the same in every shape: the rest opens or closes around it. Blender alone
    keeps the long side, so that an object shrinks in a square and grows again in a tall picture."""
    if camera.type == "PANO" or before[0] * now[1] == before[1] * now[0]:
        return
    factor = short_half(camera.sensor_fit, camera.sensor_width, camera.sensor_height, *before) / short_half(
        camera.sensor_fit, camera.sensor_width, camera.sensor_height, *now
    )
    camera.sensor_width *= factor
    camera.sensor_height *= factor
    camera.ortho_scale *= factor
    camera.shift_x /= factor  # a share of the sensor
    camera.shift_y /= factor


def short_half(fit: str, sensor_width: float, sensor_height: float, width: int, height: int) -> float:
    """What the short side of the picture takes of the sensor."""
    if fit == "VERTICAL":
        return sensor_height * min(width, height) / height
    along = width if fit == "HORIZONTAL" else max(width, height)
    return sensor_width * min(width, height) / along


# ---- transparent background


def cut_out(scene, mode: str) -> dict:
    """Transparent where nothing stands: the sky, and what fills the corners of the picture (floor, wall, backdrop). That one
    still lights the object; it keeps its shadow (`shadow`) or leaves the picture entirely (`clean`)."""
    image = scene.render.image_settings
    scene.render.film_transparent = True
    image.color_mode = "RGBA"
    # every light says that it is a shadow catcher
    ready = [t.name for t in scene.objects if t.type in SHAPES and (t.is_shadow_catcher or t.is_holdout)]
    if ready:  # somebody prepared this scene
        return {"mode": "of the scene", "removed": ready}
    if mode == "shadow" and scene.render.engine != "CYCLES":
        mode = "clean"  # EEVEE has no shadow catcher
    removed = backdrop(scene)
    for thing in removed:
        if mode == "shadow":
            thing.is_shadow_catcher = True
        else:
            thing.visible_camera = False
    return {"mode": mode, "removed": [thing.name for thing in removed]}


def backdrop(scene) -> list:
    """The objects behind two corners of the picture or more: a floor has the lower ones, a wall the upper ones. What stands in
    the middle, in front of the others, is the object itself, unless it is much larger than the rest."""
    graph, camera = bpy.context.evaluated_depsgraph_get(), scene.camera
    if not camera:
        return []
    corners = [name for corner in CORNERS for name in behind(scene, graph, camera, corner)]
    subject = next(iter(behind(scene, graph, camera, (0, 0))), None)
    found = [name for name in dict.fromkeys(corners) if corners.count(name) > 1 and name in scene.objects]
    return [scene.objects[name] for name in found if name != subject or is_large(scene, name)]


def is_large(scene, name: str) -> bool:
    sizes = sorted(t.dimensions.length for t in scene.objects if t.type in SHAPES and t.name != name)
    return bool(sizes) and scene.objects[name].dimensions.length > 3 * sizes[len(sizes) // 2]


def behind(scene, graph, camera, corner: tuple[float, float]) -> list[str]:
    """What a ray through a corner of the picture meets, one object after the other."""
    frame = camera.data.view_frame(scene=scene)  # top right, bottom right, bottom left, top left
    middle, right, up = sum(frame, Vector()) / 4, (frame[0] - frame[3]) / 2, (frame[0] - frame[1]) / 2
    point = middle + corner[0] * right + corner[1] * up
    place = camera.matrix_world
    if camera.data.type == "ORTHO":
        origin, way = place @ Vector((point.x, point.y, 0)), (place.to_3x3() @ Vector((0, 0, -1))).normalized()
    else:
        origin, way = place.translation.copy(), (place.to_3x3() @ point).normalized()
    names = []
    for _ in range(LAYERS):
        hit, where, _, _, thing, _ = scene.ray_cast(graph, origin, way)
        if not hit:
            break
        if thing.name not in names and not thing.hide_render and thing.type in SHAPES:
            names.append(thing.name)
        origin = where + way * max(1e-4, where.length * 1e-5)
    return names


# ---- a draft, and the time


def make_small(scene, draft: dict) -> None:
    """The same light, materials and engine: only smaller and with fewer samples."""
    render, size = scene.render, size_of(scene)
    factor = min(1.0, draft["short_side"] / min(size))
    render.resolution_x, render.resolution_y = (max(2, round(side * factor / 2) * 2) for side in size)
    render.resolution_percentage = 100
    scene.cycles.samples = min(scene.cycles.samples, draft["samples"])
    scene.cycles.use_adaptive_sampling = False
    scene.eevee.taa_render_samples = min(scene.eevee.taa_render_samples, draft["samples"])


class Watch:
    """How long the samples of a picture took, without the preparation of the scene and the denoiser: only that part grows with
    the size and the samples, so a small picture says what a large one takes."""

    def __init__(self):
        self.on = self.sampling = False
        self.first = self.last = None

    def start(self) -> None:
        self.on = True
        if self.hear not in bpy.app.handlers.render_stats:
            bpy.app.handlers.render_stats.append(self.hear)

    def hear(self, text, *_) -> None:
        now, before = time.monotonic(), self.sampling
        self.sampling = bool(re.search(r"\bsampl\w*\s+\d+\s*/\s*\d+|\d+\s*/\s*\d+\s+sampl", str(text), re.IGNORECASE))
        if self.sampling or before:  # the first message after the samples is their end
            self.first, self.last = self.first or now, now

    def read(self) -> dict:
        """`{"sampling_seconds": 12.3}` of the picture that just ended, or nothing."""
        if not self.on or not self.first:
            return {}
        seconds, self.first, self.sampling = self.last - self.first, None, False
        return {"sampling_seconds": round(seconds, 3)}


watch = Watch()
