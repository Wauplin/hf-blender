"""An echeveria in a stoneware pot, cut out of its background: only the plant, the pot and their shadow.

hf blender image examples/images/cutout/echeveria.py --transparent --size square
"""

import math
import random

import bpy
from mathutils import Euler, Matrix, Vector, noise

from hf_blender import kit

GOLDEN = math.pi * (3 - math.sqrt(5))


def mesh_object(name, points, faces, material, smooth=True):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    if smooth:
        mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(material)
    return obj


def leaf(length, width, thick, curl, rng, rows=22, sides=20):
    """One fat leaf along +Y, with a small point at its end. Returns points, and how red each one is (0..1)."""
    points, blush = [], []
    lean = rng.uniform(-0.05, 0.05)
    for i in range(rows + 1):
        u = i / rows
        wide = width * (0.34 + 0.66 * math.sin(math.pi * min(u, 0.72) / 1.44) ** 1.5) * (1 - max(0, (u - 0.6) / 0.4) ** 2.6) ** 0.62
        fat = thick * (0.7 + 0.3 * math.sin(math.pi * u)) * (1 - u**7) ** 0.5
        if u > 0.93:
            wide = max(wide, width * 0.05 * (1 - u) / 0.07)
        for j in range(sides):
            a = math.tau * j / sides
            x, z = math.cos(a), math.sin(a)
            keel = z * fat * (0.62 if z > 0 else 1.0) + (0.32 * wide * x * x)  # hollow above, round below
            bend = curl * u * u * length
            points.append(Vector((x * wide + lean * u * length, u * length + 0.03 * length * max(0, u - 0.9) * 10, keel + bend)))
            edge = abs(x) ** 6 * (0.25 + 0.75 * u)
            blush.append(min(1.0, 0.5 * edge * u + max(0, (u - 0.82) / 0.18) ** 2))
    return points, blush


def rosette(name, count, radius, material, rng, location=(0, 0, 0), tilt=(0, 0, 0)):
    """Leaves on a golden spiral: the young ones stand in the middle, the old ones lie at the outside."""
    points, faces, blush, tone = [], [], [], []
    turn = Matrix.Translation(location) @ Euler(tilt).to_matrix().to_4x4()
    for i in range(count):
        age = (i + 1) / count
        length = radius * (0.16 + 0.9 * age**0.8) * rng.uniform(0.95, 1.05)
        shape, red = leaf(length, length * (0.27 + 0.05 * age), length * 0.13 + 0.02 * radius, 0.24 - 0.1 * age, rng)
        rise = math.radians(82 - 74 * age**0.72 + rng.uniform(-3, 3))
        place = turn @ Matrix.Translation((0, 0, radius * (0.34 - 0.42 * age))) @ Matrix.Rotation(i * GOLDEN + rng.uniform(-0.06, 0.06), 4, "Z")
        place = place @ Matrix.Translation((0, radius * 0.12 * age, 0)) @ Matrix.Rotation(rise, 4, "X")
        start, sides, rows = len(points), 20, 22
        points += [place @ p for p in shape]
        blush += red
        tone += [age] * len(shape)
        faces += [(start + r * sides + s, start + r * sides + (s + 1) % sides, start + (r + 1) * sides + (s + 1) % sides, start + (r + 1) * sides + s) for r in range(rows) for s in range(sides)]  # fmt: skip
        faces.append(tuple(start + rows * sides + s for s in range(sides)))
    obj = mesh_object(name, points, faces, material)
    for key, values in (("blush", blush), ("age", tone)):
        obj.data.attributes.new(key, "FLOAT", "POINT").data.foreach_set("value", values)
    obj.modifiers.new("Smooth", "SUBSURF").render_levels = 1
    return obj


