"""How the street looks: vehicles, a child of wood, houses. What hides the child has the sizes of street.json, the rest is drawn."""

import math

import bmesh
import bpy

from hf_scene import kit


def make():
    m = kit.material
    colors = {
        "white": "#F1EFE8", "windows": "#1E2A33", "rubber": "#1B1C1E", "lamp": "#E9EDF0", "red": "#A3170F", "coat": "#F5B400", "wood": "#C98F68",
        "hat": "#C0321C", "bag": "#2657A8", "roof": "#7A5A4B", "frame": "#F3F1EB", "pane": "#46545E", "door": "#54695E", "leaf": "#5C7350",
    }  # fmt: skip
    looks = {name: m.plastic(color, roughness=0.1 if name in ("windows", "pane", "lamp") else 0.6, name=name.capitalize()) for name, color in colors.items()}
    looks |= {"asphalt": m.concrete("#5C5E61", 1.2, "Asphalt"), "pavement": m.concrete("#BDB5A8", 1.0, "Pavement"), "steel": m.metal("aluminium", 0.35, name="Rims")}
    looks["walls"] = [m.concrete(color, 0.6, "Wall") for color in ("#E4D8C3", "#D9C3A9", "#E9E4DA", "#CFC6BA")]
    looks["paint"] = {"van": [m.ceramic("#E8E8E4", 0.3, "Van")], "car": [m.ceramic(color, 0.3, "Car") for color in ("#B9BDB8", "#6E8797", "#3F4A52", "#7A4438")]}
    return looks


def mesh(name, points, faces, material, bevel=0.0):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], faces)
    edit = bmesh.new()
    edit.from_mesh(data)
    bmesh.ops.recalc_face_normals(edit, faces=edit.faces)
    edit.to_mesh(data)
    edit.free()
    data.materials.append(material)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    if bevel:
        soft = obj.modifiers.new("Soft", "BEVEL")
        soft.width, soft.segments, soft.limit_method, soft.angle_limit = bevel, 4, "ANGLE", math.radians(25)
        data.shade_smooth()
        obj.modifiers.new("Normals", "WEIGHTED_NORMAL")
    return obj


def boxes(name, sides, material):
    """Many boxes in one mesh: (x from, x to, y from, y to, bottom, top)."""
    points = [(s[i], s[2 + j], s[4 + k]) for s in sides for k in (0, 1) for i, j in ((0, 0), (1, 0), (1, 1), (0, 1))]
    quads = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7))
    return mesh(name, points, [[8 * n + corner for corner in quad] for n in range(len(sides)) for quad in quads], material)


def profile(name, side_view, width, material, bevel=0.05, lean=0.0):
    """A side view [metres behind the nose, height] pushed sideways; `lean`: how much the top comes in."""
    low, high, n = min(z for _, z in side_view), max(z for _, z in side_view), len(side_view)
    points = [(-x, side * (width / 2 - lean * (z - low) / (high - low)), z) for side in (-1, 1) for x, z in side_view]
    faces = [tuple(range(n)), tuple(range(n, 2 * n))] + [(i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n)]
    return mesh(name, points, faces, material, bevel)


def wheel(x, y, radius, looks):
    """A dark arch on the side of the body, the tyre, its rim: each a little further out."""
    for name, wide, deep, out, material in (("Arch", 1.16, 0.20, 0.002, "rubber"), ("Tyre", 1.0, 0.22, 0.004, "rubber"), ("Rim", 0.62, 0.03, 0.006, "steel")):
        disc = kit.stage.cylinder((x, y - math.copysign(deep / 2 - out, y), radius), radius * wide, deep, bevel=0.0, sides=48, name=name)
        disc.rotation_euler.x = math.pi / 2
        yield disc, looks[material]


def vehicle(kind, shape, nose, middle, looks, number):
    """Looks at +x, like the traffic. Returns its body."""
    paint, half, long = looks["paint"][kind][number % len(looks["paint"][kind])], shape["width"] / 2, max(x for x, _ in shape["body"])
    body = profile(f"Parked {kind}", shape["body"], shape["width"], paint, 0.07)
    if "cabin" in shape:
        roof = [(x, z) for x, z in shape["cabin"] if z > 1.3]
        parts = [profile("Cabin", shape["cabin"], shape["cabin width"], looks["windows"], 0.05, 0.12)]
        parts.append(profile("Roof", [(x, z - 0.03) for x, z in roof[::-1]] + [(x, z + 0.005) for x, z in roof], shape["cabin width"] - 0.18, paint, 0.015))
        axles, radius, light, back = (0.78, 3.25), 0.31, 0.60, (0.70, 0.86)
    else:
        parts = [profile("Windscreen", [(0.86, 1.30), (1.36, 1.76), (1.70, 2.34), (1.78, 2.34), (1.44, 1.72), (0.95, 1.24)], shape["width"] - 0.3, looks["windows"], 0.01)]
        parts.append(profile("Door windows", [(1.3, 1.42), (1.62, 1.8), (1.9, 2.05), (2.45, 2.05), (2.45, 1.42)], shape["width"] + 0.012, looks["windows"], 0.005))
        axles, radius, light, back = (0.95, 4.35), 0.35, 0.80, (0.9, 1.3)
    ends, corners = ([sorted((side * (half - inner), side * (half - 0.07))) for side in (-1, 1)] for inner in (0.45, 0.20 if long > 5 else 0.42))
    parts.append(boxes("Lamps", [(-0.12, 0.005, a, b, light, light + 0.13) for a, b in ends], looks["lamp"]))
    parts.append(boxes("Back lamps", [(-long - 0.005, -long + 0.1, a, b, *back) for a, b in corners], looks["red"]))
    parts.append(boxes("Plate", [(-long - 0.008, -long, -0.25, 0.25, 0.5, 0.61)], looks["white"]))
    for x in axles:
        for side in (-1, 1):
            for disc, material in wheel(-x, side * half, radius, looks):
                kit.material.assign(disc, material)
                parts.append(disc)
    body.location = (nose, middle, 0)
    for part in parts:
        part.parent = body
    return body


