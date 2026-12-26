"""How the things of the bathroom look. Their outer sides stay those of the plan."""

import math

import bpy
from mathutils import Vector

from hf_scene import kit
from hf_scene.kit import solid


def tiles(name, color, side, joint, upright=False):
    """Square tiles by the coordinates of the room: on a floor, or on walls."""
    material = kit.material.plastic(color, roughness=0.3, name=name)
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
    for key, value in {"Color1": color, "Color2": color, "Mortar": joint}.items():
        brick.inputs[key].default_value = (*kit.rgb(value), 1)
    for key, value in {"Scale": 1.0, "Mortar Size": 0.002, "Brick Width": side, "Row Height": side}.items():
        brick.inputs[key].default_value = value
    brick.offset = 0
    links.new(brick.outputs["Color"], nodes["Principled BSDF"].inputs["Base Color"])
    return material


def from_above(color, name):
    """Glows for who looks straight down on it, is not there for the others."""
    material = kit.material.glow(color, 1.0, name=name)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    where, split, down, mix, nothing = (nodes.new(f"ShaderNode{kind}") for kind in ("NewGeometry", "SeparateXYZ", "Math", "MixShader", "BsdfTransparent"))
    output = next(node for node in nodes if node.type == "OUTPUT_MATERIAL")
    glow = output.inputs["Surface"].links[0].from_socket
    down.operation, down.inputs[1].default_value = "GREATER_THAN", 0.999
    links.new(where.outputs["Incoming"], split.inputs[0])
    links.new(split.outputs[2], down.inputs[0])
    links.new(down.outputs[0], mix.inputs[0])
    links.new(nothing.outputs[0], mix.inputs[1])
    links.new(glow, mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])
    return material


def rod(name, start, end, radius, material):
    start, end = Vector(start), Vector(end)
    obj = kit.stage.cylinder((start + end) / 2, radius, (end - start).length, bevel=0, sides=24, name=name)
    obj.rotation_euler = (end - start).to_track_quat("Z", "Y").to_euler()
    kit.material.assign(obj, material)
    return obj


def blob(name, place, size, material):
    obj = kit.stage.sphere((0, 0, 0), 1.0, detail=4, name=name)
    obj.scale, obj.location = size, place
    kit.material.assign(obj, material)
    return obj


def bowl(name, sides, depth, material, wall, round_):
    """A bath, a tray, a basin: a box with a hollow."""
    x1, x2, y1, y2, _, top = sides
    tub = solid.box(name, sides, material)
    hollow = solid.box(f"{name} hollow", (x1 + wall, x2 - wall, y1 + wall, y2 - wall, top - depth, top + 0.2), material)
    inner = hollow.modifiers.new("Round", "BEVEL")
    inner.width, inner.segments = round_, 6
    hollow.hide_render = hollow.hide_viewport = True
    cut = tub.modifiers.new("Hollow", "BOOLEAN")
    cut.object, cut.operation, cut.solver = hollow, "DIFFERENCE", "EXACT"
    soft = tub.modifiers.new("Soft", "BEVEL")
    soft.width, soft.segments, soft.limit_method = 0.012, 3, "ANGLE"
    return tub