def skin():
    """Blue-green under a white bloom that is rubbed off in places, red at the edges and points."""
    material = kit.material.plastic("#7FA58F", roughness=0.5, name="Leaf")
    tree, shader = material.node_tree, material.node_tree.nodes["Principled BSDF"]
    new, link = tree.nodes.new, tree.links.new

    def attribute(name):
        node = new("ShaderNodeAttribute")
        node.attribute_name = name
        return node.outputs["Fac"]

    def mix(factor, a, b):
        node = new("ShaderNodeMix")
        node.data_type = "RGBA"
        for socket, value in zip((node.inputs[0], node.inputs[6], node.inputs[7]), (factor, a, b)):
            if isinstance(value, str):
                socket.default_value = (*kit.rgb(value), 1)
            elif isinstance(value, float):
                socket.default_value = value
            else:
                link(value, socket)
        return node.outputs[2]

    powder = new("ShaderNodeTexNoise")
    powder.inputs["Scale"].default_value, powder.inputs["Detail"].default_value = 5.0, 8.0
    rubbed = new("ShaderNodeMapRange")
    rubbed.inputs["From Min"].default_value, rubbed.inputs["From Max"].default_value = 0.42, 0.62
    rubbed.inputs["To Max"].default_value = 0.45
    link(powder.outputs[0], rubbed.inputs["Value"])
    green = mix(attribute("age"), "#A9C58C", "#5E8C7C")
    link(mix(attribute("blush"), mix(rubbed.outputs[0], green, "#A6C6BA"), "#C23B4E"), shader.inputs["Base Color"])
    shader.inputs["Subsurface Weight"].default_value = 0.25
    shader.inputs["Subsurface Radius"].default_value = (0.5, 0.9, 0.35)
    shader.inputs["Subsurface Scale"].default_value = 0.08
    shader.inputs["Sheen Weight"].default_value = 0.15
    return material


def stoneware():
    """Oatmeal glaze with iron specks, bare brown clay at the foot."""
    material = kit.material.ceramic("#E9DFCD", roughness=0.35, name="Stoneware")
    tree, shader = material.node_tree, material.node_tree.nodes["Principled BSDF"]
    new, link = tree.nodes.new, tree.links.new
    where = new("ShaderNodeTexCoord")
    specks = new("ShaderNodeTexVoronoi")
    specks.inputs["Scale"].default_value = 13
    link(where.outputs["Object"], specks.inputs["Vector"])
    small = new("ShaderNodeValToRGB")
    small.color_ramp.elements[0].position, small.color_ramp.elements[1].position = 0.08, 0.16
    small.color_ramp.elements[0].color = (*kit.rgb("#5A3A26"), 1)
    small.color_ramp.elements[1].color = (*kit.rgb("#E9DFCD"), 1)
    link(specks.outputs["Distance"], small.inputs[0])
    height, wobble, line, glaze = new("ShaderNodeSeparateXYZ"), new("ShaderNodeTexNoise"), new("ShaderNodeMath"), new("ShaderNodeMapRange")
    link(where.outputs["Object"], height.inputs[0])
    link(where.outputs["Object"], wobble.inputs["Vector"])
    wobble.inputs["Scale"].default_value = 1.6
    line.operation, line.inputs[1].default_value, line.inputs[2].default_value = "MULTIPLY_ADD", 0.22, -0.11
    link(wobble.outputs[0], line.inputs[0])
    total = new("ShaderNodeMath")
    link(height.outputs["Z"], total.inputs[0])
    link(line.outputs[0], total.inputs[1])
    glaze.inputs["From Min"].default_value, glaze.inputs["From Max"].default_value = 0.33, 0.345
    link(total.outputs[0], glaze.inputs["Value"])
    color = new("ShaderNodeMix")
    color.data_type = "RGBA"
    link(glaze.outputs[0], color.inputs[0])
    color.inputs[6].default_value = (*kit.rgb("#8A5A3C"), 1)
    link(small.outputs[0], color.inputs[7])
    link(color.outputs[2], shader.inputs["Base Color"])
    link(glaze.outputs[0], shader.inputs["Coat Weight"])
    return material


