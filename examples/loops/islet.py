"""One day on a tiny island, on a turned wooden stand. The sun and the moon slide around a brass hoop.

hf blender render examples/loops/islet.py --frames 1-180 --fps 30 --size 1080x1080

Everything is periodic: the hoop turns once, the boat sails around once, the lighthouse turns twice, waves and clouds
come back to where they started. The colours of the sky and the lamps follow the height of the sun.
"""

import math

import bpy
import numpy as np
from mathutils import Vector, noise

from hf_blender import kit

SEA = 1.5  # radius of the water
HOOP = 1.98
START = math.radians(72)  # height of the sun on the first frame


# ---- small tools


def mesh_object(ctx, name, points, faces, material=None, smooth=True, location=(0, 0, 0)):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    if smooth:
        mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    ctx.scene.collection.objects.link(obj)
    if material:
        kit.material.assign(obj, material)
    return obj


def lathe(ctx, name, profile, material, location=(0, 0, 0), segments=96, angle=35):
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
    obj = mesh_object(ctx, name, points, faces, material, location=location)
    obj.modifiers.new("Edges", "EDGE_SPLIT").split_angle = math.radians(angle)
    return obj


def smooth(value, low, high):
    x = min(1.0, max(0.0, (value - low) / (high - low)))
    return x * x * (3 - 2 * x)


def blend(stops, value):
    """Colour between [(value, "#rrggbb")]."""
    values = [v for v, _ in stops]
    colors = np.array([kit.rgb(c)[:3] for _, c in stops])
    return [float(np.interp(value, values, colors[:, i])) for i in range(3)]


def animate(block, path, frames, values):
    """One curve per component."""
    values = np.asarray(values, dtype=float)
    if values.ndim == 1:
        kit.bake.keyframes(block, path, 0, frames, values)
    else:
        for axis in range(values.shape[1]):
            kit.bake.keyframes(block, path, axis, frames, values[:, axis])


# ---- the land


def ground(x, y):
    """Height of the island over the sea."""
    radius = math.hypot(x * 1.0, y * 1.12)
    angle = math.atan2(y, x)
    shore = 0.86 + 0.13 * math.sin(2 * angle + 0.6) + 0.07 * math.sin(3 * angle + 2.0) + 0.03 * math.sin(7 * angle)
    inside = smooth(shore - radius, -0.12, 0.5)
    hill = 0.42 * math.exp(-((x + 0.36) ** 2 + (y - 0.22) ** 2) / 0.10)
    bumps = 0.05 * noise.fractal(Vector((x * 2.6, y * 2.6, 3.0)), 1.0, 2.0, 4)
    return -0.12 + 0.30 * inside + (hill + bumps) * smooth(inside, 0.25, 0.9)


def island(ctx):
    n = 260
    size = 1.25
    points = []
    for i in range(n + 1):
        for j in range(n + 1):
            x, y = (2 * i / n - 1) * size, (2 * j / n - 1) * size
            points.append((x, y, ground(x, y)))
    faces = [
        (i * (n + 1) + j, (i + 1) * (n + 1) + j, (i + 1) * (n + 1) + j + 1, i * (n + 1) + j + 1)
        for i in range(n)
        for j in range(n)
        if math.hypot(2 * i / n - 1, 2 * j / n - 1) < 0.98
    ]
    material = kit.material.plastic("#6F9A45", roughness=0.85, name="Land")
    tree = material.node_tree
    shader = tree.nodes["Principled BSDF"]
    geometry = tree.nodes.new("ShaderNodeNewGeometry")
    split, slope = tree.nodes.new("ShaderNodeSeparateXYZ"), tree.nodes.new("ShaderNodeSeparateXYZ")
    tree.links.new(geometry.outputs["Position"], split.inputs[0])
    tree.links.new(geometry.outputs["Normal"], slope.inputs[0])
    grain = tree.nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 9
    height = tree.nodes.new("ShaderNodeMath")
    height.operation = "MULTIPLY_ADD"
    height.inputs[1].default_value = 0.06
    tree.links.new(grain.outputs[0], height.inputs[0])
    tree.links.new(split.outputs["Z"], height.inputs[2])
    colors = tree.nodes.new("ShaderNodeValToRGB")
    stops = [(0.05, "#C9A877"), (0.085, "#EAD3A0"), (0.115, "#8FB04F"), (0.3, "#5E8F3E"), (0.6, "#7FA050")]
    while len(colors.color_ramp.elements) < len(stops):
        colors.color_ramp.elements.new(0.5)
    for element, (place, color) in zip(colors.color_ramp.elements, stops):
        element.position, element.color = place, (*kit.rgb(color)[:3], 1)
    tree.links.new(height.outputs[0], colors.inputs[0])
    rock, steep = tree.nodes.new("ShaderNodeMix"), tree.nodes.new("ShaderNodeMapRange")
    rock.data_type = "RGBA"
    rock.inputs[7].default_value = (*kit.rgb("#8D8478")[:3], 1)
    steep.inputs["From Min"].default_value, steep.inputs["From Max"].default_value = 0.72, 0.6
    tree.links.new(slope.outputs["Z"], steep.inputs["Value"])
    tree.links.new(steep.outputs[0], rock.inputs["Factor"])
    tree.links.new(colors.outputs[0], rock.inputs[6])
    tree.links.new(rock.outputs[2], shader.inputs["Base Color"])
    return mesh_object(ctx, "Island", points, faces, material)


