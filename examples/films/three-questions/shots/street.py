"""The invented street of assets/data/street.json. What hides the child (kerbs, vehicles below 1.3 m) has the measures of examples/places/crossing;
the houses are scenery. street.make(version, look, houses) builds one street around the origin of the plan and returns the empty that carries it.
"""

import json
import math
import random

import bmesh
import bpy
import figure
from mathutils import Vector

import numpy as np
from hf_scene import kit
from hf_scene.kit import solid

PLAN = {}
START, END = -92.0, 78.0


def read(ctx):
    PLAN.update(json.loads(ctx.asset("data/street.json").read_text()))


# ---- materials


def speckled(name, color, sizes, amounts, roughness=0.85, bump=0.0):
    """A colour with stains of several sizes (metres), by the coordinates of the world."""
    material = kit.material.plastic(color, roughness=roughness, name=name)
    tree = material.node_tree
    nodes, links, shader = tree.nodes, tree.links, tree.nodes["Principled BSDF"]
    where = nodes.new("ShaderNodeNewGeometry")
    total = None
    for size, amount in zip(sizes, amounts):
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 1 / size, 3
        links.new(where.outputs["Position"], noise.inputs["Vector"])
        part = nodes.new("ShaderNodeMapRange")
        part.inputs["From Min"].default_value, part.inputs["From Max"].default_value = 0.3, 0.7
        part.inputs["To Min"].default_value, part.inputs["To Max"].default_value = 1 - amount, 1 + amount
        links.new(noise.outputs[0], part.inputs["Value"])
        if total is None:
            total = part.outputs[0]
        else:
            both = nodes.new("ShaderNodeMath")
            both.operation = "MULTIPLY"
            links.new(total, both.inputs[0])
            links.new(part.outputs[0], both.inputs[1])
            total = both.outputs[0]
    tint = nodes.new("ShaderNodeVectorMath")
    tint.operation = "SCALE"
    tint.inputs[0].default_value = kit.rgb(color)
    links.new(total, tint.inputs["Scale"])
    links.new(tint.outputs[0], shader.inputs["Base Color"])
    if bump:
        relief = nodes.new("ShaderNodeBump")
        relief.inputs["Strength"].default_value, relief.inputs["Distance"].default_value = bump, 0.004
        links.new(noise.outputs[0], relief.inputs["Height"])
        links.new(relief.outputs[0], shader.inputs["Normal"])
    return material


def laid(name, color, joint, wide, high, gap, axes="xy", offset=0.5, wobble=0.06, roughness=0.8, shift=(0, 0)):
    """Slabs, stones or roof tiles in rows, by the coordinates of the world."""
    material = kit.material.plastic(color, roughness=roughness, name=name)
    tree = material.node_tree
    nodes, links, shader = tree.nodes, tree.links, tree.nodes["Principled BSDF"]
    where, split, join, brick, relief = (nodes.new(f"ShaderNode{k}") for k in ("NewGeometry", "SeparateXYZ", "CombineXYZ", "TexBrick", "Bump"))
    links.new(where.outputs["Position"], split.inputs[0])
    for k, axis in enumerate(axes):
        move = nodes.new("ShaderNodeMath")
        move.inputs[1].default_value = shift[k]
        links.new(split.outputs["xyz".index(axis)], move.inputs[0])
        links.new(move.outputs[0], join.inputs[k])
    links.new(join.outputs[0], brick.inputs["Vector"])
    r, g, b = kit.rgb(color)
    for key, factor in (("Color1", 1 + wobble), ("Color2", 1 - 1.5 * wobble)):
        brick.inputs[key].default_value = (r * factor, g * factor, b * factor, 1)
    brick.inputs["Mortar"].default_value = (*kit.rgb(joint), 1)
    for key, value in {"Scale": 1.0, "Mortar Size": gap, "Mortar Smooth": 0.2, "Brick Width": wide, "Row Height": high}.items():
        brick.inputs[key].default_value = value
    brick.offset = offset
    links.new(brick.outputs["Color"], shader.inputs["Base Color"])
    relief.invert, relief.inputs["Strength"].default_value, relief.inputs["Distance"].default_value = True, 0.5, 0.004
    links.new(brick.outputs["Fac"], relief.inputs["Height"])
    links.new(relief.outputs[0], shader.inputs["Normal"])
    return material


