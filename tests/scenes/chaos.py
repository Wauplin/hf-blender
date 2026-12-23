"""Test scene with accidents, each on one worker only: Blender crashes at frame 12 and hangs at frame 30."""

import os
import time
from pathlib import Path

import bpy

KINDS = set()


def once(name):
    """True the first time on this machine: the next Blender process of this worker behaves."""
    marker = Path("/tmp", f"chaos-{name}")
    return not marker.exists() and (marker.touch() or True)


def accidents(scene, *_):
    if "crash" in KINDS and scene.frame_current == 12 and once("crash"):
        os.abort()
    if "hang" in KINDS and scene.frame_current == 30 and once("hang"):
        time.sleep(3600)


def build(ctx):
    bpy.ops.mesh.primitive_monkey_add(size=2)
    monkey = bpy.context.object
    monkey.keyframe_insert("rotation_euler", frame=ctx.frame_start)
    monkey.rotation_euler.z = 3
    monkey.keyframe_insert("rotation_euler", frame=ctx.frame_end)
    bpy.ops.object.light_add(type="SUN", rotation=(0.7, 0.3, 0))
    bpy.context.object.data.energy = 4
    bpy.ops.object.camera_add(location=(0, -7, 0), rotation=(1.5708, 0, 0))
    ctx.scene.camera = bpy.context.object
    KINDS.update(ctx.params.get("accidents", ["crash", "hang"]))
    bpy.app.handlers.frame_change_pre.append(accidents)