def sea(ctx, frames):
    """A disc whose points move on sines that come back after the loop."""
    rings, segments = 90, 240
    points, faces = [(0, 0, 0)], []
    for r in range(1, rings + 1):
        radius = SEA * r / rings
        points += [
            (radius * math.cos(math.tau * s / segments), radius * math.sin(math.tau * s / segments), 0)
            for s in range(segments)
        ]
    faces += [(0, 1 + s, 1 + (s + 1) % segments) for s in range(segments)]
    for r in range(rings - 1):
        a, b = 1 + r * segments, 1 + (r + 1) * segments
        faces += [(a + s, b + s, b + (s + 1) % segments, a + (s + 1) % segments) for s in range(segments)]
    material = kit.material.plastic("#1D6E7E", roughness=0.07, name="Sea")
    material.node_tree.nodes["Principled BSDF"].inputs["Transmission Weight"].default_value = 0.35
    material.node_tree.nodes["Principled BSDF"].inputs["IOR"].default_value = 1.33
    water = mesh_object(ctx, "Sea", points, faces, material)

    flat = np.array(points)
    rng = np.random.default_rng(4)
    waves = []
    for _ in range(14):
        heading, length = rng.uniform(0, math.tau), rng.uniform(0.16, 0.6)
        waves.append(
            (
                heading,
                math.tau / length,
                0.0075 * length**0.9,
                rng.integers(1, 4) * rng.choice([1, 1, -1]),
                rng.uniform(0, math.tau),
            )
        )
    samples = []
    for frame in frames:
        height = np.zeros(len(flat))
        for heading, k, amount, turns, phase in waves:
            along = flat[:, 0] * math.cos(heading) + flat[:, 1] * math.sin(heading)
            height += amount * np.sin(k * along - math.tau * turns * (frame - ctx.frame_start) / ctx.frames + phase)
        moved = flat.copy()
        moved[:, 2] = height * (1 - np.clip((np.hypot(flat[:, 0], flat[:, 1]) - SEA * 0.93) / (SEA * 0.07), 0, 1))
        samples.append(moved)
    # the same small file as a baked cloth; it is cheap enough to be computed by each worker
    path = ctx.root / "sea.pc2"
    kit.bake.save_mesh(path, np.array(samples[1:-1]), loop=True)
    kit.bake.play_mesh(water, path, first=ctx.frame_start)
    side = [(SEA, 0.0), (SEA, -0.17)]
    lathe(ctx, "Sea side", side[::-1], material)
    lathe(ctx, "Sea bed", [(0.001, -0.17), (SEA, -0.17)], kit.material.plastic("#0F4350", 0.9, "Bed"))
    return water


# ---- what stands on it


def cone(ctx, name, radius, height, location, material, sides=12, top=0.0):
    return lathe(ctx, name, [(radius, 0), (max(top, 0.0005), height)], material, location, sides)