def paint(color, name="Car paint"):
    return kit.material._new(name, color, roughness=0.45, metallic=0.0, coat_weight=1.0, coat_roughness=0.04)[0]


def looks():
    m = kit.material
    return {
        "asphalt": speckled("Asphalt", "#56585B", (3.0, 0.35, 0.012), (0.10, 0.06, 0.28), 0.9, 0.5), "slabs": laid("Slabs", "#B9B2A6", "#8E887D", 0.60, 0.40, 0.006),
        "kerb": laid("Kerb stone", "#A9A59D", "#6F6B64", 1.0, 3.0, 0.008), "white": speckled("Road paint", "#ECEAE3", (0.5, 0.03), (0.05, 0.10), 0.7),
        "glass": m._new("Car glass", "#10161B", roughness=0.03, specular_ior_level=0.8)[0], "black": m.plastic("#17181A", roughness=0.65, name="Trim"), "rubber": m.plastic("#141516", roughness=0.85, name="Rubber"),
        "steel": m.metal("aluminium", 0.32, name="Rims"), "lamp": m._new("Lamps", "#DDE3E8", roughness=0.05, coat_weight=1.0)[0], "red": m._new("Back lamps", "#8E140C", roughness=0.12, coat_weight=1.0)[0],
        "van": paint("#E9E9E5", "Van paint"), "car": [paint(c) for c in ("#5F7C92", "#23282E", "#8E2F2A", "#C9CDD0", "#3E5A4C")], "plate": m.plastic("#E4E4DF", roughness=0.5, name="Plate"),
        "stone": speckled("Stone", "#D6CCBA", (1.2, 0.05), (0.06, 0.05), 0.85), "plinth": speckled("Plinth", "#A79F92", (1.0, 0.05), (0.08, 0.06), 0.9),
        "walls": [speckled(f"Wall {c}", c, (2.5, 0.5, 0.02), (0.05, 0.03, 0.03), 0.92, 0.25) for c in ("#E6D8BF", "#D8B99A", "#EDE6D8", "#CFC4B2", "#E0C7A8", "#D9D3C8")],
        "roofs": [laid("Roof tiles", c, "#3C2A22", 0.25, 0.22, 0.02, "xz", 0.5, 0.16, 0.85) for c in ("#8A5542", "#7B4B3B", "#5B6068")],
        "sash": m.plastic("#F1EEE6", roughness=0.5, name="Window frames"), "panes": [m._new(f"Pane {c}", c, roughness=0.04, specular_ior_level=0.7)[0] for c in ("#26313A", "#3A444B", "#59605F")],
        "shutters": [m.plastic(c, roughness=0.6, name="Shutters") for c in ("#6E8A8C", "#7C8F78", "#A8A395", "#54708A", "#B0634A")], "doors": [m.plastic(c, roughness=0.4, name="Door") for c in ("#3F5D54", "#6B3B2E", "#2F4358", "#8A6A48")],
        "iron": m.plastic("#2C2F33", roughness=0.5, name="Iron"), "zinc": m.metal("#9AA0A4", 0.5, name="Zinc"), "leaf": speckled("Leaves", "#5F7D45", (0.5, 0.08), (0.25, 0.35), 0.8), "bark": m.plastic("#6A5A48", roughness=0.9, name="Bark"),
    }  # fmt: skip


# ---- shapes


def boxes(name, sides, material):
    """Many boxes in one mesh: (x from, x to, y from, y to, bottom, top)."""
    if not sides:
        return None
    s = np.array(sides, float)
    corner = [(0, 2, 4), (1, 2, 4), (1, 3, 4), (0, 3, 4), (0, 2, 5), (1, 2, 5), (1, 3, 5), (0, 3, 5)]
    points = np.stack([s[:, list(c)] for c in corner], 1).reshape(-1, 3)
    quads = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    faces = [tuple(8 * i + k for k in quad) for i in range(len(s)) for quad in quads]
    data = bpy.data.meshes.new(name)
    data.from_pydata(points.tolist(), [], faces)
    data.materials.append(material)
    return figure.place(data)


