"""The bathroom of assets/data/plans.json (invented), in three layouts. Used by all shots of the first question.

The sizes are those of examples/places/bathroom. The scene measures itself again: the circle drawn on the floor is the one that it finds, and it stops
when the number of assets/data/bathroom.json, the one on screen, is another one.
"""

import json
import math

import bpy
import figure
from figure import grow, mesh, place, rod
from mathutils import Vector

import numpy as np
from hf_scene import kit
from hf_scene.kit import easing, measure, solid

GREEN, RED, INK = "#1E8A5B", "#D2452B", "#1D2329"
AXLE = -0.20  # the middle of the big wheels, from the point under the eyes


def tiles(name, color, wide, high, joint, upright, wobble=0.10, roughness=0.18, offset=0.5):
    """Glazed tiles by the coordinates of the room: each one with a slightly different colour, and its own small tilt."""
    material = kit.material.plastic(color, roughness=roughness, name=name)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    where, split, join, brick = (nodes.new(f"ShaderNode{kind}") for kind in ("NewGeometry", "SeparateXYZ", "CombineXYZ", "TexBrick"))
    links.new(where.outputs["Position"], split.inputs[0])
    if upright:  # x + y goes along a wall, whichever way it faces
        along = nodes.new("ShaderNodeMath")
        links.new(split.outputs[0], along.inputs[0])
        links.new(split.outputs[1], along.inputs[1])
        links.new(along.outputs[0], join.inputs[0])
        links.new(split.outputs[2], join.inputs[1])
    else:
        links.new(split.outputs[0], join.inputs[0])
        links.new(split.outputs[1], join.inputs[1])
    links.new(join.outputs[0], brick.inputs["Vector"])
    r, g, b = kit.rgb(color)
    for key, factor in (("Color1", 1 + wobble), ("Color2", 1 - 1.6 * wobble)):
        brick.inputs[key].default_value = (r * factor, g * factor, b * factor, 1)
    brick.inputs["Mortar"].default_value = (*kit.rgb(joint), 1)
    for key, value in {"Scale": 1.0, "Mortar Size": 0.0022, "Mortar Smooth": 0.3, "Brick Width": wide, "Row Height": high}.items():
        brick.inputs[key].default_value = value
    brick.offset = offset
    shader = nodes["Principled BSDF"]
    links.new(brick.outputs["Color"], shader.inputs["Base Color"])
    rough = nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value, rough.inputs["To Max"].default_value = roughness, 0.8
    links.new(brick.outputs["Fac"], rough.inputs["Value"])
    links.new(rough.outputs[0], shader.inputs["Roughness"])
    low = nodes.new("ShaderNodeBump")
    low.invert, low.inputs["Strength"].default_value, low.inputs["Distance"].default_value = True, 0.6, 0.0015
    links.new(brick.outputs["Fac"], low.inputs["Height"])
    links.new(low.outputs[0], shader.inputs["Normal"])
    return material


def looks():
    m = kit.material
    return {
        "white": m.ceramic("#F4F1EB", roughness=0.15, name="Sanitary"), "brass": m.metal("#D8B26A", roughness=0.22, name="Brass"),
        "oak": m.wood("#B98A5A", scale=1.6, axis="Y", name="Oak"), "paint": m.plastic("#EFE6D8", roughness=0.85, name="Paint"),
        "wall": tiles("Wall tiles", "#6F8F7E", 0.15, 0.05, "#C9CFC4", True, 0.09), "floor": tiles("Floor tiles", "#BC7A59", 0.2, 0.2, "#D2BEA9", False, 0.07, 0.45, 0.0),
        "cut": m.glow("#33383D", 1.0, name="Cut wall"), "towel": figure.cloth("#D98E5F", "Towel"), "linen": figure.cloth("#EFE6D6", "Curtain"),
        "silver": m.metal("#F6F8F8", roughness=0.0, name="Silver"),
    }  # fmt: skip


