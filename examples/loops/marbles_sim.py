"""Simulation of marbles.py, run once: `hf blender bake examples/loops/marbles_sim.py --fps 30`.

Two streams of steel marbles fall through xylophone bars, and every marble hits a bar exactly on the beat. Nothing is
keyframed by hand: the simulator designs the machine. For each beat, drop a marble, see where it is and how fast on that
beat, put the next bar there, turned so that the bounce sends it to the other side, and start again.

The marbles never touch, so one marble is enough: the stream is the same trajectory, shifted by one beat per marble.
That makes the loop exact. `check()` drops the whole stream together, collisions on, to prove it.
"""

import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

GRAVITY = 9.81
RADIUS = 0.055
BEAT = 18  # frames
MARBLES = 8  # per stream: the loop is 8 beats
HITS = 5  # side, middle, other side, middle...: the bars in the middle are flat, both streams share them
SIDE = 0.65  # x of the first bars
TOP = 3.72
BAR = Vector((0.23, 0.12, 0.028))  # half sizes
BOUNCE = 0.6
FALL = 11  # frames from the release to the first bar
SUBSTEPS = 10  # more is not better here: above 40, Bullet bounces lose their energy


def world(scene, last):
    if scene.rigidbody_world:
        bpy.ops.rigidbody.world_remove()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    bpy.ops.rigidbody.world_add()
    scene.rigidbody_world.substeps_per_frame = SUBSTEPS
    scene.rigidbody_world.solver_iterations = 20
    scene.rigidbody_world.point_cache.frame_start = 1
    scene.rigidbody_world.point_cache.frame_end = last
    scene.frame_end = last


def body(obj, kind, shape, bounce):
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.ops.rigidbody.object_add(type=kind)
    obj.rigid_body.collision_shape = shape
    obj.rigid_body.restitution, obj.rigid_body.friction = bounce, 0.0
    obj.rigid_body.linear_damping = obj.rigid_body.angular_damping = 0.0
    obj.rigid_body.use_margin, obj.rigid_body.collision_margin = True, 0.0
    obj.rigid_body.use_deactivation = False


def add_marble(x, z, release=1):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=RADIUS, location=(x, 0, z), segments=16, ring_count=8)
    marble = bpy.context.object
    body(marble, "ACTIVE", "SPHERE", 1.0)
    if release > 1:  # held in place until its turn
        for y, frame in ((release / 10, 1), (release / 10, release - 5), (0, release - 4)):  # away from the others
            marble.location.y = y
            marble.keyframe_insert("location", index=1, frame=frame)
        marble.rigid_body.kinematic = True
        marble.rigid_body.keyframe_insert("kinematic", frame=release)
        marble.rigid_body.kinematic = False
        marble.rigid_body.keyframe_insert("kinematic", frame=release + 1)
    return marble


def add_bar(place, normal):
    """`place` is the center of the marble when it touches."""
    normal = Vector(normal).normalized()
    turn = Matrix((Vector((normal.z, 0, -normal.x)), Vector((0, 1, 0)), normal)).transposed()
    bpy.ops.mesh.primitive_cube_add(size=2, location=Vector(place) - normal * (RADIUS + BAR.z))
    bar = bpy.context.object
    bar.scale = BAR
    bar.rotation_euler = turn.to_euler()
    bpy.context.view_layer.update()
    body(bar, "PASSIVE", "BOX", BOUNCE)
    return bar


def simulate(scene, bars, marbles, last):
    from hf_blender.kit import bake

    world(scene, last)
    for place, normal in bars:
        add_bar(place, normal)
    objects = [add_marble(*marble) for marble in marbles]
    return bake.record_objects(objects, 1, last)[:, :, :3].astype(float)