def trees(ctx, keep_clear):
    dark = [kit.material.plastic(c, 0.8, "Pine") for c in ("#2F6B3C", "#3B7D45", "#25583A")]
    trunk = kit.material.plastic("#6B4A32", 0.9, "Trunk")
    planted = []
    while len(planted) < 95:
        x, y = ctx.rng.uniform(-0.95, 0.95), ctx.rng.uniform(-0.9, 0.9)
        z = ground(x, y)
        if z < 0.13 or z > 0.62 or any(math.hypot(x - a, y - b) < r for a, b, r in keep_clear):
            continue
        if noise.noise(Vector((x * 3, y * 3, 9.0))) < -0.12 or any(
            math.hypot(x - a, y - b) < 0.055 for a, b in planted
        ):
            continue
        planted.append((x, y))
        size = ctx.rng.uniform(0.75, 1.3)
        material = ctx.rng.choice(dark)
        lathe(ctx, "Trunk", [(0.008, -0.02), (0.008, 0.04)], trunk, (x, y, z), 8)
        for _level, (radius, start) in enumerate(((0.045, 0.03), (0.036, 0.065), (0.026, 0.1))):
            cone(ctx, "Pine", radius * size, 0.075 * size, (x, y, z + start * size), material, 14)


def house(ctx, x, y, turn, wall, roof, size=1.0):
    """Returns the material of its windows."""
    z = ground(x, y) - 0.015
    w, d, h = 0.085 * size, 0.062 * size, 0.085 * size
    root = bpy.data.objects.new("House", None)
    ctx.scene.collection.objects.link(root)
    root.location, root.rotation_euler.z = (x, y, z), turn
    walls = [
        (-w, -d, 0),
        (w, -d, 0),
        (w, d, 0),
        (-w, d, 0),
        (-w, -d, h),
        (w, -d, h),
        (w, d, h),
        (-w, d, h),
        (-w, 0, h + d * 0.95),
        (w, 0, h + d * 0.95),
    ]
    faces = [(0, 1, 5, 4), (1, 2, 6, 9, 5), (2, 3, 7, 6), (3, 0, 4, 8, 7)]
    parts = [mesh_object(ctx, "Walls", walls, faces, kit.material.plastic(wall, 0.7, "Wall"), smooth=False)]
    o, t = 0.016 * size, 0.012 * size
    for side in (-1, 1):
        edge = (d + o) * side
        low = h - o * 0.95
        ridge = h + d * 0.95
        roof_points = [(-w - o, edge, low), (w + o, edge, low), (w + o, 0, ridge), (-w - o, 0, ridge)]
        roof_points += [(a, b, c + t) for a, b, c in roof_points]
        roof_faces = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (3, 0, 4, 7)]
        parts.append(
            mesh_object(ctx, "Roof", roof_points, roof_faces, kit.material.plastic(roof, 0.6, "Roof"), smooth=False)
        )
    chimney = kit.stage.box(
        (w * 0.45, d * 0.45, h + d * 0.85), (0.02 * size, 0.02 * size, 0.06 * size), bevel=0.001, name="Chimney"
    )
    kit.material.assign(chimney, kit.material.plastic("#A5604A", 0.8, "Brick"))
    parts.append(chimney)
    window = kit.material.plastic("#3C4A55", 0.15, "Window")
    window.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (*kit.rgb("#FFB347")[:3], 1)
    for a, b, wide in ((-0.45, -1, 1), (0.45, -1, 1), (-0.45, 1, 1), (0.45, 1, 1), (-1, 0, 0), (1, 0, 0)):
        place = (a * w * (1.0 if wide else 1.012), b * d * 1.015 if wide else 0, h * 0.55)
        extent = (0.026 * size, 0.002, 0.03 * size) if wide else (0.002, 0.026 * size, 0.03 * size)
        pane = kit.stage.box(place, extent, bevel=0.0004, name="Window")
        kit.material.assign(pane, window)
        parts.append(pane)
    for part in parts:
        part.parent = root
    return window


