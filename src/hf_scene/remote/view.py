"""Finds what looks wrong without an error: a camera inside of an object, a box whose sides look bent. Runs inside Blender."""

import time

import bpy
from mathutils import Vector

PLACES = (0, 0.5, 1)  # of the shot
CORNERS = ((0, 0), (-0.8, -0.8), (0.8, -0.8), (-0.8, 0.8), (0.8, 0.8))  # of the picture, where we look
PATIENCE = 2  # seconds, in heavy scenes


def hidden(scene, frames: list[int]) -> list[str]:
    """At most one warning. `frames`: the ones to render, in order."""
    current, deadline = scene.frame_current, time.monotonic() + PATIENCE
    found = None
    for index in sorted({round(place * (len(frames) - 1)) for place in PLACES}):
        scene.frame_set(frames[index])
        found = scene.camera and around(scene)
        if found or time.monotonic() > deadline:
            break
    warning = [f"the camera inside {found!r} at frame {scene.frame_current}: move one of them"] if found else []
    if scene.frame_current != current:
        scene.frame_set(current)
    return warning


def around(scene) -> str | None:
    """The object around the camera: whatever way we look, its back face comes first. Not a room, which has things in it."""
    camera, graph = scene.camera, bpy.context.evaluated_depsgraph_get()
    place = camera.matrix_world
    corners = camera.data.view_frame(scene=scene)  # top right, bottom right, bottom left, top left
    middle, right = sum(corners, Vector()) / 4, (corners[0] - corners[3]) / 2
    up = (corners[0] - corners[1]) / 2
    seen = set()
    for x, y in CORNERS:
        if camera.data.type == "ORTHO":
            return None
        ray = (place.to_3x3() @ (middle + x * right + y * up)).normalized()
        hit, _, normal, _, thing, _ = scene.ray_cast(graph, place.translation, ray)
        if not hit or normal.dot(ray) <= 0:
            return None
        seen.add(thing.name)
    thing = scene.objects.get(seen.pop()) if len(seen) == 1 else None
    if not thing or thing.hide_render or thing.display_type in ("WIRE", "BOUNDS") or is_room(thing, scene):
        return None
    return thing.name


def bent(scene) -> list[str]:
    """At most one warning. A box with smooth shading and no bevel: light turns around its corners, so a mirror bends and a wall has gradients."""
    names = []
    for thing in scene.objects:
        if thing.type != "MESH" or thing.hide_render or thing.modifiers or len(thing.data.vertices) != 8 or len(thing.data.polygons) != 6:
            continue
        smooth = all(face.use_smooth for face in thing.data.polygons) and not any(edge.use_edge_sharp for edge in thing.data.edges)
        if smooth:
            names.append(thing.name)
    if not names:
        return []
    more = f" and {len(names) - 4} more" if len(names) > 4 else ""
    return [f"{', '.join(names[:4])}{more}: smooth shading on a box without a bevel, so its flat sides look bent. For a wall or a mirror use kit.solid.box, or obj.data.shade_flat()"]


def is_room(thing, scene) -> bool:
    """Whether other objects are in it, or it is made to be looked through."""
    materials = [slot.material for slot in thing.material_slots if slot.material]
    if any(
        m.node_tree and any("Volume" in n.type.title() or n.type == "BSDF_TRANSPARENT" for n in m.node_tree.nodes)
        for m in materials
    ):
        return True
    inside = thing.matrix_world.inverted_safe()
    low = [min(corner[axis] for corner in thing.bound_box) for axis in range(3)]
    high = [max(corner[axis] for corner in thing.bound_box) for axis in range(3)]
    for other in scene.objects:
        if other is thing or other.type != "MESH" or other.hide_render:
            continue
        point = inside @ other.matrix_world.translation
        if all(low[axis] < point[axis] < high[axis] for axis in range(3)):
            return True
    return False
