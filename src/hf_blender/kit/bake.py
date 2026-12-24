"""Write a simulation to small files, and play it back in any order. See docs/simulation.md.

    # cloth_sim.py, run once by `hf blender bake cloth_sim.py`
    def bake(ctx):
        cloth = ...                                          # a mesh with a cloth or soft body modifier
        points = bake.record_mesh(cloth, 1, 600)             # array (frames, points, 3)
        loop, gap = bake.close_loop(points, period=150, blend=24)
        bake.save_mesh(ctx.out / "cloth.pc2", loop, loop=True)

    # cloth.py, run by every worker
    def build(ctx):
        cloth = ...                                          # the same mesh, without the simulation
        bake.play_mesh(cloth, ctx.root / "bakes/cloth-sim/cloth.pc2", first=ctx.frame_start)

`record_objects`, `save_objects`, `play_objects` do the same for rigid bodies. Needs bpy and numpy, nothing else.
Frames between two samples are interpolated, so motion blur works; `loop=True` keeps it right on the first and last frame.
"""

import struct
import time
from pathlib import Path

import bpy
import numpy as np

_PC2 = struct.Struct("<12siiffi")  # signature, version, points, first sample, step, samples


# ---- recording: these play the scene from start to end, once


def record_mesh(obj, first, last):
    """Points of a simulated mesh in object space, one sample per frame: array (frames, points, 3)."""
    return record(lambda graph: _points(obj, graph), first, last)


def record_objects(objects, first, last):
    """World location and rotation of rigid bodies: array (frames, objects, 7), x y z then a quaternion."""

    def sample(graph):
        poses = np.empty((len(objects), 7), np.float32)
        for pose, obj in zip(poses, objects):
            location, rotation, _ = obj.evaluated_get(graph).matrix_world.decompose()
            pose[:] = *location, *rotation
        return poses

    poses = record(sample, first, last)
    for before, now in zip(poses, poses[1:]):  # q and -q are the same rotation: stay on one side to interpolate
        now[np.sum(before[:, 3:] * now[:, 3:], axis=1) < 0, 3:] *= -1
    return poses


def record(sample, first, last):
    """`sample(depsgraph)` at each frame, in order, from the first one of the simulation."""
    scene, samples, started, shown = bpy.context.scene, [], time.monotonic(), 0.0
    for frame in range(first, last + 1):
        scene.frame_set(frame)
        samples.append(sample(bpy.context.evaluated_depsgraph_get()))
        if (elapsed := time.monotonic() - started) - shown > 20:  # in the log of the job
            left = elapsed / len(samples) * (last - frame)
            print(f"frame {frame} of {last}, {elapsed / len(samples):.2f} s each, {left:.0f} s left", flush=True)
            shown = elapsed
    return np.array(samples, np.float32)


def _points(obj, graph):
    mesh = obj.evaluated_get(graph).data
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.attributes["position"].data.foreach_get("vector", points)
    return points.reshape(-1, 3)


def close_loop(samples, period, blend, settle=None):
    """One period of a longer recording, as a perfect loop: sample 0 is in phase with sample 0 of `samples`.

    A simulation that is driven periodically nearly repeats itself, more at some moments than at others: when a flag is
    stretched, when a ball rests. This looks for the moment, after `settle` samples (default: one period), where the
    recording is closest to itself one period later, and melts one into the other there, during `blend` samples.
    Returns `(loop, gap)`: the mean distance that the blend had to hide. Look at that place before you trust a large gap.
    Record several periods: each one is another chance."""
    settle = period if settle is None else settle
    starts = range(settle, len(samples) - period - blend + 1)
    if not starts:
        raise ValueError(f"{len(samples)} samples, at least {settle + period + blend} are needed")
    flat = samples.reshape(len(samples), -1, samples.shape[-1])
    gaps = np.array([np.linalg.norm(flat[i + period] - flat[i], axis=1).mean() for i in range(len(flat) - period)])
    start = min(starts, key=lambda i: gaps[i : i + blend].mean())
    loop = np.array(samples[start : start + period])
    weights = (np.arange(blend) + 0.5) / blend
    weights = (weights * weights * (3 - 2 * weights)).reshape(-1, *[1] * (samples.ndim - 1))
    loop[:blend] = samples[start + period : start + period + blend] * (1 - weights) + samples[start : start + blend] * weights
    return np.roll(loop, start % period, axis=0), float(gaps[start : start + blend].mean())