def child(x, y, z, height, looks):
    """A wooden figure in a yellow coat, about six years old. It looks at the road, +y. Returns its parts."""
    turned = [  # (radius, height) of a figure of 1.10 m
        ("Coat", [(0, 0.34), (0.165, 0.34), (0.17, 0.36), (0.135, 0.62), (0.115, 0.78), (0.06, 0.84), (0, 0.85)], "coat"),
        ("Head", [(0, 0.85), (0.06, 0.86), (0.098, 0.92), (0.104, 0.98), (0.09, 1.04), (0.05, 1.085), (0, 1.095)], "wood"),
        ("Hat", [(0.112, 0.985), (0.114, 1.0), (0.102, 1.05), (0.06, 1.092), (0, 1.1)], "hat"),
    ]
    parts = [lathe(name, line, looks[look]) for name, line, look in turned]
    for side in (-1, 1):
        arm = kit.stage.cylinder((side * 0.155, 0, 0.62), 0.038, 0.36, 0.03, name="Arm")
        arm.rotation_euler.y = -0.16 * side
        leg = kit.stage.cylinder((side * 0.065, 0, 0.2), 0.045, 0.36, 0.01, name="Leg")
        shoe = kit.stage.box((side * 0.065, 0.035, 0.035), (0.085, 0.19, 0.07), 0.03, "Shoe")
        for part, look in ((arm, "coat"), (leg, "rubber"), (shoe, "hat")):
            kit.material.assign(part, looks[look])
            parts.append(part)
    bag = kit.stage.box((0, -0.15, 0.64), (0.22, 0.13, 0.28), 0.04, "School bag")
    kit.material.assign(bag, looks["bag"])
    whole = bpy.data.objects.new("Child", None)
    bpy.context.scene.collection.objects.link(whole)
    for part in [*parts, bag]:
        part.parent = whole
    whole.location, whole.scale = (x, y, z), [height / 1.10] * 3
    return [*parts, bag]


def lathe(name, line, material, sides=48):
    turns = [math.tau * i / sides for i in range(sides)]
    points = [(r * math.cos(turn), 0.85 * r * math.sin(turn), z) for r, z in line for turn in turns]
    faces = [(k * sides + i, k * sides + (i + 1) % sides, (k + 1) * sides + (i + 1) % sides, (k + 1) * sides + i) for k in range(len(line) - 1) for i in range(sides)]
    obj = mesh(name, points, faces, material)
    obj.data.shade_smooth()
    return obj


def houses(line, side, looks, rng, start=-80.0, end=70.0):
    """Plain fronts like the model of an architect, from y = `line` away from the road (`side`)."""
    frames, panes, doors, roofs, x = [], [], [], [], start
    out = lambda near, far: sorted((line - side * near, line - side * far))  # noqa: E731  # metres before the front
    while x < end:
        wide, tall = rng.choice((7.0, 8.4, 9.8)), rng.choice((7.6, 9.2, 10.6))
        boxes("House", [(x, x + wide - 0.04, *out(0, -7), 0, tall)], rng.choice(looks["walls"]))
        roofs.append((x, x + wide, *out(0.25, -7), tall, tall + 0.25))
        count = int(wide // 2.1)
        for floor in range(int(tall // 2.9)):
            for number in range(count):
                middle, door = x + wide * (number + 0.5) / count, floor == number == 0
                half, low, high = (0.5, 0.14, 2.3) if door else (0.48, 0.9 + 2.9 * floor, 2.4 + 2.9 * floor)
                frames.append((middle - half - 0.08, middle + half + 0.08, *out(0.05, -0.1), low - 0.08, high + 0.08))
                (doors if door else panes).append((middle - half, middle + half, *out(0.07, -0.1), low, high))
        x += wide
    for name, sides, look in (("Eaves", roofs, "roof"), ("Window frames", frames, "frame"), ("Panes", panes, "pane"), ("Doors", doors, "door")):
        boxes(name, sides, looks[look])


def ends(looks, rng):
    """The street ends on a square with trees: no horizon in the void."""
    boxes("Square", [(77, 260, -60, 70, -0.2, 0.1)], looks["pavement"])
    boxes("Ends of the street", [(110, 122, -40, 50, 0, 11), (-90, -80, -30, 40, 0, 9.5)], looks["walls"][2])
    for number in range(9):
        y = -14 + 4.4 * number
        for part, look in ((kit.stage.cylinder((92, y, 1.6), 0.18, 3.4, 0.02, name="Trunk"), "roof"), (kit.stage.sphere((92, y, 4.6), rng.uniform(1.9, 2.5), 4, "Crown"), "leaf")):
            kit.material.assign(part, looks[look])