def prism(name, points, width, material, bevel=0.05, lean=None):
    """A side view (x, z) pushed sideways by `width`, nose at x = 0, looking at +X. lean(z): how much each side comes in at a height."""
    lean, n = lean or (lambda z: 0.0), len(points)
    verts = [(-x, s * (width / 2 - lean(z)), z) for s in (-1, 1) for x, z in points]
    faces = [tuple(range(n)), tuple(range(n, 2 * n))[::-1]] + [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)]
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    edit = bmesh.new()
    edit.from_mesh(data)
    bmesh.ops.recalc_face_normals(edit, faces=edit.faces)
    edit.to_mesh(data)
    edit.free()
    obj = figure.place(data)
    data.materials.append(material)
    if bevel:
        data.shade_smooth()
        soft = obj.modifiers.new("Soft", "BEVEL")
        soft.width, soft.segments, soft.limit_method, soft.angle_limit, soft.harden_normals = bevel, 5, "ANGLE", math.radians(18), True
    return obj


def ribbon(name, path, half, material, out=0.012, edge=0.0):
    """A pane that follows a side view (x, z) across the vehicle, a little outside of it: a windscreen."""
    points = []
    for i, (x, z) in enumerate(path):
        a, b = path[max(i - 1, 0)], path[min(i + 1, len(path) - 1)]
        nx, nz = -(b[1] - a[1]), b[0] - a[0]
        far = math.hypot(nx, nz)
        for s in (-1, 1):
            points.append((-(x + out * nx / far), s * (half - edge * i / (len(path) - 1)), z + out * nz / far))
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(path) - 1)])
    data.materials.append(material)
    data.shade_smooth()
    return figure.place(data)


def side_pane(name, points, y, material, thick=0.012, lean=None):
    """A flat shape (x, z) on a side of a vehicle."""
    lean, n = lean or (lambda z: 0.0), len(points)
    s = math.copysign(1, y)
    verts = [(-x, y - s * lean(z), z) for x, z in points] + [(-x, y + s * thick - s * lean(z), z) for x, z in points]
    faces = [tuple(range(n)), tuple(range(n, 2 * n))[::-1]] + [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)]
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.materials.append(material)
    return figure.place(data)


def wheel(x, y, radius, look):
    s, made = math.copysign(1, y), []
    for name, at, r, deep, material, bevel in (("Arch", y - s * 0.115, radius * 1.17, 0.232, look["black"], 0.0), ("Tyre", y - s * 0.10, radius, 0.215, look["rubber"], 0.03), ("Rim", y - s * 0.055, radius * 0.66, 0.13, look["steel"], 0.012), ("Dish", y - s * 0.045, radius * 0.56, 0.115, look["black"], 0.0)):  # fmt: skip
        ring = kit.stage.cylinder((-x, at, radius), r, deep, bevel=bevel, sides=48, name=name)
        ring.rotation_euler.x = math.pi / 2
        kit.material.assign(ring, material)
        made.append(ring)
    for k in range(5):
        turn = math.tau * k / 5 + x
        end = (-x + math.cos(turn) * radius * 0.60, y + s * 0.008, radius + math.sin(turn) * radius * 0.60)
        made.append(figure.rod("Spoke", (-x, y + s * 0.012, radius), end, radius * 0.085, look["steel"], 10))
    return made