def shell(look, plan, from_above):
    """The walls. From above they are cut at 1.20 m and their section is dark, as on an architect's plan."""
    (wide, long, high), (left, right), t = DATA["room"], plan["door"], 0.10
    top = 1.20 if from_above else high
    solid.box("Floor", (-t, wide + t, -1.9, long + t, -0.1, 0), look["floor"])
    walls = {"West": (-t, 0, -t, long + t, 0, top), "East": (wide, wide + t, -t, long + t, 0, top), "South left": (0, left, -t, 0, 0, top), "South right": (right, wide, -t, 0, 0, top)}
    if from_above:
        walls["North"] = (0, wide, long, long + t, 0, top)
    else:
        walls |= {"North low": (0, wide, long, long + t, 0, 1.45), "North high": (0, wide, long, long + t, 2.15, high), "North left": (0, 1.25, long, long + t, 1.45, 2.15),
                  "North right": (2.0, wide, long, long + t, 1.45, 2.15), "Lintel": (left, right, -t, 0, 2.04, high), "Ceiling": (-t, wide + t, -t, long + t, high, high + t),
                  "Hall ceiling": (-1.6, wide + 1.6, -2.6, -t, high, high + t), "Hall back": (-1.6, wide + 1.6, -2.7, -2.6, 0, high), "Hall west": (-1.7, -1.6, -2.7, 0, 0, high),
                  "Hall east": (wide + 1.6, wide + 1.7, -2.7, 0, 0, high), "Hall north west": (-1.6, -t, -t, 0, 0, high), "Hall north east": (wide + t, wide + 1.6, -t, 0, 0, high)}  # fmt: skip
        solid.box("Hall floor", (-1.7, wide + 1.7, -2.7, -t, -0.1, 0.0005), look["oak"])
    for name, sides in walls.items():
        wall = solid.box(name, sides, look["paint"])
        if from_above:
            solid.box("Cut", (*sides[:4], top, top + 0.002), look["cut"])
        elif name in ("South right", "Lintel"):
            wall.visible_camera = False  # the photographer stands in the hall
    linings = [(0, 0.009, 0, long, 0, 1.20), (0, wide, long - 0.009, long, 0, 1.20), (wide - 0.009, wide, 0, long, 0, 1.20)]
    if not from_above:
        linings += [(0, 0.009, 1.1, long, 1.20, 2.15), (0, 1.0, long - 0.009, long, 1.20, 2.15)]
        solid.box("Window frame", (1.23, 2.02, long + 0.015, long + 0.05, 1.43, 1.47), look["white"])
        for sides in ((1.25, 1.285, 1.45, 2.15), (1.965, 2.0, 1.45, 2.15), (1.25, 2.0, 1.45, 1.485), (1.25, 2.0, 2.115, 2.15), (1.61, 1.64, 1.45, 2.15)):
            solid.box("Sash", (*sides[:2], long + 0.03, long + 0.06, *sides[2:]), look["white"], bevel=0.004)
        pane = solid.box("Day outside", (1.0, 2.3, long + 0.30, long + 0.305, 1.2, 2.4), kit.material.glow("#F2F6FF", 5.0, name="Day"))
        pane.visible_shadow = False
    for sides in linings:
        solid.box("Lining", sides, look["wall"])


def bowl(name, sides, depth, material, wall, round_):
    """A bath, a tray, a basin: a box with a hollow. The outside keeps the measures of the plan."""
    x1, x2, y1, y2, _, top = sides
    tub = solid.box(name, sides, material)
    hollow = solid.box(f"{name} hollow", (x1 + wall, x2 - wall, y1 + wall, y2 - wall, top - depth, top + 0.2), material)
    inner = hollow.modifiers.new("Round", "BEVEL")
    inner.width, inner.segments = round_, 8
    hollow.hide_render = hollow.hide_viewport = True
    cut = tub.modifiers.new("Hollow", "BOOLEAN")
    cut.object, cut.operation, cut.solver = hollow, "DIFFERENCE", "EXACT"
    soft = tub.modifiers.new("Soft", "BEVEL")
    soft.width, soft.segments, soft.limit_method = 0.012, 4, "ANGLE"
    soft.harden_normals = True
    return tub