def lighthouse(ctx, x, y, frames, night):
    z = ground(x, y) - 0.03
    white, red = kit.material.plastic("#F5EFE4", 0.45, "White"), kit.material.plastic("#C8372D", 0.4, "Red")
    iron = kit.material.metal("black", 0.4, name="Iron")
    tall, bands = 0.56, 5
    for band in range(bands):
        low, high = band / bands, (band + 1) / bands
        radius = lambda t: 0.088 - 0.034 * t**0.8  # noqa: E731
        profile = [(radius(low + (high - low) * i / 6), tall * (low + (high - low) * i / 6)) for i in range(7)]
        lathe(ctx, "Tower", profile, red if band % 2 else white, (x, y, z), 64)
    top = z + tall
    lathe(ctx, "Gallery", [(0.05, 0), (0.078, 0.006), (0.078, 0.016), (0.0005, 0.016)], iron, (x, y, top), 64)
    lathe(
        ctx,
        "Rail",
        [(0.074, 0.044), (0.076, 0.046), (0.074, 0.048), (0.072, 0.046), (0.074, 0.044)],
        iron,
        (x, y, top),
        64,
    )
    for k in range(12):
        a = math.tau * k / 12
        lathe(
            ctx,
            "Post",
            [(0.0016, 0.012), (0.0016, 0.046)],
            iron,
            (x + 0.074 * math.cos(a), y + 0.074 * math.sin(a), top),
            6,
        )
        if k % 2 == 0:
            lathe(
                ctx,
                "Bar",
                [(0.002, 0.012), (0.002, 0.075)],
                iron,
                (x + 0.038 * math.cos(a), y + 0.038 * math.sin(a), top),
                6,
            )
    lathe(
        ctx,
        "Roof",
        [(0.05, 0.074), (0.052, 0.078), (0.03, 0.1), (0.008, 0.116), (0.006, 0.13), (0.0005, 0.134)],
        red,
        (x, y, top),
        48,
    )
    glow = kit.material.glow("#FFE2A0", 1.0, name="Lamp")
    lathe(ctx, "Lamp", [(0.0005, 0.024), (0.018, 0.03), (0.018, 0.058), (0.0005, 0.064)], glow, (x, y, top), 32)
    animate(glow.node_tree, emission_strength(glow), frames, 2 + 70 * night)

    # two beams: soft cones that only add light, brightest at the lamp
    head = bpy.data.objects.new("Head", None)
    head.location = (x, y, top + 0.045)
    ctx.scene.collection.objects.link(head)
    animate(
        head, "rotation_euler", frames, [(0, 0, math.tau * (f - ctx.frame_start) / ctx.frames + 0.9) for f in frames]
    )
    beam = bpy.data.materials.new("Beam")
    tree = beam.node_tree
    tree.nodes.clear()
    output, add, clear, light, along, fade, facing, power = (
        tree.nodes.new(f"ShaderNode{kind}")
        for kind in (
            "OutputMaterial",
            "AddShader",
            "BsdfTransparent",
            "Emission",
            "Attribute",
            "Math",
            "LayerWeight",
            "Math",
        )
    )
    along.attribute_name = "along"
    fade.operation, fade.inputs[1].default_value = "POWER", 2.2
    tree.links.new(along.outputs["Fac"], fade.inputs[0])
    # soft edges: a cone is bright where it is seen face on
    rim = tree.nodes.new("ShaderNodeMath")
    rim.operation = "SUBTRACT"
    rim.inputs[0].default_value = 1.0
    facing.inputs[0].default_value = 0.5
    tree.links.new(facing.outputs["Facing"], rim.inputs[1])
    soft = tree.nodes.new("ShaderNodeMath")
    soft.operation, soft.inputs[1].default_value = "POWER", 2.0
    tree.links.new(rim.outputs[0], soft.inputs[0])
    both = tree.nodes.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    tree.links.new(fade.outputs[0], both.inputs[0])
    tree.links.new(soft.outputs[0], both.inputs[1])
    power.operation, power.label = "MULTIPLY", "Night"
    tree.links.new(both.outputs[0], power.inputs[0])
    light.inputs["Color"].default_value = (*kit.rgb("#FFE3A8")[:3], 1)
    tree.links.new(power.outputs[0], light.inputs["Strength"])
    tree.links.new(clear.outputs[0], add.inputs[0])
    tree.links.new(light.outputs[0], add.inputs[1])
    tree.links.new(add.outputs[0], output.inputs["Surface"])
    animate(tree, power.inputs[1].path_from_id("default_value"), frames, 0.75 * night)
    for side in (1, -1):
        rows, sides, reach = 24, 48, 1.75
        points = [
            (
                side * reach * r / rows,
                (0.012 + 0.17 * r / rows) * math.cos(math.tau * s / sides),
                (0.012 + 0.17 * r / rows) * math.sin(math.tau * s / sides) - 0.12 * r / rows,
            )
            for r in range(rows + 1)
            for s in range(sides)
        ]
        faces = [
            (r * sides + s, r * sides + (s + 1) % sides, (r + 1) * sides + (s + 1) % sides, (r + 1) * sides + s)
            for r in range(rows)
            for s in range(sides)
        ]
        ray = mesh_object(ctx, "Beam", points, faces, beam)
        layer = ray.data.attributes.new("along", "FLOAT", "POINT")
        layer.data.foreach_set("value", [1 - r / rows for r in range(rows + 1) for _ in range(sides)])
        ray.parent = head
        ray.visible_shadow = ray.visible_diffuse = False
        spot = bpy.data.objects.new("Spot", bpy.data.lights.new("Spot", "SPOT"))
        spot.data.spot_size, spot.data.spot_blend, spot.data.shadow_soft_size = math.radians(24), 0.8, 0.01
        spot.data.color = kit.rgb("#FFDFA0")[:3]
        spot.location = (side * 0.07, 0, 0)
        spot.rotation_euler = Vector((side, 0, -0.16)).to_track_quat("-Z", "Y").to_euler()
        ctx.scene.collection.objects.link(spot)
        spot.parent = head
        animate(spot.data, "energy", frames, 14 * night)