def turned(name, profile, material, sides=192, wobble=0.0):
    """A pot: a profile of (radius, height) turned on the wheel, by hand when it wobbles."""
    points = []
    for r, z in profile:
        for s in range(sides):
            a = math.tau * s / sides
            push = 1 + wobble * noise.noise((math.cos(a) * 0.8, math.sin(a) * 0.8, z * 1.5))
            points.append((r * push * math.cos(a), r * push * math.sin(a), z))
    faces = [(i * sides + s, i * sides + (s + 1) % sides, (i + 1) * sides + (s + 1) % sides, (i + 1) * sides + s) for i in range(len(profile) - 1) for s in range(sides)]  # fmt: skip
    return mesh_object(name, points, faces, material)


def build(ctx):
    rng = random.Random("echeveria-square")  # the same plant at every size: ctx.rng changes with the name of the picture
    # the pot: a belly, a round lip, and the marks of the fingers
    wall = [(0.62 + 0.42 * math.sin(math.pi * (0.12 + 0.62 * t)) + 0.006 * math.sin(t * 55), 0.05 + 1.15 * t) for t in (i / 70 for i in range(71))]
    r, z = wall[-1]
    lip = [(r - 0.05 + 0.05 * math.cos(a), z + 0.05 * math.sin(a)) for a in (math.pi * i / 12 for i in range(1, 13))]
    turned("Pot", [(0.0001, 0.0), (wall[0][0] - 0.05, 0.0), (wall[0][0] - 0.01, 0.02), *wall, *lip, (r - 0.1, 0.9), (0.0001, 0.9)], stoneware(), wobble=0.012)  # fmt: skip

    # gravel
    grit = [kit.material.concrete(color, scale=6, name="Gravel") for color in ("#8B7F72", "#C9BFB0", "#5D544C", "#A8876A")]
    stones = []
    for material in grit:
        stone = kit.stage.sphere(radius=0.055, detail=3, name="Stone")
        for vertex in stone.data.vertices:
            vertex.co *= 1 + 0.45 * noise.noise(vertex.co * 22 + Vector((len(stones), 0, 0)))
        kit.material.assign(stone, material)
        stones.append(stone)
    for i, point in enumerate(kit.scatter.disc(520, radius=r - 0.13, seed=4)):
        stone = stones[i % 4].copy()
        stone.location = Vector(point) + Vector((0, 0, 1.12 + rng.uniform(-0.03, 0.03)))
        stone.rotation_euler, stone.scale = [rng.uniform(0, 6) for _ in range(3)], [rng.uniform(0.5, 1.2) for _ in range(3)]
        ctx.scene.collection.objects.link(stone)
    for stone in stones:
        stone.location.z = 0.5  # the four originals lie inside of the pot

    green = skin()
    rosette("Mother", 82, 1.0, green, rng, (-0.08, 0.2, 1.46), (0.12, -0.05, 0.5))
    rosette("Pup", 34, 0.4, green, rng, (0.6, -0.58, 1.27), (0.42, 0.4, 0))
    rosette("Small pup", 26, 0.27, green, rng, (-0.42, -0.44, 1.3), (0.35, -0.3, 0))

    kit.stage.cyclorama("#D9CFC0", back=7)
    kit.light.background("#DDE8F4", 0.45)
    kit.light.area("Key", (-2.0, -2.0, 6.6), (0, 0, 1.2), 460, 1.6, 1.6, "#FFEBD0")
    rim = kit.light.area("Rim", (3.4, 3.4, 3.4), (0, 0, 1.4), 260, 1.2, 2.5)
    rim.data.use_shadow = False  # one shadow is enough, and it stays inside of the picture

    rig = kit.camera.Rig(target=(0.3, 0, 0.95), lens=85)
    rig.orbit(radius=14.0, start=0, end=0, height=6.5)
    rig.focus((0, -0.5, 1.5), fstop=8)
    rig.bake()
    kit.render.color("AgX", look="Medium High Contrast", exposure=0.0)