def van(look):
    spec, made = PLAN["vehicles"]["van"], []
    half = spec["width"] / 2
    lean = lambda z: 0.16 * max(z - 1.32, 0) ** 1.2  # noqa: E731  # straight up to 1.32 m: what hides the child is the box of the plan
    body = [*spec["body"][:-1], (5.4, 0.35)]
    fine = []
    for (x1, z1), (x2, z2) in zip(body, body[1:] + body[:1]):  # points on the way up, so that the sides can lean
        steps = 6 if max(z1, z2) > 1.32 and abs(z1 - z2) > 0.3 else 1
        fine += [(x1 + (x2 - x1) * k / steps, z1 + (z2 - z1) * k / steps) for k in range(steps)]
    made.append(prism("Van", fine, spec["width"], look["van"], 0.06, lean))
    made.append(ribbon("Windscreen", [(0.86, 1.30), (1.12, 1.54), (1.35, 1.76), (1.53, 2.07), (1.68, 2.33)], half - 0.13, look["glass"], 0.014, 0.10))
    made.append(ribbon("Grille", [(0.0, 0.62), (0.0, 0.80)], 0.55, look["black"], 0.008))
    made.append(prism("Bumper", [(-0.03, 0.30), (-0.03, 0.56), (0.35, 0.56), (0.35, 0.30)], spec["width"] - 0.02, look["black"], 0.03))
    for s in (-1, 1):
        made.append(side_pane("Door glass", [(1.22, 1.40), (1.62, 1.86), (1.86, 2.12), (2.42, 2.12), (2.42, 1.40)], s * half, look["glass"], 0.008, lean))
        made.append(side_pane("Strip", [(1.45, 0.72), (1.45, 0.82), (5.3, 0.82), (5.3, 0.72)], s * half, look["black"], 0.010))
        for x, low, high in ((1.12, 0.55, 1.33), (2.52, 0.45, 2.30), (3.95, 0.45, 2.36)):  # gaps of the doors
            made.append(side_pane("Gap", [(x, low), (x, high), (x + 0.010, high), (x + 0.010, low)], s * half, look["black"], 0.002, lean))
        made.append(side_pane("Rail", [(2.6, 1.30), (2.6, 1.325), (5.2, 1.325), (5.2, 1.30)], s * half, look["black"], 0.004))
        for x in (2.30, 2.66):
            made.append(side_pane("Handle", [(x, 1.12), (x, 1.15), (x + 0.16, 1.15), (x + 0.16, 1.12)], s * half, look["black"], 0.022))
        mirror = kit.stage.box((-1.30, s * (half + 0.12), 1.56), (0.10, 0.19, 0.30), 0.04, "Mirror")
        lamp = kit.stage.box((-0.075, s * (half - 0.25), 0.84), (0.20, 0.36, 0.17), 0.05, "Head lamp")
        back = kit.stage.box((-5.385, s * (half - 0.09), 1.12), (0.06, 0.12, 0.62), 0.02, "Back lamp")
        for obj, material in ((mirror, look["black"]), (lamp, look["lamp"]), (back, look["red"])):
            kit.material.assign(obj, material)
            made.append(obj)
        for x in (0.95, 4.35):
            made += wheel(x, s * half, 0.35, look)
    for x, z in ((0.035, 0.44), (-5.41 * -1, 0.62)):
        plate = kit.stage.box((-x + (0.07 if x < 1 else 0), 0, z), (0.02, 0.5, 0.11), 0.004, "Plate")
        kit.material.assign(plate, look["plate"])
        made.append(plate)
    made.append(ribbon("Rear glass", [(5.4, 2.15), (5.4, 1.45)], 0.72, look["glass"], 0.012))
    return made


