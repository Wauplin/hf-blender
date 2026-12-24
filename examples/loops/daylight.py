"""Hours of daylight in nine places over one year: a chart made of glass, honey-coloured light, walnut and brass.

hf blender render examples/loops/daylight.py --frames 1-150 --fps 30 --size 1920x1080

The data is computed, not downloaded: length of the day from the latitude and the position of the sun (Spencer, 1971),
with the usual 0.833 degrees for refraction and the size of the sun. A year ends where it began, and so does the loop.
Full tube = 24 hours.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from hf_blender import kit

PLACES = [  # latitude of the city, from north to south
    ("LONGYEARBYEN", 78.22),
    ("REYKJAVÍK", 64.15),
    ("PARIS", 48.86),
    ("CAIRO", 30.04),
    ("SINGAPORE", 1.35),
    ("SÃO PAULO", -23.55),
    ("CAPE TOWN", -33.92),
    ("USHUAIA", -54.80),
    ("McMURDO", -77.85),
]
TALL = 2.4  # of the scale: 24 hours
BASE = 0.42  # top of the wood
STEP = 0.56
RADIUS = 0.15


def day_length(latitude, year):
    """Hours. `year` from 0 (January 1) to 1."""
    g = math.tau * year
    tilt = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
    tilt += 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
    place = math.radians(latitude)
    x = (math.sin(math.radians(-0.833)) - math.sin(place) * math.sin(tilt)) / (math.cos(place) * math.cos(tilt))
    return 24 / math.pi * math.acos(max(-1.0, min(1.0, x)))


def lathe(ctx, name, profile, material, location=(0, 0, 0), segments=96):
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
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    ctx.scene.collection.objects.link(obj)
    obj.modifiers.new("Edges", "EDGE_SPLIT").split_angle = math.radians(35)
    kit.material.assign(obj, material)
    return obj


def words(body, size, location, material, rotation=(math.pi / 2, 0, 0), align="CENTER", depth=0.004):
    curve = bpy.data.curves.new(body, "FONT")
    curve.body, curve.size, curve.align_x, curve.align_y = body, size, align, "CENTER"
    curve.extrude, curve.bevel_depth, curve.space_character = depth, 0.001, 1.08
    curve.font = bpy.data.fonts.load(str(FONT), check_existing=True)
    obj = bpy.data.objects.new(body, curve)
    obj.location, obj.rotation_euler = location, rotation
    bpy.context.scene.collection.objects.link(obj)
    kit.material.assign(obj, material)
    return obj


def find_font():
    from pathlib import Path

    import hf_blender

    return Path(hf_blender.__file__).parent / "film/fonts/Inter.ttf"


FONT = find_font()


def clear_glass():
    """Glass that lets light through to its neighbours, without waiting for caustics."""
    material = kit.material.glass("#F4FBFA", ior=1.45, name="Tube")
    tree = material.node_tree
    shader, output = tree.nodes["Principled BSDF"], tree.nodes["Material Output"]
    path, clear, mix = (tree.nodes.new(f"ShaderNode{kind}") for kind in ("LightPath", "BsdfTransparent", "MixShader"))
    clear.inputs[0].default_value = (0.93, 0.96, 0.95, 1)
    shadow = tree.nodes.new("ShaderNodeMath")
    shadow.operation = "MAXIMUM"
    tree.links.new(path.outputs["Is Shadow Ray"], shadow.inputs[0])
    tree.links.new(path.outputs["Is Diffuse Ray"], shadow.inputs[1])
    tree.links.new(shadow.outputs[0], mix.inputs[0])
    tree.links.new(shader.outputs[0], mix.inputs[1])
    tree.links.new(clear.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], output.inputs["Surface"])
    return material


def honey():
    """Deep amber that glows a little, brighter at its surface."""
    material = kit.material.plastic("#E08A12", roughness=0.08, name="Honey")
    tree = material.node_tree
    shader = tree.nodes["Principled BSDF"]
    shader.inputs["Transmission Weight"].default_value = 0.35
    shader.inputs["Subsurface Weight"].default_value = 0.0
    shader.inputs["Emission Color"].default_value = (*kit.rgb("#FF9A1F"), 1)
    shader.inputs["Emission Strength"].default_value = 0.22
    return material


def build(ctx):
    frames = np.arange(ctx.frame_start - 1, ctx.frame_end + 2)
    years = (frames - ctx.frame_start) / ctx.frames
    brass = kit.material.metal("brass", roughness=0.2, name="Brass")
    walnut = kit.material.wood("#6B4227", scale=0.7, roughness=0.35, axis="X", name="Walnut")
    ivory = kit.material.plastic("#F3E6CC", roughness=0.5, name="Ivory")
    glass, amber = clear_glass(), honey()
    width = STEP * (len(PLACES) - 1)
    left = -width / 2 - 0.55

    # ---- the base
    middle = 0.42
    long = width + 2.75
    base = kit.stage.box((middle, 0, BASE / 2), (long, 0.95, BASE), bevel=0.035, name="Base")
    kit.material.assign(base, walnut)

    # ---- the tubes
    for index, (name, latitude) in enumerate(PLACES):
        x = left + 0.55 + index * STEP
        profile = [
            (RADIUS - 0.018, 0.02),
            (RADIUS - 0.018, TALL + 0.1),
            (RADIUS - 0.009, TALL + 0.11),
            (RADIUS, TALL + 0.1),
            (RADIUS, 0.0),
        ]
        lathe(ctx, "Tube", [(r, z + BASE) for r, z in profile], glass, (x, 0, 0))
        foot = [
            (RADIUS + 0.004, 0.09),
            (RADIUS + 0.03, 0.08),
            (RADIUS + 0.035, 0.03),
            (RADIUS + 0.055, 0.015),
            (RADIUS + 0.055, 0.0),
        ]
        lathe(ctx, "Foot", [(r, z + BASE) for r, z in reversed(foot)], brass, (x, 0, 0))
        lathe(
            ctx,
            "Cap",
            [(0.0001, 0.085), (RADIUS * 0.8, 0.08), (RADIUS + 0.012, 0.055), (RADIUS + 0.012, 0.0), (0.0001, -0.0)][
                ::-1
            ],
            brass,
            (x, 0, BASE + TALL + 0.1),
        )
        # the liquid: height 1, scaled to the hours
        inner = RADIUS - 0.0195
        liquid = lathe(
            ctx, "Light", [(0.0001, 0.0), (inner, 0.0), (inner, 1.0), (0.0001, 1.0)], amber, (x, 0, BASE + 0.0)
        )
        hours = [day_length(latitude, year % 1.0) for year in years]
        kit.bake.keyframes(liquid, "scale", 2, frames, [max(0.004, h / 24 * TALL) for h in hours])
        float_ring = lathe(
            ctx,
            "Level",
            [(inner * 0.55, 0), (inner, 0), (inner, 0.022), (inner * 0.55, 0.022), (inner * 0.55, 0)],
            brass,
            (x, 0, 0),
        )
        kit.bake.keyframes(float_ring, "location", 2, frames, [BASE + h / 24 * TALL for h in hours])
        words(name, 0.08, (x, -0.482, BASE * 0.60), ivory)
        degrees = f"{abs(latitude):.0f}° {'N' if latitude > 0 else 'S'}"
        words(degrees, 0.072, (x, -0.482, BASE * 0.32), ivory)

    # ---- the scale: one line every six hours, behind the tubes
    right = left + 0.55 + width + 0.36
    for hour in range(0, 25, 6):
        z = BASE + hour / 24 * TALL
        curve = bpy.data.curves.new("Line", "CURVE")
        curve.dimensions, curve.bevel_depth = "3D", 0.005
        spline = curve.splines.new("POLY")
        spline.points.add(1)
        spline.points[0].co, spline.points[1].co = (left + 0.12, 0.24, z, 1), (right, 0.24, z, 1)
        line = bpy.data.objects.new("Line", curve)
        ctx.scene.collection.objects.link(line)
        kit.material.assign(line, brass)
        words(f"{hour} h", 0.115, (left + 0.04, 0.24, z + (0.045 if hour == 0 else 0.004)), ivory, align="RIGHT")
    for x in (left + 0.12, right):
        lathe(
            ctx,
            "Post",
            [(0.013, BASE), (0.013, BASE + TALL + 0.12), (0.0001, BASE + TALL + 0.13)],
            brass,
            (x, 0.24, 0),
            24,
        )

    # ---- the calendar: a dial that turns once
    dial = Vector((right + 0.78, 0.0, BASE + 1.12))
    plate = lathe(
        ctx, "Dial", [(0.0001, 0.05), (0.56, 0.05), (0.575, 0.035), (0.575, 0.0), (0.0001, 0.0)], walnut, dial, 160
    )
    plate.rotation_euler.x = math.pi / 2
    rim = lathe(ctx, "Rim", [(0.575, 0.0), (0.575, 0.06), (0.6, 0.065), (0.615, 0.05), (0.615, 0.0)], brass, dial, 160)
    rim.rotation_euler.x = math.pi / 2
    lathe(
        ctx,
        "Stand",
        [(0.12, BASE), (0.11, BASE + 0.03), (0.035, BASE + 0.05), (0.028, BASE + 0.56)],
        brass,
        (dial.x, 0.02, 0),
    )
    for month, letter in enumerate("JFMAMJJASOND"):
        angle = math.tau * (month + 0.5) / 12
        words(letter, 0.115, dial + Vector((0.445 * math.sin(angle), -0.056, 0.445 * math.cos(angle))), ivory)
        angle = math.tau * month / 12
        tick = kit.stage.box((0, 0, 0), (0.006, 0.01, 0.06), bevel=0.001, name="Tick")
        tick.location = dial + Vector((0.53 * math.sin(angle), -0.054, 0.53 * math.cos(angle)))
        tick.rotation_euler.y = angle
        kit.material.assign(tick, brass)
    hand = bpy.data.objects.new("Hand", bpy.data.meshes.new("Hand"))
    hand.data.from_pydata(
        [(-0.018, 0, -0.1), (0.018, 0, -0.1), (0.012, 0, 0.27), (0, 0, 0.36), (-0.012, 0, 0.27)], [], [(0, 1, 2, 3, 4)]
    )
    hand.modifiers.new("Thick", "SOLIDIFY").thickness = 0.014
    hand.location = dial + Vector((0, -0.075, 0))
    ctx.scene.collection.objects.link(hand)
    kit.material.assign(hand, ivory)
    kit.bake.keyframes(hand, "rotation_euler", 1, frames, [math.tau * year for year in years])
    hub = lathe(ctx, "Hub", [(0.0001, 0.045), (0.03, 0.04), (0.035, 0.0)][::-1], brass, dial + Vector((0, -0.06, 0)))
    hub.rotation_euler.x = math.pi / 2

    words("HOURS OF DAYLIGHT, ONE YEAR", 0.082, (dial.x - 0.02, -0.482, BASE * 0.60), ivory).data.size = 0.066
    words("calculated from latitude", 0.066, (dial.x - 0.02, -0.482, BASE * 0.32), ivory)

    # ---- room
    kit.stage.cyclorama("#28403F", width=40, back=5.0, radius=4.0, roughness=0.7)
    kit.light.background("#A9C6CC", 0.38)
    aim = (middle, 0, BASE + 1.2)
    kit.light.area("Key", (-3.6, -4.2, 5.6), aim, 720, 2.2, 2.2, "#FFE8CC")
    kit.light.area("Back", (2.6, 3.6, 4.2), aim, 480, 4.0, 1.2, "#FFD29A")
    kit.light.area("Strip", (5.2, -2.2, 2.6), aim, 220, 0.5, 3.0, "#CFE6FF")

    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    ctx.scene.collection.objects.link(camera)
    ctx.scene.camera = camera
    camera.data.lens = 58
    target = Vector((middle, 0, BASE + 1.0))
    for frame, year in zip(frames, years):
        angle = math.radians(4.5) * math.sin(math.tau * year)
        camera.location = target + Vector((12.3 * math.sin(angle), -12.3 * math.cos(angle), 1.15))
        camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_euler", frame=frame)
    ctx.scene.cycles.transmission_bounces = 10
    ctx.scene.view_settings.look = "AgX - Medium High Contrast"