def emission_strength(material):
    """Path of the strength socket of a glow or of a Principled shader."""
    for node in material.node_tree.nodes:
        if node.type == "EMISSION":
            return node.inputs["Strength"].path_from_id("default_value")
    return material.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].path_from_id("default_value")


def boat(ctx, frames, night):
    root = bpy.data.objects.new("Boat", None)
    ctx.scene.collection.objects.link(root)
    hull = kit.material.plastic("#B5402F", 0.4, "Hull")
    points, faces = [], []
    sections, ribs = 13, 9
    for i in range(sections):
        t = i / (sections - 1)
        width = 0.034 * math.sin(math.pi * min(1, 0.18 + 0.82 * t)) ** 0.6 if t < 1 else 0.0
        for j in range(ribs):
            a = math.pi * j / (ribs - 1)
            points.append(
                (
                    0.1 * (1 - 2 * t) * -1,
                    width * math.cos(a),
                    0.022 + 0.014 * abs(2 * t - 1) ** 2 - 0.036 * math.sin(a) ** 0.7,
                )
            )
    for i in range(sections - 1):
        faces += [(i * ribs + j, i * ribs + j + 1, (i + 1) * ribs + j + 1, (i + 1) * ribs + j) for j in range(ribs - 1)]
    parts = [mesh_object(ctx, "Hull", points, faces, hull)]
    parts[0].modifiers.new("Thick", "SOLIDIFY").thickness = 0.004
    deck = kit.stage.box((0, 0, 0.018), (0.15, 0.05, 0.003), bevel=0.001, name="Deck")
    kit.material.assign(deck, kit.material.wood("#B98A55", scale=0.2, name="Deck"))
    parts.append(deck)
    parts.append(
        lathe(
            ctx, "Mast", [(0.0025, 0.0), (0.0018, 0.23)], kit.material.wood("#8A6238", name="Mast"), (0.012, 0, 0.0), 10
        )
    )
    canvas = kit.material.plastic("#FBF3E0", 0.8, "Sail")
    for bow, foot, height in ((-1, 0.082, 0.19), (1, 0.066, 0.165)):
        sail, rows = [], 10
        for r in range(rows + 1):
            for c in range(rows + 1):
                up, out = r / rows, c / rows * (1 - r / rows)
                sail.append(
                    (
                        0.012 + bow * (0.004 + foot * out),
                        0.022 * math.sin(math.pi * out) * (1 - up) ** 0.5,
                        0.045 + height * up,
                    )
                )
        quads = [
            (r * (rows + 1) + c, r * (rows + 1) + c + 1, (r + 1) * (rows + 1) + c + 1, (r + 1) * (rows + 1) + c)
            for r in range(rows)
            for c in range(rows)
        ]
        parts.append(mesh_object(ctx, "Sail", sail, quads, canvas))
    glow = kit.material.glow("#FFC46B", 1.0, name="Lantern")
    parts.append(lathe(ctx, "Lantern", [(0.0005, 0.23), (0.006, 0.236), (0.0005, 0.243)], glow, (0.012, 0, 0), 16))
    animate(glow.node_tree, emission_strength(glow), frames, 1 + 60 * night)
    for part in parts:
        part.parent = root
    turn = [math.tau * (f - ctx.frame_start) / ctx.frames - 1.9 for f in frames]
    radius = [1.24 + 0.05 * math.sin(2 * a + 0.4) for a in turn]
    animate(
        root,
        "location",
        frames,
        [(r * math.cos(a), r * math.sin(a), 0.004 * math.sin(4 * a)) for r, a in zip(radius, turn)],
    )
    animate(
        root,
        "rotation_euler",
        frames,
        [(0.09 + 0.05 * math.sin(3 * a), 0.05 * math.sin(5 * a), a + math.pi / 2) for a in turn],
    )
    root.scale = (1.35, 1.35, 1.35)