def car(look, color):
    spec, made = PLAN["vehicles"]["car"], []
    half = spec["width"] / 2
    low = lambda z: 0.05 * max(z - 0.72, 0) / 0.25  # noqa: E731
    made.append(prism("Car", spec["body"], spec["width"], color, 0.075, low))
    cabin, wide = spec["cabin"], spec["cabin_width"]
    lean = lambda z: 0.20 * (z - 0.94) / 0.52  # noqa: E731
    made.append(prism("Cabin", cabin, wide + 0.10, color, 0.05, lean))
    made.append(ribbon("Windscreen", [(1.08, 0.985), (1.40, 1.19), (1.70, 1.385)], wide / 2 - 0.02, look["glass"], 0.014, 0.12))
    made.append(ribbon("Rear glass", [(3.27, 1.375), (3.55, 1.19), (3.82, 1.005)], wide / 2 - 0.14, look["glass"], 0.014, -0.10))
    made.append(prism("Lower", [(0.05, 0.22), (0.05, 0.36), (4.0, 0.36), (4.0, 0.22)], spec["width"] - 0.05, look["black"], 0.02))
    made.append(ribbon("Grille", [(0.0, 0.42), (0.0, 0.56)], 0.50, look["black"], 0.006))
    for s in (-1, 1):
        y = s * (wide / 2 + 0.05)
        made.append(side_pane("Glass", [(1.30, 0.985), (1.80, 1.345), (2.32, 1.385), (2.32, 0.985)], y, look["glass"], 0.007, lean))
        made.append(side_pane("Glass", [(2.40, 0.985), (2.40, 1.385), (3.12, 1.355), (3.56, 0.985)], y, look["glass"], 0.007, lean))
        for x in (1.22, 2.36, 3.36):
            made.append(side_pane("Gap", [(x, 0.36), (x, 0.90), (x + 0.008, 0.90), (x + 0.008, 0.36)], s * half, look["black"], 0.002, low))
        for x in (2.12, 3.14):
            made.append(side_pane("Handle", [(x, 0.80), (x, 0.825), (x + 0.15, 0.825), (x + 0.15, 0.80)], s * half, color, 0.022, low))
        mirror = kit.stage.box((-1.42, s * (half + 0.06), 1.00), (0.10, 0.17, 0.12), 0.04, "Mirror")
        lamp = kit.stage.box((-0.09, s * (half - 0.27), 0.655), (0.20, 0.36, 0.11), 0.045, "Head lamp")
        back = kit.stage.box((-4.00, s * (half - 0.20), 0.78), (0.12, 0.30, 0.12), 0.03, "Back lamp")
        for obj, material in ((mirror, color), (lamp, look["lamp"]), (back, look["red"])):
            kit.material.assign(obj, material)
            made.append(obj)
        for x in (0.78, 3.25):
            made += wheel(x, s * half, 0.31, look)
    plate = kit.stage.box((-4.06, 0, 0.56), (0.02, 0.5, 0.11), 0.004, "Plate")
    front = kit.stage.box((0.008, 0, 0.40), (0.02, 0.46, 0.10), 0.004, "Plate")
    for obj in (plate, front):
        kit.material.assign(obj, look["plate"])
    return [*made, plate, front]