def toilet(sides, look, around=64):
    """Round in front, flat at the back, narrower below. A lid of oak."""
    x1, x2, y1, y2, bottom, top = sides
    middle, half, tall = (x1 + x2) / 2, (x2 - x1) / 2, top - bottom

    def turned(name, levels, back_to, material):
        points = []
        for height, wide, back in levels:
            nose = 1.15 * half
            for k in range(around):
                turn = math.pi * k / (around - 1)
                points.append((middle + half * wide * math.cos(turn), y1 + back + nose - nose * math.sin(turn), height))
            points += [(middle - half * wide, back_to, height), (middle + half * wide, back_to, height)]
        ring, rows = around + 2, len(levels)
        faces = [(r * ring + k, r * ring + (k + 1) % ring, (r + 1) * ring + (k + 1) % ring, (r + 1) * ring + k) for r in range(rows - 1) for k in range(ring)]
        data = bpy.data.meshes.new(name)
        data.from_pydata(points, [], [*faces, tuple(range((rows - 1) * ring, rows * ring))])
        data.shade_smooth()
        obj = place(data)
        obj.modifiers.new("Edges", "EDGE_SPLIT").split_angle = math.radians(40)
        kit.material.assign(obj, material)
        return obj

    levels = [(bottom + h * (tall - 0.028), w, b) for h, w, b in ((0, 0.62, 0.16), (0.1, 0.66, 0.14), (0.35, 0.78, 0.085), (0.6, 0.9, 0.04), (0.93, 1, 0), (1, 0.98, 0.004))]
    made = [turned("Toilet", levels, y2, look["white"])]
    made.append(turned("Lid", [(top - 0.025, 0.985, 0.002), (top - 0.004, 1.0, 0.0), (top, 0.97, 0.008)], y1 + 0.47, look["oak"]))
    if bottom == 0:
        made.append(solid.box("Cistern", (x1, x2, y2 - 0.17, y2, top - 0.05, 0.80), look["white"], bevel=0.03))
        kit.material.assign(kit.stage.cylinder((middle, y2 - 0.085, 0.803), 0.022, 0.01, bevel=0.003, name="Button"), look["brass"])
    return made


def curtain(x, start, end, material):
    count = 320
    points = [(x + 0.028 * math.sin(0.40 * k) + 0.006 * math.sin(1.13 * k), start + (end - start) * k / count, z) for k in range(count + 1) for z in (0.05, 2.09)]
    data = bpy.data.meshes.new("Curtain")
    data.from_pydata(points, [], [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(count)])
    data.shade_smooth()
    data.materials.append(material)
    return place(data)