def clouds(ctx, frames):
    cotton = kit.material.plastic("#FFFFFF", 1.0, "Cotton")
    cotton.node_tree.nodes["Principled BSDF"].inputs["Subsurface Weight"].default_value = 0.4
    thread = kit.material.plastic("#D8D2C4", 0.8, "Thread")
    pivot = bpy.data.objects.new("Clouds", None)
    ctx.scene.collection.objects.link(pivot)
    animate(
        pivot, "rotation_euler", frames, [(0, 0, -math.tau / 3 * (f - ctx.frame_start) / ctx.frames) for f in frames]
    )
    puffs = [(ctx.rng.uniform(-0.17, 0.17), ctx.rng.uniform(-0.055, 0.055), 0) for _ in range(12)]
    sizes = [0.085 * (1 - (abs(x) / 0.2) ** 2) + ctx.rng.uniform(0.02, 0.035) for x, _, _ in puffs]
    for k in range(3):  # three times the same cloud, a third of a turn apart: a third of a turn closes the loop
        a = math.tau * k / 3 + 0.5
        ball = bpy.data.metaballs.new(f"Cloud{'ABC'[k]}")
        ball.resolution = ball.render_resolution = 0.014
        cloud = bpy.data.objects.new(f"Cloud{'ABC'[k]}", ball)
        for (x, y, _z), size in zip(puffs, sizes):
            element = ball.elements.new()
            element.co, element.radius = (x, y, size * 0.6), size * 1.2
        cloud.location, cloud.rotation_euler.z = (0.98 * math.cos(a), 0.98 * math.sin(a), 1.02), a + math.pi / 2
        cloud.parent = pivot
        ctx.scene.collection.objects.link(cloud)
        kit.material.assign(cloud, cotton)
        lathe(
            ctx, "Thread", [(0.0012, 0.0), (0.0012, 3)], thread, (0.98 * math.cos(a), 0.98 * math.sin(a), 1.05), 6
        ).parent = pivot