def houses(look, rng):
    """Plain town houses on both sides, with a square at the end. Real openings: the windows lie 16 cm deep."""
    far = PLAN["parking_width"] + PLAN["lane_width"] * PLAN["lanes"] + 2.6
    walls, frames, sills, panes = {}, [], [], {}
    shutters, doors, plinths, iron, zinc = {}, {}, [], [], []
    for side, line in ((-1, -PLAN["pavement_width"]), (1, far)):
        x, before = START - 4.0, None
        while x < END:
            bays = rng.choice((3, 3, 4, 5))
            step, floors, high = rng.uniform(2.15, 2.5), rng.choice((2, 3, 3)), rng.uniform(2.95, 3.15)
            wide, tall = bays * step + 0.5, floors * high + 0.45
            tint = rng.choice([k for k in range(len(look["walls"])) if k != before])
            before, shut, roof = tint, rng.randrange(len(look["shutters"])) if rng.random() < 0.65 else None, rng.randrange(len(look["roofs"]))
            out = lambda deep, thick: (line - side * 0 + min(side * deep, side * (deep + thick)), line + max(side * deep, side * (deep + thick)))  # noqa: E731, B023
            wall, entrance = walls.setdefault(tint, []), rng.randrange(bays)
            top = 0.14
            wall.append((x, x + wide, *out(0.20, 6.8), 0, tall))
            rows = [(0.14 + high * f + (0.85 if f == 0 else 0.62), 0.14 + high * f + 2.35) for f in range(floors)]
            for f, (low, up) in enumerate(rows):
                wall.append((x, x + wide, *out(0, 0.20), top, low if f else 0.14 + 0.02))
                left = x
                for b in range(bays):
                    middle, half = x + 0.25 + (b + 0.5) * step, 0.52
                    is_door = f == 0 and b == entrance
                    bottom = 0.14 if is_door else low
                    wall.append((left, middle - half, *out(0, 0.20), top if f == 0 else low, up))
                    if f == 0 and not is_door:
                        wall.append((middle - half, middle + half, *out(0, 0.20), top, low))
                    left = middle + half
                    for a, c in ((middle - half - 0.13, middle - half), (middle + half, middle + half + 0.13)):
                        frames.append((a, c, *out(-0.025, 0.05), bottom, up + 0.16))
                    frames.append((middle - half, middle + half, *out(-0.025, 0.05), up, up + 0.16))
                    if is_door:
                        doors.setdefault(rng.randrange(len(look["doors"])), []).extend([(middle - half, middle + half, *out(0.13, 0.05), 0.20, up - 0.42), *[(middle + s * 0.26 - 0.19, middle + s * 0.26 + 0.19, *out(0.115, 0.03), z, z + h) for s in (-1, 1) for z, h in ((0.36, 0.55), (1.02, 0.80))]])  # fmt: skip
                        panes.setdefault(0, []).append((middle - half, middle + half, *out(0.15, 0.02), up - 0.36, up))
                        plinths.append((middle - half, middle + half, *out(-0.06, 0.26), 0.14, 0.20))
                        continue
                    sills.append((middle - half - 0.10, middle + half + 0.10, *out(-0.07, 0.25), low - 0.07, low))
                    panes.setdefault(rng.randrange(len(look["panes"])), []).append((middle - half, middle + half, *out(0.16, 0.02), low, up))
                    for a, c, z0, z1 in ((-half, -half + 0.06, low, up), (half - 0.06, half, low, up), (-half, half, low, low + 0.07), (-half, half, up - 0.06, up), (-0.045, 0.045, low, up), (-half, half, low + (up - low) * 0.66, low + (up - low) * 0.66 + 0.035)):
                        shutters.setdefault("sash", []).append((middle + a, middle + c, *out(0.12, 0.05), z0, z1))
                    if shut is not None:
                        for s in (-1, 1):
                            a, c = sorted((middle + s * (half + 0.14), middle + s * (half + 0.14 + 0.50)))
                            shutters.setdefault(shut, []).append((a, c, *out(-0.045, 0.035), low, up))
                            shutters[shut] += [(a + 0.05, c - 0.05, *out(-0.058, 0.015), z, z + 0.045) for z in np.arange(low + 0.08, up - 0.08, 0.075)]
                wall.append((left, x + wide, *out(0, 0.20), top if f == 0 else low, up))
                top = up
            wall.append((x, x + wide, *out(0, 0.20), top, tall))
            plinths.append((x, x + 0.25 + entrance * step + step / 2 - 0.65, *out(-0.03, 0.05), 0.14, 0.62))
            plinths.append((x + 0.25 + entrance * step + step / 2 + 0.65, x + wide, *out(-0.03, 0.05), 0.14, 0.62))
            frames += [(x, x + wide, *out(-0.06, 0.08), 0.14 + high - 0.10, 0.14 + high + 0.04), (x, x + wide, *out(-0.14, 0.16), tall - 0.20, tall - 0.06), (x, x + wide, *out(-0.24, 0.30), tall - 0.06, tall + 0.04)]
            zinc += [(x, x + wide, *out(-0.36, 0.13), tall + 0.0, tall + 0.10), (x + 0.06, x + 0.15, *out(-0.12, 0.09), 0.3, tall)]
            y0, y1, rise = line - side * 0.30, line + side * 3.5, 1.75
            ridge = [(x, y0, tall + 0.06), (x + wide, y0, tall + 0.06), (x + wide, y1, tall + rise), (x, y1, tall + rise), (x + wide, line + side * 7, tall + 0.04), (x, line + side * 7, tall + 0.04)]
            data = bpy.data.meshes.new("Roof")
            data.from_pydata(ridge, [], [(0, 1, 2, 3), (3, 2, 4, 5), (0, 3, 5), (1, 4, 2)])
            data.materials.append(look["roofs"][roof])
            figure.place(data)
            at = x + rng.uniform(0.6, wide - 1.4)
            plinths.append((at, at + 0.95, min(y1 - 0.3, y1 + 0.3), max(y1 - 0.3, y1 + 0.3), tall + 1.0, tall + rise + 0.9))
            x += wide
    for tint, sides in walls.items():
        boxes("Walls", sides, look["walls"][tint])
    for kind, sides in panes.items():
        boxes("Panes", sides, look["panes"][kind])
    for kind, sides in shutters.items():
        boxes("Shutters", sides, look["sash"] if kind == "sash" else look["shutters"][kind])
    for kind, sides in doors.items():
        boxes("Doors", sides, look["doors"][kind])
    for name, sides, material in (("Stone", frames + sills, look["stone"]), ("Plinths", plinths, look["plinth"]), ("Zinc", zinc, look["zinc"])):
        boxes(name, sides, material)
    far_kerb = PLAN["parking_width"] + PLAN["lane_width"] * PLAN["lanes"]
    for x in range(-84, 80, 24):  # lamps, on the other side of the street only
        for a, b, r in (((x, far_kerb + 0.45, 0.14), (x, far_kerb + 0.45, 4.6), 0.045), ((x, far_kerb + 0.45, 4.58), (x, far_kerb - 0.25, 4.75), 0.03)):
            figure.rod("Lamp post", a, b, r, look["iron"])
        boxes("Lantern", [(x - 0.12, x + 0.12, far_kerb - 0.62, far_kerb - 0.18, 4.70, 4.78)], look["iron"])
    square_and_trees(look, rng)