def furnish(plan, look, from_above):
    long, brass, white = DATA["room"][1], look["brass"], look["white"]
    toilet(plan["toilet"], look)
    x1, x2, y1, y2, z1, z2 = plan["basin"]
    middle = (y1 + y2) / 2
    bowl("Basin", plan["basin"], 0.11, white, 0.03, 0.05)
    rod("Tap", (x2 - 0.05, middle, z2 - 0.005), (x2 - 0.05, middle, z2 + 0.14), 0.013, brass, 32)
    rod("Spout", (x2 - 0.05, middle, z2 + 0.135), (x2 - 0.18, middle, z2 + 0.12), 0.011, brass, 32)
    kit.material.assign(kit.stage.sphere((x2 - 0.05, middle, z2 + 0.137), 0.0135, 4, "Tap top"), brass)
    if "door leaf" in plan:
        solid.box("Pedestal", (x1 + 0.2, x2 - 0.03, middle - 0.09, middle + 0.09, 0, z1 + 0.01), white, bevel=0.04)
        leaf = plan["door leaf"]
        if from_above:  # the floor behind the open door, which would be a black strip
            solid.box("Behind the door", (0.012, leaf[0], 0, leaf[3], 0.0005, 0.002), kit.material.glow("#6E4230", 1.0, name="Shaded floor"))
        solid.box("Door", (*leaf[:5], 1.19 if from_above else leaf[5]), look["oak"], bevel=0.004)
        if not from_above:
            rod("Door handle", (leaf[1] + 0.04, leaf[3] - 0.08, 1.02), (leaf[1] + 0.04, leaf[3] - 0.20, 1.02), 0.009, brass)
            rod("Door handle", (leaf[1], leaf[3] - 0.08, 1.02), (leaf[1] + 0.04, leaf[3] - 0.08, 1.02), 0.009, brass)
    elif not from_above:
        solid.box("Sliding door", (plan["door"][1] + 0.02, plan["door"][1] + 0.95, -0.16, -0.12, 0.01, 2.06), look["oak"], bevel=0.004).visible_camera = False
    else:
        solid.box("Sliding door", (plan["door"][1] + 0.02, plan["door"][1] + 0.95, -0.16, -0.12, 0.01, 1.19), look["oak"], bevel=0.004)
    if "bath" in plan:
        bowl("Bath", plan["bath"], 0.42, white, 0.055, 0.12)
        rod("Bath tap", (0.35, long, 0.75), (0.35, long - 0.14, 0.75), 0.014, brass, 32)
        kit.material.assign(kit.stage.cylinder((0.35, 2.15, 0.145), 0.03, 0.006, bevel=0.002, name="Plug"), brass)
    if "cabinet" in plan:
        x, y = plan["cabinet"][1], (plan["cabinet"][2] + plan["cabinet"][3]) / 2
        solid.box("Cabinet", (*plan["cabinet"][:5], 1.19 if from_above else plan["cabinet"][5]), look["oak"], bevel=0.004)
        rod("Knob", (x, y, 1.0), (x + 0.02, y, 1.0), 0.012, brass)
    if "shower" in plan:
        x1, x2, y1, y2, _, top = plan["shower"]
        bowl("Shower tray", plan["shower"], 0.05, white, 0.05, 0.02)
        pane, high = kit.material.glass("#F4FAF8", name="Pane"), 1.19 if from_above else 2.0
        solid.box("Pane south", (x1, x2, y1, y1 + 0.008, top, high), pane)
        solid.box("Pane east", (x2 - 0.008, x2, y1, y1 + 0.42, top, high), pane)
        kit.material.assign(kit.stage.cylinder((0.45, 2.2, 0.103), 0.035, 0.006, bevel=0.002, name="Plug"), brass)
    if "shower" not in plan and "bath" not in plan:
        kit.material.assign(kit.stage.box((0.45, 2.33, 0.002), (0.6, 0.07, 0.004), bevel=0.001, name="Drain"), brass)
        solid.box("Folded seat", (0.012, 0.05, 1.45, 1.85, 0.44, 0.74), look["oak"], bevel=0.01)
        rod("Shower grab bar", (0.06, 1.30, 0.80), (0.06, 1.95, 0.80), 0.016, brass, 32)
        rod("Toilet grab bar", (2.13, 1.62, 0.75), (2.13, 2.32, 0.75), 0.016, brass, 32)
        for a, b in (((0.06, 1.30, 0.80), (0, 1.30, 0.80)), ((0.06, 1.95, 0.80), (0, 1.95, 0.80)), ((2.13, 1.62, 0.75), (2.2, 1.62, 0.75)), ((2.13, 2.32, 0.75), (2.2, 2.32, 0.75))):
            rod("Bar end", a, b, 0.013, brass, 32)
        if not from_above:
            curtain(0.92, 1.98, long - 0.02, look["linen"])
            rod("Curtain rail", (0.92, 1.16, 2.1), (0.92, long, 2.1), 0.009, brass)
        else:
            curtain(0.92, 1.98, long - 0.02, look["linen"]).scale.z = 0.56
    if from_above:
        return None
    if "bath" not in plan:
        rod("Shower bar", (0.05, 2.0, 0.9), (0.05, 2.0, 2.0), 0.011, brass, 32)
        rod("Shower arm", (0.05, 2.0, 1.95), (0.22, 1.96, 1.98), 0.010, brass, 32)
        kit.material.assign(kit.stage.cylinder((0.24, 1.955, 1.968), 0.06, 0.018, bevel=0.004, name="Shower head"), brass)
    # what somebody who lives there would have
    rod("Towel rail", (2.14, 1.22, 1.105), (2.14, 1.55, 1.105), 0.008, brass, 24)
    fold = lambda p: np.linalg.norm(np.maximum(np.abs(p - (2.140, 1.385, 0.90)) - (0.004, 0.125, 0.205), 0), axis=-1) - 0.012 - 0.003 * np.sin(48 * p[..., 1]) * np.clip((1.1 - p[..., 2]) * 4, 0, 1)  # noqa: E731
    place(mesh("Towel", fold, (2.10, 1.22, 0.66), (2.18, 1.55, 1.13), 0.004, look["towel"]))
    solid.box("Shelf", (1.2, 2.05, long - 0.13, long - 0.01, 1.41, 1.435), look["oak"], bevel=0.003)
    for k, (color, wide, tall) in enumerate((("#D98E5F", 0.030, 0.13), ("#F0E6D2", 0.026, 0.10), ("#5F7F73", 0.034, 0.075))):
        kit.material.assign(kit.stage.cylinder((1.33 + 0.10 * k, long - 0.075, 1.435 + tall / 2), wide, tall, bevel=0.008, name="Bottle"), kit.material.ceramic(color, 0.3, "Bottle"))
        if k < 2:
            kit.material.assign(kit.stage.cylinder((1.33 + 0.10 * k, long - 0.075, 1.435 + tall + 0.012), 0.010, 0.026, bevel=0.003, name="Cap"), brass)
    pot = kit.stage.cylinder((1.80, long - 0.07, 1.435 + 0.04), 0.042, 0.08, bevel=0.008, top=0.050, name="Pot")
    kit.material.assign(pot, kit.material.ceramic("#E9DFCB", 0.4, "Pot"))
    leaf = kit.material.plastic("#5D7D4A", roughness=0.5, name="Leaf")
    rng = np.random.default_rng(4)
    for k in range(16):
        turn, out, up = math.tau * k / 16 * 1.618 * 4, rng.uniform(0.02, 0.05), rng.uniform(0.07, 0.17)
        blade = kit.stage.sphere((0, 0, 0), 1.0, 3, "Leaf")
        blade.scale, base = (0.004, 0.013, up / 2), Vector((1.80, long - 0.07, 1.51))
        way = Vector((math.cos(turn) * out, math.sin(turn) * out * 0.7, up))
        blade.location, blade.rotation_euler = base + way / 2, way.to_track_quat("Z", "Y").to_euler()
        kit.material.assign(blade, leaf)
    mirror = solid.box("Mirror", plan["mirror"], look["silver"])
    _, _, y1, y2, _, top = plan["mirror"]
    solid.box("Lamp", (2.14, 2.19, (y1 + y2) / 2 - 0.2, (y1 + y2) / 2 + 0.2, min(top + 0.05, 2.35), min(top + 0.09, 2.39)), kit.material.glow("#FFD9A8", 9, name="Lamp"), bevel=0.005)
    return mirror