def design(scene, fps):
    """Bars of the left stream. The simulator is the only judge: each bar is turned until the marble lands on target."""
    bars = []
    for hit in range(HITS):
        now = 1 + FALL + hit * BEAT
        place = simulate(scene, bars, [(-SIDE, TOP)], now)[-1, 0]
        if hit % 2:
            bars.append((place * [0, 0, 1], (0, 0, 1)))
            continue

        def miss(tilt, place=place, now=now):
            """Where the marble crosses the next beat, against the middle."""
            bar = (place, (math.sin(tilt), 0, math.cos(tilt)))
            return simulate(scene, [*bars, bar], [(-SIDE, TOP)], now + BEAT)[-1, 0, 0]

        # the further right a bar leans, the further right the marble goes: scan for the gentlest tilt, then bisection
        tilts = np.linspace(0, 0.7, 29) * (1 if place[0] < 0 else -1)
        misses = [miss(tilt) * (1 if place[0] < 0 else -1) for tilt in tilts]
        found = [i for i in range(28) if misses[i] <= 0 < misses[i + 1] < 0.2]
        if not found:
            raise RuntimeError(f"beat {hit + 1}: no tilt sends the marble to the middle: {np.round(misses, 2)}")
        low, high = sorted((tilts[found[0]], tilts[found[0] + 1]))
        for _ in range(14):
            middle = (low + high) / 2
            low, high = (middle, high) if miss(middle) <= 0 else (low, middle)
        bars.append((place, (math.sin(low), 0, math.cos(low))))
        print(
            f"beat {hit + 1}: bar turned {math.degrees(low):+.1f} degrees, misses the middle by {abs(miss(low)) * 1000:.1f} mm"
        )
    return bars


def bake(ctx):
    scene = ctx.scene
    bars = design(scene, ctx.fps)
    mirrored = [((-p[0], p[1], p[2]), (-n[0], n[1], n[2])) for p, n in bars[::2]]  # the middle ones are shared
    for index, (place, normal) in enumerate(bars):
        print(f"bar {index}: x {place[0]:+.3f} z {place[2]:.3f} tilt {np.degrees(np.arcsin(normal[0])):+.1f}")

    # one marble of each stream, the right one half a beat later: they cross in the gaps of each other
    end = 1 + FALL + HITS * BEAT  # the marble falls through the middle
    both = simulate(scene, bars + mirrored, [(-SIDE, TOP), (SIDE, TOP, 1 + BEAT // 2)], end + BEAT)
    left, right = both[: end + 8, 0], both[BEAT // 2 : BEAT // 2 + end + 8, 1]
    print(f"streams are mirror images within {np.abs(left - right * [-1, 1, 1]).max() * 1000:.2f} mm")

    # Bullet turns a marble back just before it touches, and the frames fall where they fall: move each bar, for the eye
    # only, to the place that the marble really reached
    touched = []
    for hit, (place, normal) in enumerate(bars):
        near = left[FALL + hit * BEAT - 1 : FALL + hit * BEAT + 2] - place
        touched.append(float((near @ np.array(normal)).min()))
    print("marbles turn back", " ".join(f"{gap * 1000:.0f}" for gap in touched), "mm before the bar")
    shown = [place + gap * np.array(normal) for (place, normal), gap in zip(bars, touched)]

    # the proof: the whole stream at once, able to collide. Each marble has to do what it did alone.
    start = [(-SIDE, TOP, 1 + k * BEAT) for k in range(4)] + [(SIDE, TOP, 1 + k * BEAT + BEAT // 2) for k in range(4)]
    crowd = simulate(scene, bars + mirrored, start, end)
    error = 0
    for index, (_, _, release) in enumerate(start):
        alone = left if index < 4 else right
        error = max(error, np.abs(crowd[release - 1 :, index] - alone[: end - release + 1]).max())
    gaps = np.linalg.norm(crowd[:, :, None] - crowd[:, None], axis=3) + 9 * np.eye(8)
    moving = np.arange(end)[:, None] >= [release for _, _, release in start]
    gaps[~(moving[:, :, None] & moving[:, None])] = 9
    print(f"marbles that share the machine stay within {error * 1000:.2f} mm of a marble alone")
    print(f"closest pass between two marbles: {(gaps.min() - 2 * RADIUS) * 1000:.0f} mm")
    if error > 0.001:
        raise RuntimeError("marbles hit each other: the loop would be a lie")

    np.savez_compressed(
        ctx.out / "marbles.npz",
        left=left,
        right=right,
        places=np.array([*shown, *(place * [-1, 1, 1] for place in shown[::2])]),
        normals=np.array([n for _, n in bars + mirrored]),
        beat=BEAT,
        marbles=MARBLES,
        radius=RADIUS,
        bar=np.array(BAR),
    )