def square_and_trees(look, rng):
    solid.slab("Square", [(78, -60), (260, -60), (260, 70), (78, 70)], -0.2, 0.10, look["slabs"])
    solid.slab("End house", [(128, -50), (142, -50), (142, 60), (128, 60)], 0, 12, look["walls"][2])
    boxes("End windows", [(127.9, 128.05, y, y + 1.2, z, z + 1.9) for y in np.arange(-48, 58, 3.0) for z in (1.2, 4.6, 8.0)], look["panes"][1])
    boxes("End roof", [(127.5, 142.5, -50.5, 60.5, 12, 12.4), (129, 141, -49, 59, 12.4, 14.5)], look["roofs"][2])
    solid.slab("Start house", [(-110, -40), (-97, -40), (-97, 50), (-110, 50)], 0, 10.5, look["walls"][1])
    crowns = []
    for seed in range(3):
        leaves = np.random.default_rng(seed)
        count = 9000
        way = leaves.normal(size=(26, 3))
        lumps = way / np.linalg.norm(way, axis=1)[:, None] * leaves.uniform(0.1, 1, (26, 1)) ** (1 / 3) * 0.72
        way = leaves.normal(size=(count, 3))
        middle = lumps[leaves.integers(0, 26, count)] + way / np.linalg.norm(way, axis=1)[:, None] * leaves.uniform(0.2, 1, (count, 1)) ** (1 / 3) * 0.36
        a, b = leaves.normal(size=(2, count, 3))
        a /= np.linalg.norm(a, axis=1)[:, None]
        b = np.cross(a, b)
        b /= np.linalg.norm(b, axis=1)[:, None]
        size = 0.030 * leaves.uniform(0.7, 1.3, (count, 1))
        data = bpy.data.meshes.new("Crown")
        data.from_pydata(np.stack([middle - a * size - b * size, middle + a * size - b * size, middle + a * size + b * size, middle - a * size + b * size], 1).reshape(-1, 3).tolist(), [], np.arange(4 * count).reshape(-1, 4).tolist())
        data.materials.append(look["leaf"])
        crowns.append(data)
    for k in range(14):
        x, y, r = rng.uniform(86, 112), -22 + 3.9 * k + rng.uniform(-1, 1), rng.uniform(2.3, 3.2)
        crown = figure.place(rng.choice(crowns))
        crown.location, crown.scale, crown.rotation_euler.z = (x, y, 2.6 + r), (r, r, r * 1.1), rng.uniform(0, 6)
        figure.rod("Trunk", (x, y, 0), (x, y, 2.6 + r), 0.16, look["bark"])