def lights(from_above):
    if from_above:
        kit.light.background("#FFFFFF", 0.62)
        kit.light.sun(elevation=52, rotation=-138, strength=2.1, color=(1, 0.95, 0.88), softness=9)
        return
    kit.light.background("#F3F6FA", 0.25)
    kit.light.area("Day", (1.62, 2.44, 1.8), (1.2, 0.6, 0.5), 20, 0.7, 0.65, "#E4EFFF").visible_camera = False
    kit.light.sun(elevation=33, rotation=163, strength=7.5, color=(1, 0.86, 0.68), softness=1.6)  # through the window, down to the floor
    lamp = kit.light.area("Ceiling light", (1.1, 1.0, 2.48), (1.1, 1.0, 0), 13, 1.2, 1.2, "#FFE8CB")
    hall = kit.light.area("Hall light", (0.6, -1.5, 2.4), (0.8, 0.6, 0.6), 14, 1.2, 0.8, "#FFE8CB")
    for light in (lamp, hall):
        light.visible_camera = light.visible_glossy = False


def camera(scene, location, target, lens):
    obj = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    obj.location, obj.data.lens, obj.data.clip_start = location, lens, 0.02
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(obj)
    scene.camera = obj
    return obj


def circle(name, x, y, radius, material, start, length, dashes=0, thick=0.010):
    """Drawn over everything, like ink on the plan. It throws no shadow."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.fill_mode = "3D", thick, 3, "FULL"
    count = 240
    arcs = [(0, count)] if not dashes else [(k * count / dashes, (k + 0.55) * count / dashes) for k in range(dashes)]
    for begin, end in arcs:
        steps = np.linspace(begin, end, 241 if not dashes else 8)
        line = curve.splines.new("POLY")
        line.points.add(len(steps) - 1)
        for point, step in zip(line.points, steps):
            turn = math.pi / 2 - math.tau * step / count
            point.co = (x + radius * math.cos(turn), y + radius * math.sin(turn), 0, 1)
    obj = bpy.data.objects.new(name, curve)
    obj.location.z = 1.30
    bpy.context.scene.collection.objects.link(obj)
    curve.materials.append(material)
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    if not dashes:
        easing.animate(curve, "bevel_factor_end", {start: 0.0, start + length: 1.0}, ease="in_out_cubic")
    return obj


DATA = {}


def make(ctx, layout, view):
    """view: door, above or seat. Returns the eye of the person and the circle that the scene measured."""
    DATA.update(json.loads(ctx.asset("data/plans.json").read_text()))
    plan, look = DATA["layouts"][layout], looks()
    shell(look, plan, view == "above")
    furnish(plan, look, view == "above")
    bpy.context.view_layer.update()
    wide, long, _ = DATA["room"]
    found = measure.free_circle((0, wide, 0, long), 0.02, 1.0)
    said = json.loads(ctx.asset("data/bathroom.json").read_text())["layouts"][layout]["free circle"]
    print(f"{layout}: free circle {2 * found.radius:.3f} m in this scene, {said:.3f} m on screen")
    if abs(2 * found.radius - said) > 0.015:
        raise ValueError(f"{layout}: the scene has a free circle of {2 * found.radius:.3f} m, the film says {said:.3f}")
    lights(view == "above")
    ctx.scene.cycles.max_bounces = 10
    ctx.scene.view_settings.look = "AgX - Medium High Contrast"
    ctx.scene.view_settings.exposure = 0.15 if view == "above" else 0.35
    eye = Vector((plan["mirror"][0] - 0.75, (plan["basin"][2] + plan["basin"][3]) / 2, 1.15))
    return plan, eye, found
