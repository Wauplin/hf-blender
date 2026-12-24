"""Two streams of marbles cross in the gaps of each other. The motion comes from marbles_sim.py (baked rigid bodies).

hf blender bake   examples/loops/marbles_sim.py --fps 30
hf blender render examples/loops/marbles.py --assets examples/loops/bakes/marbles-sim --frames 1-144 --fps 30 --size 1080x1080
"""

import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

from hf_blender import kit

WALL = 0.36
LOOK = {  # one enamel per row of bars, from top to bottom
    "bars": ["#F2B632", "#EE8434", "#E4572E", "#C73E5B", "#6A4C93"],
    "wall": "#17474D",
    "face": "#EBDDC6",
}


def link(ctx, obj, material=None):
    ctx.scene.collection.objects.link(obj)
    if material:
        kit.material.assign(obj, material)
    return obj


def tube(ctx, name, points, radius, material, resolution=24):
    """A round bar along points."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps = (
        "3D",
        radius,
        resolution // 4,
        True,
    )
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for point, place in zip(spline.points, points):
        point.co = (*place, 1)
    return link(ctx, bpy.data.objects.new(name, curve), material)


def lathe(ctx, name, profile, material, segments=96):
    """Turns [(radius, z)] around z."""
    turns = [math.tau * s / segments for s in range(segments)]
    points = [(r * math.cos(a), r * math.sin(a), z) for r, z in profile for a in turns]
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
    mesh.shade_smooth()
    obj = link(ctx, bpy.data.objects.new(name, mesh), material)
    obj.modifiers.new("Edges", "EDGE_SPLIT").split_angle = math.radians(40)
    return obj


def enamel(color, name):
    """Lacquered metal, with a glow that a keyframe can raise: the bar rings."""
    material = kit.material.ceramic(color, roughness=0.12, name=name)
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Emission Color"].default_value = (*kit.rgb(color)[:3], 1)
    return material, shader.inputs["Emission Strength"]


def ring(since, frames_per_second=30):
    """How a struck bar answers, `since` frames after the hit: (movement -1..1, glow 0..1)."""
    t = since / frames_per_second
    return math.exp(-t * 9) * math.sin(t * 2 * math.pi * 5.5), math.exp(-t * 7)


def build(ctx):
    data = np.load(ctx.root / "bakes/marbles-sim/marbles.npz")
    beat, count, radius, period = int(data["beat"]), int(data["marbles"]), float(data["radius"]), ctx.frames
    assert period == beat * count, f"the loop is {beat * count} frames"
    frames = np.arange(ctx.frame_start - 2, ctx.frame_end + 3)

    # ---- marbles
    steel = kit.material.metal("steel", roughness=0.06, name="Steel")
    gold = kit.material.metal("#F0B060", roughness=0.08, name="Gold")
    for stream, delay, material in ((data["left"], 0, steel), (data["right"], beat // 2, gold)):
        for k in range(count):
            bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, segments=64, ring_count=32)
            marble = bpy.context.object
            marble.data.shade_smooth()
            kit.material.assign(marble, material)
            age = (frames - ctx.frame_start - delay - k * beat) % period  # the same fall, shifted
            places = stream[np.where(age < len(stream) + 4, np.minimum(age, len(stream) - 1), 0)]
            for axis in range(3):
                kit.bake.keyframes(marble, "location", axis, frames, places[:, axis])
            # hidden while it goes back to the top, or the motion blur would draw the way
            kit.bake.keyframes(marble, "hide_render", 0, frames, (age >= len(stream) - 1).astype(float))

    # ---- bars: cosmetic recoil and glow, on the frames where the simulation hits them
    brass = kit.material.metal("brass", roughness=0.22, name="Brass")
    size = Vector(data["bar"])
    rows = sorted({round(float(p[2]), 2) for p in data["places"]}, reverse=True)
    first_hit = 11
    for index, (place, normal) in enumerate(zip(data["places"], data["normals"])):
        place, normal = Vector(place), Vector(normal)
        row = rows.index(round(place.z, 2))
        material, glow = enamel(LOOK["bars"][row], f"Enamel {index}")
        bpy.ops.mesh.primitive_cube_add(size=2)
        bar = bpy.context.object
        bar.scale = size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        bevel = bar.modifiers.new("Bevel", "BEVEL")
        bevel.width, bevel.segments = 0.012, 4
        bar.data.shade_smooth()
        bar.modifiers.new("Flat faces", "WEIGHTED_NORMAL").keep_sharp = True
        kit.material.assign(bar, material)
        axes = Matrix((Vector((normal.z, 0, -normal.x)), Vector((0, 1, 0)), normal)).transposed()
        bar.rotation_euler = axes.to_euler()
        rest = place - normal * (radius + size.z - 0.007)  # the blur of a bounce would leave a gap
        middle = abs(place.x) < 0.01
        delay = beat // 2 if index >= 5 else 0
        every = beat // 2 if middle else beat
        since = (frames - ctx.frame_start - first_hit - delay) % every
        answers = [ring(s) for s in since]
        if middle:  # still ringing from the hit before
            answers = [(a + ring(s + every)[0], max(b, 0)) for (a, b), s in zip(answers, since)]
        for axis in range(3):
            values = [rest[axis] - normal[axis] * 0.02 * move for move, _ in answers]
            kit.bake.keyframes(bar, "location", axis, frames, values)
        data_path = glow.path_from_id("default_value")
        kit.bake.keyframes(material.node_tree, data_path, 0, frames, [0.7 * g for _, g in answers])
        for x in (-0.15, 0.15):
            foot = rest + axes @ Vector((x, 0, -0.01))
            tube(ctx, "Pin", [foot, (foot.x, WALL - 0.06, foot.z)], 0.011, brass)
            tube(ctx, "Washer", [(foot.x, WALL - 0.085, foot.z), (foot.x, WALL - 0.06, foot.z)], 0.026, brass)

    # ---- where the marbles come from and go to
    top = data["left"][0][2]
    side = abs(data["left"][0][0])
    for x in (-side, side):
        profile = [(0.085, 1.2), (0.085, 0.0), (0.079, -0.012), (0.066, -0.012), (0.062, 0.0), (0.062, 1.2)]
        spout = lathe(ctx, "Spout", [(r, z + top + 0.02) for r, z in profile], brass)
        spout.location.x = x
        collar = lathe(ctx, "Collar", [(0.085, -0.03), (0.1, -0.02), (0.1, 0.02), (0.085, 0.03)], brass)
        collar.location = (x, 0, top + 0.12)
        tube(ctx, "Arm", [(x, 0.08, top + 0.12), (x, WALL, top + 0.12)], 0.016, brass)
    mouth = float(data["left"][-7][2])
    bowl = [(0.055, -0.9), (0.062, -0.25), (0.075, -0.18), (0.13, -0.1), (0.2, 0.0), (0.206, 0.004)]
    bowl += [(0.212, 0.0), (0.142, -0.115), (0.087, -0.19), (0.074, -0.25), (0.068, -0.9)]
    lathe(ctx, "Funnel", [(r, z + mouth) for r, z in bowl], brass)
    tube(ctx, "Arm", [(0, 0.08, mouth - 0.3), (0, WALL, mouth - 0.3)], 0.016, brass)

    # ---- room
    paint = kit.material.plastic(LOOK["wall"], roughness=0.75, name="Wall")
    bpy.ops.mesh.primitive_plane_add(size=14, location=(0, WALL, 2), rotation=(math.pi / 2, 0, 0))
    kit.material.assign(bpy.context.object, paint)
    middle = Vector((0, 0, (top + mouth) / 2 + 0.02))
    face = lathe(
        ctx,
        "Face",
        [(0.0, 0.07), (1.66, 0.07), (1.675, 0.055), (1.675, 0.0)],
        kit.material.plastic(LOOK["face"], 0.6, "Face"),
        256,
    )
    face.location, face.rotation_euler = (0, WALL, middle.z), (math.pi / 2, 0, 0)
    inlay = kit.material.metal("#B98A4A", roughness=0.35, name="Inlay")
    for stream in (data["left"], data["right"]):  # the simulated path, drawn behind the marbles that follow it
        tube(
            ctx,
            "Path",
            [(p[0], WALL - 0.07, p[2]) for p in stream if math.hypot(p[0], p[2] - middle.z) < 1.6],
            0.0065,
            inlay,
        )
    kit.light.background("#B9CCD8", 0.3)
    kit.light.area("Key", (-2.6, -2.8, 5.6), middle, 430, 0.8, 0.8, "#FFE2BD")
    kit.light.area("Fill", (3.4, -4.0, 1.6), middle, 80, 3.0, 3.0, "#A9D4FF")
    kit.light.area("Rim", (2.2, -0.6, 5.2), middle, 60, 0.4, 1.6, "#FFFFFF")

    # ---- camera: a slow figure that closes with the loop
    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    link(ctx, camera)
    ctx.scene.camera = camera
    camera.data.lens = 85
    camera.data.dof.use_dof, camera.data.dof.focus_distance, camera.data.dof.aperture_fstop = True, 9.0, 2.0
    for frame in frames:
        turn = math.tau * (frame - ctx.frame_start) / period
        angle, lift = math.radians(-9 + 5 * math.sin(turn)), 0.25 + 0.12 * math.cos(turn)
        camera.location = middle + Vector((9.0 * math.sin(angle), -9.0 * math.cos(angle), lift))
        camera.rotation_euler = (middle - camera.location).to_track_quat("-Z", "Y").to_euler()
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_euler", frame=frame)

    ctx.scene.render.use_motion_blur, ctx.scene.render.motion_blur_shutter = True, 0.25
    ctx.scene.view_settings.look = "AgX - Medium High Contrast"