# ---- files


def save_mesh(path, samples, loop=False):
    """A PC2 file, that Blender's own Mesh Cache modifier reads: 12 bytes per point and frame."""
    samples = _around(samples) if loop else np.asarray(samples)
    header = _PC2.pack(b"POINTCACHE2\0", 1, samples.shape[1], -1.0 if loop else 0.0, 1.0, len(samples))
    Path(path).write_bytes(header + samples.astype("<f4").tobytes())


def save_objects(path, samples, loop=False):
    """A numpy file. Rotations of a loop may end on -q: play_objects takes care of it."""
    samples = _around(samples) if loop else np.asarray(samples)
    np.savez_compressed(path, samples=samples.astype(np.float32), first=-1 if loop else 0)


def _around(samples):
    """One sample more on each side: the shutter of the first frame opens before it."""
    return np.concatenate([samples[-1:], samples, samples[:1]])


# ---- playing back: any frame, in any order


def play_mesh(obj, path, first=1):
    """Moves the points of a mesh with the same topology. Put modifiers like Subdivision after it."""
    with open(path, "rb") as file:
        _, _, points, start, _, _ = _PC2.unpack(file.read(_PC2.size))
    if points != len(obj.data.vertices):
        raise ValueError(f"{path} has {points} points, {obj.name} has {len(obj.data.vertices)}: not the same mesh")
    modifier = obj.modifiers.new("Baked", "MESH_CACHE")
    modifier.cache_format, modifier.filepath = "PC2", str(path)
    modifier.frame_start = first + start
    modifier.forward_axis, modifier.up_axis = "POS_Y", "POS_Z"
    modifier.interpolation = "LINEAR"
    obj.modifiers.move(len(obj.modifiers) - 1, 0)
    return modifier


def play_objects(objects, path, first=1):
    """Keyframes, one per frame, straight between them."""
    with np.load(path) as data:
        samples, first = data["samples"], first + int(data["first"])
    if samples.shape[1] != len(objects):
        raise ValueError(f"{path} has {samples.shape[1]} objects, not {len(objects)}")
    frames = np.arange(first, first + len(samples), dtype=np.float32)
    for index, obj in enumerate(objects):
        obj.rotation_mode = "QUATERNION"
        poses = samples[:, index].copy()
        for before, now in zip(poses, poses[1:]):
            if np.dot(before[3:], now[3:]) < 0:
                now[3:] *= -1
        for channel, start, size in (("location", 0, 3), ("rotation_quaternion", 3, 4)):
            for axis in range(size):
                keyframes(obj, channel, axis, frames, poses[:, start + axis])


def keyframes(obj, channel, axis, frames, values):
    """Many linear keyframes at once: thousands of times faster than keyframe_insert."""
    data = obj.animation_data or obj.animation_data_create()
    if not data.action:
        data.action = bpy.data.actions.new(f"{obj.name} baked")
    curve = data.action.fcurve_ensure_for_datablock(obj, channel, index=axis)
    curve.keyframe_points.clear()
    curve.keyframe_points.add(len(frames))
    pairs = np.column_stack([frames, values]).astype(np.float32).ravel()
    curve.keyframe_points.foreach_set("co", pairs)
    linear = bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items["LINEAR"].value
    curve.keyframe_points.foreach_set("interpolation", np.full(len(frames), linear, np.int32))
    curve.update()
    return curve