def build(ctx):
    frames = np.arange(ctx.frame_start - 1, ctx.frame_end + 2)
    orbit = START - math.tau * (frames - ctx.frame_start) / ctx.frames  # clockwise: rises on the left
    orbit = math.pi - orbit  # angle in the plane of the hoop
    height = np.sin(orbit)
    day = np.array([smooth(h, -0.2, 0.55) for h in height])
    night = np.array([1 - smooth(h, -0.45, 0.1) for h in height])

    island(ctx)
    sea(ctx, frames)
    tower = (-0.36, 0.22)
    village = [
        (0.30, -0.28, 0.35, "#F3E3C3", "#B4472F"),
        (0.52, -0.05, 1.25, "#E9C46A", "#6E3B2E"),
        (0.05, -0.37, -0.15, "#BFD8D2", "#3D5A6C"),
        (0.24, 0.02, 0.9, "#F2B8A0", "#7A2E2E"),
        (-0.30, -0.26, -0.5, "#FFFFFF", "#C8553D"),
        (0.52, 0.30, 2.0, "#D9E4B0", "#4C5B3B"),
    ]
    for index, home in enumerate(village):
        window = house(ctx, *home, size=1.15)
        late = np.array([smooth(-h, -0.10 + 0.05 * index, 0.05 + 0.05 * index) for h in height])  # not all at once
        animate(window.node_tree, emission_strength(window), frames, 9 * late)
    trees(ctx, [(*tower, 0.13), *[(x, y, 0.15) for x, y, *_ in village], (0.35, -0.6, 0.12)])
    lighthouse(ctx, *tower, frames, night)
    boat(ctx, frames, night)
    clouds(ctx, frames)
    # the jetty
    plank = kit.material.wood("#9C7248", scale=0.2, roughness=0.7, name="Jetty")
    for k in range(13):
        board = kit.stage.box(
            (0.40 + 0.012 * k, -0.68 - 0.026 * k, 0.05), (0.075, 0.021, 0.007), bevel=0.001, name="Board"
        )
        board.rotation_euler.z = 0.42
        kit.material.assign(board, plank)
        if k % 4 == 1:
            for side in (-0.032, 0.032):
                lathe(
                    ctx,
                    "Pile",
                    [(0.005, -0.15), (0.005, 0.065), (0.0005, 0.067)],
                    plank,
                    (0.40 + 0.012 * k + side, -0.68 - 0.026 * k + side * 0.42, 0),
                    10,
                )

    # ---- the stand and the hoop
    walnut = kit.material.wood("#6A4329", scale=0.8, roughness=0.32, axis="X", name="Walnut")
    brass = kit.material.metal("brass", 0.18, name="Brass")
    stand = [
        (0.0005, -0.62),
        (1.15, -0.62),
        (1.2, -0.6),
        (1.2, -0.56),
        (1.02, -0.48),
        (0.98, -0.42),
        (1.1, -0.34),
        (1.56, -0.24),
        (1.6, -0.2),
        (1.6, -0.06),
        (1.585, -0.045),
        (SEA + 0.01, -0.045),
        (SEA + 0.01, -0.18),
    ]
    lathe(ctx, "Stand", stand, walnut, segments=200, angle=25)
    lathe(
        ctx,
        "Rim",
        [(SEA + 0.002, -0.05), (SEA + 0.002, 0.022), (SEA + 0.012, 0.03), (SEA + 0.035, 0.026), (SEA + 0.045, -0.05)],
        brass,
        segments=240,
    )
    bpy.ops.mesh.primitive_torus_add(
        major_radius=HOOP,
        minor_radius=0.014,
        major_segments=256,
        minor_segments=16,
        rotation=(math.pi / 2, 0, 0),
        location=(0, 0.45, 0),
    )
    hoop = bpy.context.object
    hoop.data.shade_smooth()
    kit.material.assign(hoop, brass)

    # ---- sun and moon
    places = np.column_stack([HOOP * np.cos(orbit), np.full(len(frames), 0.45), HOOP * np.sin(orbit)])
    sun = kit.stage.sphere((0, 0, 0), radius=0.17, name="Sun")
    fire = kit.material.glow("#FFB02E", 1.0, name="Sun")
    kit.material.assign(sun, fire)
    animate(sun, "location", frames, places)
    animate(fire.node_tree, emission_strength(fire), frames, 1.2 + 2.2 * day)
    moon = kit.stage.sphere((0, 0, 0), radius=0.12, name="Moon")
    pearl = kit.material.glow("#DCE6FF", 1.0, name="Moon")
    kit.material.assign(moon, pearl)
    animate(moon, "location", frames, -places * [1, -1, 1])
    animate(pearl.node_tree, emission_strength(pearl), frames, 0.5 + 1.2 * night)

    # their light, from in front of the hoop so that the side we see is lit
    for name, sign, color, strength, size in (
        ("Sun light", 1, None, 6.4 * day, 3),
        ("Moon light", -1, "#8FB2FF", 2.6 * night, 4),
    ):
        lamp = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        lamp.data.angle = math.radians(size)
        ctx.scene.collection.objects.link(lamp)
        directions = [Vector((math.cos(a) * sign * 0.95, -0.55, max(0.10, math.sin(a) * sign))) for a in orbit]
        turns, before = [], None
        for direction in directions:
            turn = (
                direction.to_track_quat("Z", "Y").to_euler("XYZ", before)
                if before
                else direction.to_track_quat("Z", "Y").to_euler()
            )
            turns.append(tuple(turn))
            before = turn
        animate(lamp, "rotation_euler", frames, turns)
        animate(lamp.data, "energy", frames, strength)
        if color:
            lamp.data.color = kit.rgb(color)[:3]
        else:
            warm = [(-0.1, "#FF5A2A"), (0.12, "#FF8A45"), (0.4, "#FFD0A0"), (0.8, "#FFF1DE")]
            animate(lamp.data, "color", frames, [blend(warm, h) for h in height])

    # ---- the sky: a painted wall behind, and the same colours as ambient light
    skies = [
        (-0.75, "#101A44"),
        (-0.5, "#1F2460"),
        (-0.2, "#74407F"),
        (0.05, "#EE8A5E"),
        (0.32, "#F6BE86"),
        (0.75, "#4FB4DC"),
        (1.0, "#2F9FD6"),
    ]
    colors = [blend(skies, h) for h in height]
    world = kit.light.background("#808080", 1.0)
    shade = next(node for node in world.node_tree.nodes if node.type == "BACKGROUND")
    animate(world.node_tree, shade.inputs["Color"].path_from_id("default_value"), frames, [(*c, 1) for c in colors])
    animate(world.node_tree, shade.inputs["Strength"].path_from_id("default_value"), frames, 0.55 + 0.3 * day)
    wall = bpy.data.materials.new("Sky")
    tree = wall.node_tree
    tree.nodes.clear()
    glow, output = tree.nodes.new("ShaderNodeEmission"), tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(glow.outputs[0], output.inputs["Surface"])
    horizon = [
        (-0.75, "#26356E"),
        (-0.5, "#4B3A80"),
        (-0.2, "#E0705F"),
        (0.05, "#FFC07A"),
        (0.32, "#FFE0AE"),
        (0.75, "#BDE9EA"),
        (1.0, "#A6E0EA"),
    ]
    mix, place, axis, ramp = (
        tree.nodes.new(f"ShaderNode{kind}") for kind in ("Mix", "NewGeometry", "SeparateXYZ", "MapRange")
    )
    mix.data_type, ramp.interpolation_type = "RGBA", "SMOOTHSTEP"
    ramp.inputs["From Min"].default_value, ramp.inputs["From Max"].default_value = -6.0, 2.5
    tree.links.new(place.outputs["Position"], axis.inputs[0])
    tree.links.new(axis.outputs["Z"], ramp.inputs["Value"])
    tree.links.new(ramp.outputs[0], mix.inputs["Factor"])
    tree.links.new(mix.outputs[2], glow.inputs["Color"])
    animate(tree, mix.inputs[6].path_from_id("default_value"), frames, [(*blend(horizon, h), 1) for h in height])
    animate(tree, mix.inputs[7].path_from_id("default_value"), frames, [(*c, 1) for c in colors])
    glow.inputs["Strength"].default_value = 1.0
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 9, 0), rotation=(math.pi / 2, 0, 0))
    backdrop = bpy.context.object
    kit.material.assign(backdrop, wall)
    backdrop.visible_diffuse = backdrop.visible_shadow = False
    star = kit.material.glow("#FFF3D0", 1.0, name="Star")
    animate(star.node_tree, emission_strength(star), frames, 4 + 5 * night)
    for _ in range(130):
        x, z = ctx.rng.uniform(-6, 6), ctx.rng.uniform(-5, 6)
        spot = kit.stage.sphere((x, 8.6, z), radius=ctx.rng.uniform(0.008, 0.024), detail=3, name="Star")
        kit.material.assign(spot, star)
        kit.bake.keyframes(spot, "hide_render", 0, frames, (night < 0.05).astype(float))
        animate(spot, "scale", frames, np.repeat(night[:, None], 3, axis=1))

    # ---- camera
    camera = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    ctx.scene.collection.objects.link(camera)
    ctx.scene.camera = camera
    camera.data.lens = 80
    aim = Vector((0, 0.1, 0.42))
    for frame in frames:
        turn = math.tau * (frame - ctx.frame_start) / ctx.frames
        angle = math.radians(7) * math.sin(turn)
        camera.location = aim + Vector((9.9 * math.sin(angle), -9.9 * math.cos(angle), 4.1 + 0.25 * math.cos(turn)))
        camera.rotation_euler = (aim - camera.location).to_track_quat("-Z", "Y").to_euler()
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_euler", frame=frame)
    camera.data.dof.use_dof, camera.data.dof.aperture_fstop, camera.data.dof.focus_distance = True, 1.4, 10.7
    ctx.scene.view_settings.look = "AgX - Medium High Contrast"
    ctx.scene.cycles.transparent_max_bounces = 16