def ground(version, look):
    parking, road, kerb, cross = PLAN["parking_width"], PLAN["lane_width"] * PLAN["lanes"], PLAN["kerb_height"], PLAN["crossing_length"]
    far, gap, built = parking + road, PLAN["gap"][version], version in ("built", "both")
    solid.slab("Road", [(START - 6, -0.2), (END, -0.2), (END, far + 0.2), (START - 6, far + 0.2)], -0.2, 0, look["asphalt"])
    near = [(START - 6, -PLAN["pavement_width"] - 0.3), (END, -PLAN["pavement_width"] - 0.3), (END, 0)]
    if built:  # the pavement comes out to the edge of the lane, beside the free metres and the crossing
        near += [(cross + 2.2, 0), (cross + 1.0, parking), (-gap + 1.0, parking), (-gap + 0.2, 0)]
    near += [(START - 6, 0)]
    solid.slab("Pavement", near, -0.2, kerb, look["slabs"], 0.02)
    line = near[2:]
    for (x1, y1), (x2, y2) in zip(line, line[1:]):  # a row of kerb stones along the edge
        length = math.hypot(x2 - x1, y2 - y1)
        nx, ny = -(y2 - y1) / length * 0.16, (x2 - x1) / length * 0.16
        solid.slab("Kerb", [(x1, y1), (x2, y2), (x2 - nx * -1, y2 - ny * -1), (x1 - nx * -1, y1 - ny * -1)], kerb, kerb + 0.003, look["kerb"])
    solid.slab("Far pavement", [(START - 6, far), (END, far), (END, far + 2.9), (START - 6, far + 2.9)], -0.2, kerb, look["slabs"], 0.02)
    solid.slab("Far kerb", [(START - 6, far), (END, far), (END, far + 0.16), (START - 6, far + 0.16)], kerb, kerb + 0.003, look["kerb"])
    y, bands = parking + 0.25 if built else 0.25, []
    while y < far - 0.4:
        bands.append((0, cross, y, y + 0.5, 0, 0.006))
        y += 1.1
    x = START
    while x < END:
        if not -4 < x < cross + 1:
            bands.append((x, x + 1.5, parking + 2.94, parking + 3.06, 0, 0.005))
        x += 5
    first = gap if version != "today" else 0.4
    bands.append((-first - 0.1, -first, 0.05, parking, 0, 0.005))
    x = -first
    while x > START:
        bands.append((x - 1.0, x, parking - 0.1, parking, 0, 0.005))
        x -= 2.0
    boxes("Paint", bands, look["white"])
    edge = parking if built else 0.0
    for i in range(int(cross / 0.12)):  # studs that a cane finds
        for j in range(3):
            stud = kit.stage.cylinder((0.06 + i * 0.12, edge - 0.55 - j * 0.12, kerb + 0.003), 0.03, 0.012, 0.003, 16, name="Stud")
            kit.material.assign(stud, look["white"])


def parked(version, look):
    x, colors, made = -PLAN["gap"][version], iter([0, 1, 2, 3, 4, 0, 3, 1]), []
    for kind in ["van", *PLAN["row"], *PLAN["row"]]:
        spec = PLAN["vehicles"][kind]
        parts = van(look) if kind == "van" else car(look, look["car"][next(colors, 1)])
        whole = figure.together(parts, f"Parked {kind}")
        whole.location = (x, PLAN["from_kerb"] + spec["width"] / 2, 0)
        made += parts
        x -= max(p[0] for p in spec["body"]) + PLAN["between_parked"]
        if x < START + 8:
            break
    return made


def child_place(version):
    who = PLAN["child"]
    return Vector((who["x"], who["y_built_out"] if version in ("built", "both") else who["y"], PLAN["kerb_height"]))


def make(version, look):
    """One street without its houses. Returns its handle, the child and the parked vehicles (their parts)."""
    before = set(bpy.data.objects)
    ground(version, look)
    vehicles = parked(version, look)
    parts = figure.child(PLAN["child"]["height"])
    you = figure.together(parts, "Child")
    you.location, you.rotation_euler.z = child_place(version), math.pi / 2  # looks at the road
    return figure.together([o for o in bpy.data.objects if o not in before], f"Street {version}"), parts, vehicles


def scenery(look, seed=11):
    """The houses, in a collection that each street shows at its place."""
    before = set(bpy.data.objects)
    houses(look, random.Random(seed))
    group = bpy.data.collections.new("Houses")
    for obj in [o for o in bpy.data.objects if o not in before]:
        for home in list(obj.users_collection):
            home.objects.unlink(obj)
        group.objects.link(obj)
    return group


def show(group, place):
    obj = bpy.data.objects.new("Houses", None)
    obj.instance_type, obj.instance_collection, obj.location = "COLLECTION", group, place
    bpy.context.scene.collection.objects.link(obj)


def daylight(scene):
    kit.light.sky(elevation=40, rotation=-152, strength=0.075, haze=1.4)
    scene.view_settings.look, scene.view_settings.exposure = "AgX - Medium High Contrast", 0.1
