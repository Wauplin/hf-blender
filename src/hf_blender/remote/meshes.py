"""Finds meshes that get new points in each frame, while Cycles blurs their motion. Runs inside Blender.

Cycles joins each point to the one with the same number a moment later. In a liquid or a volume made into a mesh these
have nothing in common: on the frames where both meshes have as many points, streaks come out of the object.
"""

import time

import bpy

from .physics import listed

REMESHING = {
    "BOOLEAN",
    "BUILD",
    "DECIMATE",
    "FLUID",
    "MASK",
    "MESH_SEQUENCE_CACHE",
    "NODES",
    "REMESH",
    "VOLUME_TO_MESH",
}
PLACES = (0.5, 0.25, 0.75)  # of the shot, where two frames are compared
PATIENCE = 15  # seconds, in heavy scenes


def remeshed(scene, frames: list[int]) -> list[str]:
    """At most one warning. `frames`: the ones to render, in order."""
    if scene.render.engine != "CYCLES" or not scene.render.use_motion_blur or len(frames) < 2:
        return []
    waiting = [thing for thing in scene.objects if may_change(thing)]
    names, current, deadline = [], scene.frame_current, time.monotonic() + PATIENCE
    for place in PLACES if waiting else ():
        index = min(int(place * len(frames)), len(frames) - 2)
        counts = []
        for frame in frames[index : index + 2]:
            scene.frame_set(frame)
            counts.append([points(thing) for thing in waiting])
        names += [thing.name for thing, a, b in zip(waiting, *counts) if a != b]
        waiting = [thing for thing in waiting if thing.name not in names]
        if not waiting or time.monotonic() > deadline:
            break
    if scene.frame_current != current:
        scene.frame_set(current)
    if not names:
        return []
    return [
        f"motion blur on geometry with new points in each frame: {listed(sorted(names))}. Cycles may draw streaks around "
        "it on some frames. Set obj.cycles.use_deform_motion = False on it: moving as a whole is still blurred"
    ]


def may_change(thing) -> bool:
    if thing.hide_render or not thing.cycles.use_motion_blur or not thing.cycles.use_deform_motion:
        return False
    handlers = [*bpy.app.handlers.frame_change_pre, *bpy.app.handlers.frame_change_post]
    if thing.type == "MESH" and not all((h.__module__ or "").startswith("hf_blender.") for h in handlers):
        return True  # a handler of the script may give it another mesh
    return thing.type == "META" or any(m.show_render and m.type in REMESHING for m in thing.modifiers)


def points(thing) -> int:
    """0 for a mesh that says how fast its points move: Cycles then uses that."""
    evaluated = thing.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    count = 0 if mesh is None or "velocity" in mesh.attributes else len(mesh.vertices)
    evaluated.to_mesh_clear()
    return count
