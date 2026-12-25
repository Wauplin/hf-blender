"""A book nook: a lamplit alley in a wooden box, on a shelf between old books. Everything is made here, from nothing.

hf blender image examples/images/miniature/book_nook.py --size 8k
"""

import math
import random

import bpy
from mathutils import Matrix, Vector

from hf_blender import kit

BOX, HIGH, DEEP = 1.28, 3.3, 3.3  # half of the width of the alley, its height, its depth
LAMP = "#FFA64D"


def paint(obj, material):
    kit.material.assign(obj, material)
    return obj


def beam(material, center, size, bevel=0.008, turn=(0, 0, 0)):
    obj = paint(kit.stage.box(center, size, bevel=bevel), material)
    obj.rotation_euler = turn
    return obj


def lamp(location, watts, color=LAMP, size=0.04):
    light = bpy.data.lights.new("Lamp", "POINT")
    light.energy, light.color, light.shadow_soft_size = watts, kit.rgb(color), size
    obj = bpy.data.objects.new("Lamp", light)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)


def line(points, radius, material):
    """A wire, a branch, a bracket."""
    curve = bpy.data.curves.new("Line", "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution = "3D", radius, 3
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for point, place in zip(spline.points, points):
        point.co = (*place, 1)
    obj = bpy.data.objects.new("Line", curve)
    bpy.context.scene.collection.objects.link(obj)
    return paint(obj, material)


def bricks(color, mortar, scale, bump=0.5):
    """A wall of stones: no picture, the pattern of the shader follows the wall."""
    material = kit.material.concrete(color, scale=3, name="Bricks")
    tree, shader = material.node_tree, material.node_tree.nodes["Principled BSDF"]
    new, link = tree.nodes.new, tree.links.new
    where, split, join, across = new("ShaderNodeNewGeometry"), new("ShaderNodeSeparateXYZ"), new("ShaderNodeCombineXYZ"), new("ShaderNodeMath")
    link(where.outputs["Position"], split.inputs[0])
    link(split.outputs["X"], across.inputs[0])  # x + y: the same rows on both sides of a corner
    link(split.outputs["Y"], across.inputs[1])
    link(across.outputs[0], join.inputs["X"])
    link(split.outputs["Z"], join.inputs["Y"])
    wall, tone = new("ShaderNodeTexBrick"), kit.rgb(color)
    wall.inputs["Color1"].default_value, wall.inputs["Color2"].default_value = (*tone, 1), (*(c * 0.55 for c in tone), 1)
    wall.inputs["Mortar"].default_value = (*kit.rgb(mortar), 1)
    for name, value in (("Scale", scale), ("Mortar Size", 0.022), ("Mortar Smooth", 0.4), ("Brick Width", 0.55), ("Row Height", 0.24)):
        wall.inputs[name].default_value = value
    link(join.outputs[0], wall.inputs["Vector"])
    link(wall.outputs["Color"], shader.inputs["Base Color"])
    relief = new("ShaderNodeBump")
    relief.inputs["Strength"].default_value, relief.inputs["Distance"].default_value = bump, 0.015
    relief.invert = True
    link(wall.outputs["Fac"], relief.inputs["Height"])
    link(shader.inputs["Normal"].links[0].from_socket, relief.inputs["Normal"])
    link(relief.outputs[0], shader.inputs["Normal"])
    return material


def lit_room(light, curtain, strength):
    """What one sees in a window at night: curtains at the sides, and a lamp under the ceiling."""
    material = kit.material.glow(light, strength, name="Pane")
    tree, shader = material.node_tree, material.node_tree.nodes["Principled BSDF"]
    where, split = tree.nodes.new("ShaderNodeTexCoord"), tree.nodes.new("ShaderNodeSeparateXYZ")
    cloth, high = tree.nodes.new("ShaderNodeValToRGB"), tree.nodes.new("ShaderNodeMapRange")
    for _ in range(4):
        cloth.color_ramp.elements.new(0.5)
    for stop, (place, color) in zip(cloth.color_ramp.elements, ((0, curtain), (0.2, curtain), (0.24, light), (0.76, light), (0.8, curtain), (1, curtain))):  # fmt: skip
        stop.position, stop.color = place, (*kit.rgb(color), 1)
    high.inputs["To Min"].default_value, high.inputs["To Max"].default_value = 0.35 * strength, 1.5 * strength
    tree.links.new(where.outputs["Generated"], split.inputs[0])
    tree.links.new(split.outputs["X"], cloth.inputs[0])
    tree.links.new(split.outputs["Z"], high.inputs["Value"])
    tree.links.new(cloth.outputs[0], shader.inputs["Emission Color"])
    tree.links.new(high.outputs[0], shader.inputs["Emission Strength"])
    return material


class Alley:
    def __init__(self, rng):
        self.rng, m = rng, kit.material
        self.oak, self.dark = m.wood("#6B4528", scale=5, axis="Z", name="Oak"), m.wood("#3A2416", scale=6, axis="Z", name="Dark oak")
        self.iron, self.tile = m.metal("black", roughness=0.4, name="Iron"), m.concrete("#8A4B35", scale=8, name="Tiles")
        self.green = [m.plastic(color, roughness=0.5, name="Leaf") for color in ("#3E6B35", "#5C8A3F", "#2C5230")]
        self.petals = [m.plastic(color, roughness=0.6, name="Petal") for color in ("#E8567A", "#F3C64E", "#F4EBD9")]
        self.panes = [lit_room(*look) for look in (("#FFB52E", "#C8641C", 2.4), ("#FFC653", "#A8402A", 2.8), ("#FFA526", "#8E5A1E", 1.9))]
        self.bulb = m.glow("#FFB03A", 14, name="Bulb")
        blade = bpy.data.meshes.new("Blade")
        half = [(0.16, 0.12), (0.29, 0.34), (0.27, 0.58), (0.14, 0.82)]  # and a fold along the middle
        spine = [(0, y, -0.08) for y in (0.12, 0.34, 0.58, 0.82)]
        blade.from_pydata([(0, 0, 0), (0, 1, 0), *spine, *((x, y, 0) for x, y in half), *((-x, y, 0) for x, y in half)], [], [f for k in (6, 10) for f in ((0, k, 2), *((2 + i, k + i, k + i + 1, 3 + i) for i in range(3)), (5, k + 3, 1))])  # fmt: skip
        self.blades = []
        for material in (*self.green, *self.petals):
            data = blade.copy()
            data.materials.append(material)
            self.blades.append(data)

    def leaves(self, center, spread, count, size=0.05, flowers=0.0):
        """A small bush: leaves in all directions."""
        for _ in range(count):
            flower = self.rng.random() < flowers
            obj = bpy.data.objects.new("Leaf", self.blades[self.rng.randrange(3, 6) if flower else self.rng.randrange(3)])
            obj.location = Vector(center) + Vector([self.rng.gauss(0, s) for s in spread])
            obj.rotation_euler = [self.rng.uniform(0, 6.3) for _ in range(3)]
            obj.scale = (size * self.rng.uniform(0.6, 1.3),) * 3
            bpy.context.scene.collection.objects.link(obj)

    def window(self, at, facing, wide=0.3, tall=0.42, lit=True, box=True, columns=2, rows=3):
        """`facing`: the direction in which it looks, (1, 0), (-1, 0) or (0, -1)."""
        turn = Matrix.Translation(at) @ Matrix.Rotation(math.atan2(facing[0], -facing[1]), 4, "Z")
        spin = turn.to_euler()

        def part(material, x, y, z, *size):
            beam(material, turn @ Vector((x, y, z)), size, 0.005, spin)

        glass = self.rng.choice(self.panes) if lit else kit.material.plastic("#101A26", roughness=0.05, name="Night pane")
        part(glass, 0, 0.0, 0, wide, 0.02, tall)
        for x in (-wide / 2, wide / 2):
            part(self.dark, x, -0.02, 0, 0.035, 0.06, tall + 0.06)
        part(self.dark, 0, -0.02, tall / 2 + 0.015, wide + 0.1, 0.07, 0.04)
        part(self.dark, 0, -0.035, -tall / 2 - 0.015, wide + 0.12, 0.1, 0.035)
        for i in range(1, columns):
            part(self.dark, wide * (i / columns - 0.5), -0.02, 0, 0.014, 0.025, tall)
        for i in range(1, rows):
            part(self.dark, 0, -0.02, tall * (i / rows - 0.5), wide, 0.025, 0.014)
        if box:
            part(self.oak, 0, -0.1, -tall / 2 - 0.01, wide, 0.1, 0.07)
            self.leaves(turn @ Vector((0, -0.1, -tall / 2 + 0.06)), (abs(facing[1]) * wide / 4 + 0.02, abs(facing[0]) * wide / 4 + 0.02, 0.022), 90, 0.05, 0.35)  # fmt: skip

    def lantern(self, at, watts=3.0):
        """Hangs under `at`."""
        x, y, z = at
        beam(self.iron, (x, y, z - 0.02), (0.1, 0.1, 0.02))
        beam(self.iron, (x, y, z - 0.17), (0.085, 0.085, 0.018))
        for sx in (-1, 1):
            for sy in (-1, 1):
                beam(self.iron, (x + sx * 0.038, y + sy * 0.038, z - 0.095), (0.008, 0.008, 0.14), 0.001)
        paint(kit.stage.sphere((x, y, z - 0.1), 0.026, detail=3), self.bulb).visible_shadow = False
        lamp((x, y, z - 0.1), watts)

    def house(self, side, front, back, reach, high, wall, floors):
        """A house on the left (-1) or on the right (1). `reach`: how far it stands into the alley."""
        inner = side * (BOX - reach)
        middle, long = (front + back) / 2, back - front
        beam(wall, (side * (BOX - reach / 2), middle, high / 2), (reach, long, high), 0.01)
        for z in (*floors, high):  # beams along both walls
            beam(self.oak, (inner - side * 0.012, middle, z), (0.05, long + 0.03, 0.06))
            beam(self.oak, (side * (BOX - reach / 2), front - 0.012, z), (reach + 0.05, 0.05, 0.06))
        for y in (front, back):
            beam(self.oak, (inner - side * 0.01, y, high / 2), (0.06, 0.06, high))
        # a roof of tiles that hangs over the alley, on a gable
        slope, steps = math.radians(38), math.ceil((reach + 0.17) / 0.075) + 1
        rise = reach * math.tan(slope)
        gable = bpy.data.meshes.new("Gable")
        gable.from_pydata([(x, y, z) for y in (front, back) for x, z in ((inner, high), (side * BOX, high), (side * BOX, high + rise))], [], [(0, 1, 2), (3, 5, 4), (0, 2, 5, 3), (0, 3, 4, 1)])  # fmt: skip
        gable = bpy.data.objects.new("Gable", gable)
        bpy.context.scene.collection.objects.link(gable)
        paint(gable, wall)
        beam(self.oak, (side * (BOX - reach / 2), front - 0.02, high + rise / 2), (reach / math.cos(slope) + 0.2, 0.05, 0.05), 0.006, (0, -side * slope, 0))  # fmt: skip
        for row in range(steps):
            for i in range(int(long / 0.1) + 2):
                x = inner - side * (0.17 - 0.075 * row)
                tile = beam(self.tile, (x, front - 0.06 + 0.1 * i + 0.05 * (row % 2), high - 0.10 + 0.075 * row * math.tan(slope)), (0.12, 0.094, 0.018), 0.004)  # fmt: skip
                tile.rotation_euler = (self.rng.gauss(0, 0.04), -side * slope + side * 0.12 + self.rng.gauss(0, 0.03), 0)


def book(x, wide, tall, deep, color, rng, title, gold, lean=0.0):
    """Stands at x with its back to us: cloth or leather, raised bands, gold lines and a title. Returns its right side."""
    whole = bpy.data.objects.new("Book", None)
    bpy.context.scene.collection.objects.link(whole)
    whole.location, whole.rotation_euler.y = (x + wide / 2, 0, 0), lean
    leather = kit.material.plastic(color, roughness=0.5, name="Leather")
    shader = leather.node_tree.nodes["Principled BSDF"]
    grain = leather.node_tree.nodes.new("ShaderNodeTexVoronoi")
    grain.inputs["Scale"].default_value = 45
    where = leather.node_tree.nodes.new("ShaderNodeTexCoord")
    leather.node_tree.links.new(where.outputs["Object"], grain.inputs["Vector"])
    bump = leather.node_tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.25, 0.01
    leather.node_tree.links.new(grain.outputs["Distance"], bump.inputs["Height"])
    leather.node_tree.links.new(bump.outputs[0], shader.inputs["Normal"])

    def back(z, high, material, more=0.0):  # a slice of the round back of the book
        around = [(wide / 2 * math.sin(a) * (1 + more), -(0.16 + 0.0 * wide) * math.cos(a) * (1 + more * 1.4)) for a in (math.radians(-90 + 6 * i) for i in range(31))]  # fmt: skip
        mesh = bpy.data.meshes.new("Back")
        mesh.from_pydata([(px, py, zz) for zz in (z, z + high) for px, py in around], [], [(i, i + 1, i + 32, i + 31) for i in range(30)] + [tuple(range(31, 62)), tuple(reversed(range(31)))])  # fmt: skip
        obj = bpy.data.objects.new("Back", mesh)
        bpy.context.scene.collection.objects.link(obj)
        obj.parent = whole
        soft = obj.modifiers.new("Bevel", "BEVEL")
        soft.width, soft.segments = 0.01, 3
        mesh.shade_smooth()
        soft.harden_normals = True
        paint(obj, material)

    back(0, tall, leather)
    for sx in (-1, 1):
        beam(leather, (sx * (wide / 2 - 0.02), deep / 2, tall / 2), (0.04, deep, tall), 0.012).parent = whole
    beam(kit.material.paper("#D9C6A0"), (0, deep / 2, tall / 2 - 0.02), (wide - 0.08, deep - 0.05, tall - 0.12), 0.0).parent = whole
    for z in (0.12, 0.3, 0.70, 0.88):
        back(z * tall - 0.02, 0.04, leather, 0.05)
        for dz in (-0.05, 0.05):
            back(z * tall + dz, 0.008, gold, 0.006)
    corners = rng.choice((3, 4, 6, 8, 96))
    for radius in (0.05, 0.085):
        ring = paint(kit.stage.torus((0, -0.165, 0.79 * tall), radius, 0.004, sides=corners), gold)
        ring.rotation_euler, ring.parent = (math.pi / 2, 0, 0) if corners != 3 else (math.pi / 2, -math.pi / 6, 0), whole
    paint(kit.stage.sphere((0, -0.162, 0.79 * tall), 0.018, detail=3), gold).parent = whole
    words = kit.text.add(title, size=0.2, depth=0.01, bevel=0, spacing=1.05)
    words.rotation_euler = (math.pi / 2, math.pi / 2, 0)
    bpy.context.view_layer.update()
    fit = min(0.34 * tall / words.dimensions.x, 0.62 * wide / 0.2, 1.4)
    words.scale, words.location, words.parent = (fit,) * 3, (-0.07 * fit, -0.1635, tall / 2), whole
    paint(words, kit.material.metal("gold", roughness=0.5, name="Foil"))
    return x + wide


def build(ctx):
    rng = random.Random("book-nook-8k")  # one street for every size: ctx.rng changes with the name of the picture
    alley = Alley(rng)
    plaster = [kit.material.concrete(color, scale=2.5, name="Plaster") for color in ("#B98B5E", "#7E8C86", "#A65B45", "#C7A878")]
    clay = kit.material.concrete("#A9583A", scale=6, name="Clay")
    stone = bricks("#8C7A68", "#3B332C", 2.6)
    redbrick = bricks("#8E4A34", "#5A4A40", 3.4)

    # ---- the houses: each one stands further into the alley, so that we see their fronts
    alley.house(-1, 0.25, 1.35, 0.34, 2.55, plaster[0], (0.95, 1.75))
    alley.house(1, 0.25, 1.05, 0.30, 2.25, redbrick, (0.9, 1.6))
    alley.house(-1, 1.35, 2.35, 0.62, 2.2, stone, (0.9, 1.55))
    alley.house(1, 1.05, 2.05, 0.60, 2.65, plaster[1], (0.95, 1.7))
    alley.house(1, 2.05, 3.0, 0.86, 2.15, plaster[3], (1.0, 1.6))
    alley.house(-1, 2.35, 3.1, 0.84, 2.6, plaster[2], (1.1, 1.8))
    left, right = -BOX + 0.34, BOX - 0.30
    for y, z in ((0.55, 1.35), (1.05, 1.35), (0.8, 2.12)):
        alley.window((left, y, z), (1, 0), 0.3, 0.42, box=z < 2)
    alley.window((left, 0.8, 0.52), (1, 0), 0.75, 0.5, box=False, columns=4)  # a shop
    for y, z in ((0.45, 1.22), (0.85, 1.22), (0.65, 1.95)):
        alley.window((right, y, z), (-1, 0), 0.26, 0.4, box=z < 1.5)
    alley.window((right, 0.65, 0.5), (-1, 0), 0.55, 0.48, box=False, columns=3)
    for x, y, z, facing in (
        (-0.94, 1.35, 1.24, (0, -1)), (-0.94, 1.35, 1.88, (0, -1)), (0.93, 1.05, 1.32, (0, -1)), (0.93, 1.05, 2.12, (0, -1)), (-0.66, 1.85, 1.24, (1, 0)),
        (-1.11, 0.25, 1.35, (0, -1)), (-1.11, 0.25, 2.1, (0, -1)), (1.13, 0.25, 1.25, (0, -1)), (1.13, 0.25, 1.92, (0, -1)), (0.68, 1.55, 1.32, (-1, 0)), (0.68, 1.55, 2.1, (-1, 0)), (-0.62, 2.35, 1.45, (0, -1)), (-0.62, 2.35, 2.2, (0, -1)), (0.62, 2.05, 1.3, (0, -1)),
    ):  # fmt: skip
        alley.window((x, y, z), facing, 0.22, 0.36, lit=rng.random() < 0.85, box=facing[0] == 0 and rng.random() < 0.7)
    for x in (-1.11, 1.13):  # two shops look at us
        alley.window((x, 0.25, 0.48), (0, -1), 0.22, 0.52, box=False, rows=4)
        for i in range(8):  # jars on two boards, against the light
            z, jar = 0.24 + 0.26 * (i // 4), rng.uniform(0.05, 0.11)
            paint(kit.stage.cylinder((x - 0.078 + 0.052 * (i % 4), 0.232, z + jar / 2), 0.019, jar, bevel=0.005, sides=24, top=0.014), rng.choice((clay, alley.iron, *alley.green)))  # fmt: skip
    for x, y in ((-0.93, 1.33), (0.93, 1.03), (-0.62, 2.33)):  # doors
        beam(alley.oak, (x, y, 0.36), (0.26, 0.05, 0.66))
        beam(alley.dark, (x, y - 0.01, 0.71), (0.36, 0.1, 0.05))
        for i in range(4):
            beam(alley.dark, (x - 0.1 + 0.066 * i, y - 0.028, 0.36), (0.055, 0.01, 0.62), 0.004)
        paint(kit.stage.sphere((x + 0.08, y - 0.045, 0.34), 0.014, detail=3), kit.material.metal("brass"))
    for side, y, color in ((-1, 0.8, "#B8442F"), (1, 0.65, "#2F6B63")):  # awnings with stripes
        cloth = [kit.material.fabric(tone, scale=2, name="Awning") for tone in (color, "#EFE3CB")]
        for i in range(8):
            beam(cloth[i % 2], ((left if side < 0 else right) - side * 0.1, y - 0.35 + 0.1 * i, 0.86), (0.26, 0.1, 0.012), 0.002, (0, side * -0.5, 0))

    # ---- the ground: wet cobbles, then steps up to the light at the end
    wet = [kit.material.concrete(color, scale=7, name="Cobble") for color in ("#6E675F", "#57534F", "#7F7366", "#4A4B50")]
    for material in wet:
        material.node_tree.nodes["Principled BSDF"].inputs["Coat Weight"].default_value = 0.8
        material.node_tree.nodes["Principled BSDF"].inputs["Coat Roughness"].default_value = 0.12
    beam(kit.material.concrete("#2A2622"), (0, 1.6, -0.03), (2 * BOX, DEEP, 0.06), 0)
    for row in range(26):
        for i in range(24):
            at = (-BOX + 0.055 + 0.108 * i + 0.054 * (row % 2), 0.09 + 0.085 * row, 0.02 + rng.gauss(0, 0.004))
            beam(rng.choice(wet), at, (0.1 * rng.uniform(0.86, 0.98), 0.078, 0.06), 0.018, (rng.gauss(0, 0.05), rng.gauss(0, 0.05), rng.gauss(0, 0.05)))  # fmt: skip
    for i in range(9):
        beam(wet[2], (0, 2.3 + 0.1 * i, 0.03 + 0.075 * i), (0.96, 0.14, 0.09), 0.012)

    # ---- the end: the night over the old town, the moon, a clock tower
    night = kit.material.glow("#1C3F78", 1.0, name="Night")
    tree = night.node_tree
    split, ramp = tree.nodes.new("ShaderNodeSeparateXYZ"), tree.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.3, 0.8
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[1].color = (*kit.rgb("#7FA6C9"), 1), (*kit.rgb("#122B5C"), 1)
    tree.links.new(tree.nodes.new("ShaderNodeTexCoord").outputs["Generated"], split.inputs[0])
    tree.links.new(split.outputs["Z"], ramp.inputs[0])
    tree.links.new(ramp.outputs[0], tree.nodes["Principled BSDF"].inputs["Emission Color"])
    beam(night, (0, DEEP + 0.45, 1.7), (3.2, 0.02, 3.6), 0)
    paint(kit.stage.sphere((0.12, DEEP + 0.35, 2.6), 0.15), kit.material.glow("#FFF2D0", 4.0, name="Moon"))
    star = kit.material.glow("#DCE9FF", 6.0, name="Star")
    for _ in range(60):
        paint(kit.stage.sphere((rng.uniform(-1, 1), DEEP + 0.4, rng.uniform(2.0, 3.25)), rng.uniform(0.003, 0.008), detail=2), star)
    for depth, color, towers in ((0.3, "#4A73A3", ((-0.42, 1.35, 0.24), (-0.14, 1.12, 0.34), (0.34, 1.3, 0.36))), (0.2, "#1B3560", ((-0.3, 0.98, 0.34), (0.12, 1.55, 0.2), (0.42, 1.02, 0.3)))):  # fmt: skip
        far = kit.material.glow(color, 0.8, name="Far")
        for x, high, wide in towers:
            beam(far, (x, DEEP + depth, high / 2), (wide, 0.02, high), 0)
            roof = paint(kit.stage.cylinder((x, DEEP + depth, high + 0.6 * wide), 0.86 * wide, 1.2 * wide, bevel=0, top=0, sides=4), far)
            roof.rotation_euler.z = math.pi / 4
            for i in range(3):
                beam(alley.panes[1], (x + rng.uniform(-0.25, 0.25) * wide, DEEP + depth - 0.02, high - 0.12 - 0.13 * i), (0.025, 0.01, 0.045), 0)
    beam(far, (0, DEEP + 0.21, 0.45), (1.6, 0.02, 0.9), 0)
    clock = paint(kit.stage.cylinder((0.12, DEEP + 0.16, 1.45), 0.07, 0.02, bevel=0), kit.material.glow("#FFE3B0", 3.0, name="Clock"))
    clock.rotation_euler.x = math.pi / 2
    moonlight = kit.light.area("Moonlight", (0.12, DEEP + 0.18, 2.6), (0, 0.8, 0.0), 22, 0.6, color="#6FA0FF")
    moonlight.data.shape, moonlight.visible_camera = "DISK", False  # round: the haze shows its shape around the moon
    for angle, long in ((0.0, 0.05), (2.0, 0.035)):
        way = Vector((math.sin(angle), 0, math.cos(angle)))
        beam(alley.dark, Vector((0.12, DEEP + 0.14, 1.45)) + way * long / 2, (0.008, 0.004, long), 0, (0, angle, 0))

    # ---- lamps, wires, plants, barrels, a cat
    for x, y, z in ((left + 0.2, 0.42, 1.0), (right - 0.2, 1.0, 1.02), (-0.46, 1.5, 1.08), (0.48, 1.95, 1.2), (-0.26, 2.42, 1.62)):
        wall = -1 if x < 0 else 1
        line([(x + wall * 0.24, y, z + 0.05), (x, y, z + 0.05), (x, y, z)], 0.008, alley.iron)
        alley.lantern((x, y, z))
    for y, z, drop in ((0.35, 2.35, 0.3), (1.2, 2.2, 0.26)):
        wire = [(-0.95 + 1.9 * t, y + 0.3 * t, z - drop * 4 * t * (1 - t)) for t in (i / 30 for i in range(31))]
        line(wire, 0.004, alley.iron)
        for i in range(2, 30, 3):
            paint(kit.stage.sphere(Vector(wire[i]) - Vector((0, 0, 0.03)), 0.02, detail=3), alley.bulb)
        lamp(Vector(wire[15]) - Vector((0, 0, 0.12)), 4, size=0.2)
    for x, y, z, way in ((left, 0.28, 0.1, -1), (right, 1.02, 0.1, 1), (-0.66, 1.4, 0.1, -1)):  # ivy climbs
        for _ in range(3):
            at = Vector((x - way * 0.02, y, z))
            for _ in range(42):
                at += Vector((0, rng.gauss(0.004, 0.02), rng.uniform(0.02, 0.055)))
                alley.leaves(at, (0.01, 0.03, 0.03), 5, 0.05)
    for x, y, size in ((-0.80, 0.2, 1.0), (-0.86, 0.42, 0.7), (0.85, 0.24, 1.1), (-0.52, 1.42, 0.8), (0.5, 1.2, 0.8), (0.36, 2.2, 0.6)):
        paint(kit.stage.cylinder((x, y, 0.05 + 0.07 * size), 0.05 * size, 0.14 * size, bevel=0.008, top=0.075 * size), clay)
        alley.leaves((x, y, 0.05 + 0.23 * size), (0.04 * size, 0.04 * size, 0.05 * size), 110, 0.07 * size, rng.choice((0, 0.3)))
    for x, y in ((0.80, 0.85), (0.62, 0.98)):
        paint(kit.stage.cylinder((x, y, 0.17), 0.1, 0.24, bevel=0.02, sides=24), alley.oak)
        for z in (0.09, 0.25):
            paint(kit.stage.cylinder((x, y, z), 0.104, 0.02, bevel=0.002), alley.iron)
    fur = kit.material.plastic("#15110F", roughness=0.7, name="Fur")
    for (x, y, z), size in (((0.14, 0.62, 0.13), (0.065, 0.085, 0.1)), ((0.14, 0.56, 0.255), (0.05, 0.05, 0.047))):
        paint(kit.stage.sphere((x, y, z), 1, detail=4), fur).scale = size
    for side in (-1, 1):
        paint(kit.stage.cylinder((0.14 + side * 0.03, 0.56, 0.305), 0.018, 0.042, bevel=0, top=0.001, sides=4), fur)
    line([(0.14, 0.68, 0.07), (0.21, 0.72, 0.06), (0.27, 0.68, 0.06), (0.29, 0.6, 0.06)], 0.012, fur)

    haze = bpy.data.materials.new("Haze")
    haze.use_nodes = True
    haze.node_tree.nodes.clear()
    fog, out = haze.node_tree.nodes.new("ShaderNodeVolumeScatter"), haze.node_tree.nodes.new("ShaderNodeOutputMaterial")
    fog.inputs["Density"].default_value, fog.inputs["Anisotropy"].default_value = ctx.params.get("haze", 0.045), 0.4
    haze.node_tree.links.new(fog.outputs[0], out.inputs["Volume"])
    beam(haze, (0, DEEP / 2, HIGH / 2), (2 * BOX - 0.01, DEEP - 0.02, HIGH - 0.01), 0)

    # ---- the box, the shelf, the books
    frame = kit.material.wood("#5A3820", scale=1.6, axis="Z", name="Walnut")
    for side in (-1, 1):
        beam(frame, (side * (BOX + 0.05), DEEP / 2, HIGH / 2), (0.1, DEEP + 0.1, HIGH + 0.1), 0.015)
    across = kit.material.wood("#5A3820", scale=1.6, axis="X", name="Walnut")
    beam(across, (0, DEEP / 2, HIGH + 0.05), (2 * BOX + 0.2, DEEP + 0.1, 0.1), 0.015)
    beam(across, (0, DEEP / 2, -0.06), (2 * BOX + 0.2, DEEP + 0.1, 0.1), 0.015)
    beam(kit.material.wood("#7A4E2C", scale=1.0, axis="X", name="Shelf"), (0, 0.8, -0.26), (16, 6, 0.3), 0.03)
    beam(kit.material.concrete("#2B2420", scale=0.5), (0, DEEP + 0.8, 3), (16, 0.1, 8), 0)
    gold = kit.material.metal("gold", roughness=0.28, name="Gold")
    titles = ["SALT AND STARS", "THE CLOCKMAKER", "NIGHT GARDENS", "SMALL STREETS", "A YEAR OF RAIN", "THE PAPER KING", "LANTERNS", "WINTER HARBOUR", "MOSS", "THE NINTH KEY"]  # fmt: skip
    colors = ["#5B1F1B", "#1E3A34", "#22304F", "#7A4A1F", "#3B2A3F", "#6A2E22", "#2E4A2B", "#8A6A3A", "#1D2C3A", "#4A1D28"]
    for side in (-1, 1):
        x = side * (BOX + 0.115)
        for i in range(5):
            wide, tall = rng.uniform(0.36, 0.66), rng.uniform(2.5, 3.35)
            start = x if side > 0 else x - wide
            k = i + (5 if side > 0 else 0)
            shelf_book = book(start, wide, tall, 2.4, colors[k], rng, titles[k], gold)
            x = shelf_book + 0.012 if side > 0 else start - 0.012
    # everything above stands on z = 0, the books on the shelf at -0.11
    for obj in [o for o in ctx.scene.objects if o.name.startswith("Book")]:
        obj.location.z = -0.11

    kit.light.background("#3A4766", 0.12)
    kit.light.area("Reading lamp", (-4.5, -4.0, 5.5), (0, 0, 1.4), 330, 1.2, 1.2, "#FFD2A0")
    kit.light.area("Room", (0, -10, 5.0), (0, 0, 1.6), 420, 9.0, 4.0, "#FFDDB8")  # what the gold reflects
    kit.light.area("Evening", (5.5, -4.0, 2.5), (0.5, 0, 1.4), 60, 2.5, 2.5, "#7FA6FF")

    rig = kit.camera.Rig(target=(0, 0.4, 1.53), lens=46)
    rig.orbit(radius=9.0, start=-6, end=-6, height=0.6)
    rig.focus((0, 0.7, 1.2), fstop=2.0)
    rig.bake()
    kit.render.color("AgX", look="Medium High Contrast", exposure=0.3)