def toilet(sides, material, around=48):
    """Round in front, flat at the back, narrower below, with its cistern when it stands on the floor."""
    x1, x2, y1, y2, bottom, top = sides
    middle, half, tall, points = (x1 + x2) / 2, (x2 - x1) / 2, top - bottom, []
    for height, wide, back in ((0, 0.62, 0.16), (0.1, 0.66, 0.14), (0.6, 0.9, 0.04), (0.93, 1, 0), (1, 0.98, 0.004)):
        nose = 1.15 * half
        for k in range(around):
            turn = math.pi * k / (around - 1)
            points.append((middle + half * wide * math.cos(turn), y1 + back + nose - nose * math.sin(turn), bottom + height * tall))
        points += [(middle - half * wide, y2, bottom + height * tall), (middle + half * wide, y2, bottom + height * tall)]
    ring = around + 2
    faces = [(r * ring + k, r * ring + (k + 1) % ring, (r + 1) * ring + (k + 1) % ring, (r + 1) * ring + k) for r in range(4) for k in range(ring)]
    mesh = bpy.data.meshes.new("Toilet")
    mesh.from_pydata(points, [], [*faces, tuple(range(4 * ring, 5 * ring))])
    mesh.shade_smooth()
    obj = bpy.data.objects.new("Toilet", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.modifiers.new("Edges", "EDGE_SPLIT").split_angle = math.radians(40)
    kit.material.assign(obj, material)
    if bottom == 0:
        solid.box("Cistern", (x1, x2, y2 - 0.17, y2, top - 0.05, 0.80), material, bevel=0.03)
    return obj


def curtain(name, x, start, end, material):
    points = [(x + 0.025 * math.sin(0.95 * k), start + (end - start) * k / 160, z) for k in range(161) for z in (0.05, 2.09)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(160)])
    mesh.shade_smooth()
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def person(eye):
    """Somebody in a wheelchair of 0.65 x 1.10 m, looking to +X. Plain on purpose: it shows a height and a place, nobody."""
    x, y, z = eye
    skin, black = kit.material.plastic("#A8765A", roughness=0.55, name="Skin"), kit.material.plastic("#23262A", roughness=0.6, name="Black")
    shirt, trousers = kit.material.fabric("#2F5D73", scale=4, name="Shirt"), kit.material.fabric("#4A4A52", scale=4, name="Trousers")
    steel = kit.material.metal("steel", roughness=0.35, name="Chair")
    lips, smile = kit.material.plastic("#6E3B30", roughness=0.6, name="Lips"), []
    for k in range(-4, 5):  # on the skin of the head, a little higher at both ends
        side, up = 0.006 * k, -0.062 + 14 * (0.006 * k) ** 2
        smile.append((x - 0.07 + 0.095 * math.sqrt(1 - (side / 0.075) ** 2 - (up / 0.12) ** 2), y + side, z + up))
    parts = [
        *(rod("Mouth", *ends, 0.0025, lips) for ends in zip(smile, smile[1:])),
        blob("Head", (x - 0.07, y, z), (0.095, 0.075, 0.12), skin),
        blob("Hair", (x - 0.095, y, z + 0.04), (0.095, 0.084, 0.115), black),
        blob("Nose", (x + 0.024, y, z - 0.025), (0.016, 0.012, 0.02), skin),
        rod("Neck", (x - 0.1, y, z - 0.23), (x - 0.085, y, z - 0.07), 0.05, skin),
        blob("Chest", (x - 0.12, y, 0.8), (0.115, 0.185, 0.21), shirt),
        rod("Yoke", (x - 0.12, y - 0.16, 0.91), (x - 0.12, y + 0.16, 0.91), 0.07, shirt),
        blob("Hips", (x - 0.12, y, 0.57), (0.15, 0.18, 0.12), trousers),
        solid.box("Seat", (x - 0.32, x + 0.14, y - 0.2, y + 0.2, 0.44, 0.49), black, bevel=0.01),
        solid.box("Back", (x - 0.35, x - 0.32, y - 0.2, y + 0.2, 0.5, 0.92), black, bevel=0.01),
    ]
    for side in (-1, 1):
        parts += [
            blob("Eye", (x + 0.018, y + side * 0.031, z + 0.005), (0.008, 0.012, 0.007), black),
            blob("Shoulder", (x - 0.12, y + side * 0.16, 0.91), (0.07, 0.07, 0.07), shirt),
            rod("Arm", (x - 0.12, y + side * 0.185, 0.9), (x - 0.06, y + side * 0.24, 0.68), 0.042, shirt),
            rod("Forearm", (x - 0.06, y + side * 0.24, 0.68), (x + 0.16, y + side * 0.2, 0.66), 0.034, skin),
            rod("Thigh", (x - 0.1, y + side * 0.09, 0.56), (x + 0.3, y + side * 0.09, 0.56), 0.075, trousers),
            rod("Leg", (x + 0.3, y + side * 0.09, 0.56), (x + 0.38, y + side * 0.09, 0.14), 0.05, trousers),
            rod("Frame", (x - 0.33, y + side * 0.21, 0.46), (x + 0.26, y + side * 0.21, 0.46), 0.011, steel),
            rod("Front", (x + 0.26, y + side * 0.21, 0.46), (x + 0.38, y + side * 0.16, 0.1), 0.011, steel),
            rod("Handle", (x - 0.33, y + side * 0.21, 0.46), (x - 0.37, y + side * 0.21, 0.94), 0.011, steel),
            solid.box("Foot rest", (x + 0.34, x + 0.52, y + side * 0.09 - 0.07, y + side * 0.09 + 0.07, 0.09, 0.105), black, bevel=0.003),
        ]
        for name, place, radius, thick, material in (
            ("Wheel", (x - 0.2, y + side * 0.3, 0.3), 0.285, 0.015, black),
            ("Hand rim", (x - 0.2, y + side * 0.318, 0.3), 0.255, 0.007, steel),
            ("Caster", (x + 0.2, y + side * 0.2, 0.07), 0.055, 0.015, black),
        ):
            ring = kit.stage.torus(place, radius, thick, name=name)
            ring.rotation_euler.x = math.pi / 2
            kit.material.assign(ring, material)
            parts.append(ring)
        for k in range(10):
            turn = math.tau * k / 10
            hub, rim = (x - 0.2, y + side * 0.29, 0.3), (x - 0.2 + 0.28 * math.cos(turn), y + side * 0.3, 0.3 + 0.28 * math.sin(turn))
            parts.append(rod("Spoke", hub, rim, 0.0018, steel))
    return parts
