"""Simulation of twirl.py, run once: `hf blender bake examples/loops/twirl_sim.py --fps 30`.

A circular skirt on a waist that turns faster, then slower: it rises, and falls back. The folds
never repeat exactly, whatever the drag. So seven periods are played, and the loop is closed where two of them, one after the
other, are the most alike. Points are recorded in the frame that turns with the waist, where the blend of two similar shapes
stays a plausible cloth.
"""

import math

import bpy
import numpy as np

PERIOD = 150
RINGS, SEGMENTS = 38, 180  # twirl.py subdivides it
WAIST, HEM = 0.2, 1.5
HEIGHT = 2.0
TURNS = 3  # per period, a whole number
SWING = 2.2  # radians ahead of and behind an even rotation


def turn(frame, turns=TURNS, swing=SWING):
    """Angle of the waist. Fastest at the start of a period, slowest in its middle."""
    time = math.tau * (frame - 1) / PERIOD
    return turns * time + swing * math.sin(time)


def body_profile(z):
    """Radius of the figure under the skirt, a turned cone: also the shape that the cloth hangs on."""
    down = max(0.0, (HEIGHT - z) / HEIGHT)
    return 0.185 + 0.30 * down**1.4


def skirt_mesh(name="Skirt"):
    """A flat ring around the waist. Quads, denser near the waist."""
    radii = [WAIST + (HEM - WAIST) * (r / RINGS) ** 1.08 for r in range(RINGS + 1)]
    points = [
        (radius * math.cos(math.tau * s / SEGMENTS), radius * math.sin(math.tau * s / SEGMENTS), 0)
        for radius in radii
        for s in range(SEGMENTS)
    ]
    faces = [
        (
            r * SEGMENTS + s,
            (r + 1) * SEGMENTS + s,
            (r + 1) * SEGMENTS + (s + 1) % SEGMENTS,
            r * SEGMENTS + (s + 1) % SEGMENTS,
        )
        for r in range(RINGS)
        for s in range(SEGMENTS)
    ]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    return mesh


def lathe(name, profile, segments=96):
    """`profile`: [(radius, z)] from bottom to top."""
    points = [
        (r * math.cos(math.tau * s / segments), r * math.sin(math.tau * s / segments), z)
        for r, z in profile
        for s in range(segments)
    ]
    faces = [
        (
            i * segments + s,
            i * segments + (s + 1) % segments,
            (i + 1) * segments + (s + 1) % segments,
            (i + 1) * segments + s,
        )
        for i in range(len(profile) - 1)
        for s in range(segments)
    ]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    return bpy.data.objects.new(name, mesh)


def bake(ctx):
    from hf_blender.kit import bake

    scene, p = ctx.scene, ctx.params
    turns, swing, periods = p.get("turns", TURNS), p.get("swing", SWING), p.get("periods", 7)
    blend = p.get("blend", 36)
    last = periods * PERIOD + blend
    skirt = bpy.data.objects.new("Skirt", skirt_mesh())
    skirt.location.z = HEIGHT
    scene.collection.objects.link(skirt)

    pin = skirt.vertex_groups.new(name="pin")
    pin.add(list(range(2 * SEGMENTS)), 1.0, "REPLACE")
    # a trace of unevenness: a perfectly round cloth has no reason to choose where to fold
    for vertex in skirt.data.vertices[2 * SEGMENTS :]:
        angle = math.atan2(vertex.co.y, vertex.co.x)
        radius = math.hypot(vertex.co.x, vertex.co.y)
        vertex.co.z += 0.02 * radius * math.sin(angle * p.get("folds", 9)) + 0.004 * ctx.rng.uniform(-1, 1)

    frames = np.arange(-2, last + 3)
    bake.keyframes(skirt, "rotation_euler", 2, frames, [turn(f, turns, swing) for f in frames])

    figure = lathe("Figure", [(body_profile(HEIGHT * i / 40), HEIGHT * i / 40) for i in range(41)])
    scene.collection.objects.link(figure)
    collision = figure.modifiers.new("Collision", "COLLISION")
    figure.collision.thickness_outer = 0.012
    figure.collision.cloth_friction = 2
    del collision

    cloth = skirt.modifiers.new("Cloth", "CLOTH")
    s, c = cloth.settings, cloth.collision_settings
    s.quality = p.get("quality", 6)
    s.mass = p.get("mass", 0.25)
    s.air_damping = p.get("air", 1.4)
    s.tension_stiffness = s.compression_stiffness = 25
    s.shear_stiffness = 8
    s.bending_stiffness = p.get("bending", 0.35)
    s.tension_damping = s.compression_damping = 10
    s.shear_damping, s.bending_damping = 5, 0.5
    s.vertex_group_mass = "pin"
    c.distance_min, c.collision_quality = 0.012, 3
    c.use_self_collision, c.self_distance_min, c.self_friction = True, 0.008, 2
    cloth.point_cache.frame_start, cloth.point_cache.frame_end = 1, last
    scene.frame_start, scene.frame_end = 1, last

    points = bake.record_mesh(skirt, 1, last)
    for k in range(1, periods):
        middle = slice(k * PERIOD, (k + 1) * PERIOD)
        before = slice((k - 1) * PERIOD, k * PERIOD)
        gap = np.linalg.norm(points[middle] - points[before], axis=2)
        print(f"period {k + 1} against {k}: {gap.mean() * 100:.1f} cm on average, {gap.max() * 100:.1f} cm at most")
    # the folds never settle on one pattern, but the skirt looks most like itself when it is stretched: close it there
    loop, gap = bake.close_loop(points, PERIOD, blend)
    print(f"hidden by the blend: {gap * 100:.1f} cm on average")
    print(
        f"hem: z {points[-PERIOD:, -SEGMENTS:, 2].min():.2f} to {points[-PERIOD:, -SEGMENTS:, 2].max():.2f} from the waist"
    )
    bake.save_mesh(ctx.out / "skirt.pc2", loop, loop=True)
