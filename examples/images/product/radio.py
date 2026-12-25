"""A pocket radio in the morning sun, in three colourways: the set always wears the colour of the radio.

hf blender image examples/images/product/radio.py --vary colour=tomato,moss,cobalt --size 16:9,square,story
"""

import math

import bpy
from mathutils import Vector

from hf_blender import kit

COLOURS = {  # the radio, the wall and the steps behind it, the cup
    "tomato": {"shell": "#B31F10", "wall": "#F0AC8C", "steps": "#DB7453", "accent": "#F2B233"},
    "moss": {"shell": "#1F4F3A", "wall": "#9CC7AC", "steps": "#5F9478", "accent": "#EE8A35"},
    "cobalt": {"shell": "#143A97", "wall": "#7FA6E6", "steps": "#5F84C6", "accent": "#F2583A"},
}
WIDE, TALL, DEEP = 2.7, 1.62, 0.78  # of the shell


def rounded(width, height, radius, x=0.0, y=0.0, steps=40):
    """The outline of a rectangle with round corners."""
    points = []
    for corner, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for i in range(steps + 1):
            a = math.pi / 2 * (corner + i / steps)
            points.append((x + sx * (width / 2 - radius) + radius * math.cos(a), y + sy * (height / 2 - radius) + radius * math.sin(a)))  # fmt: skip
    return points


def plate(name, outlines, depth, bevel, material, parent=None, location=(0, 0, 0), standing=True):
    """Outlines pushed into the depth, with soft edges. The second outline is a hole in the first."""
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.fill_mode = "2D", "BOTH"
    curve.extrude, curve.bevel_depth, curve.offset, curve.bevel_resolution = depth / 2 - bevel, bevel, -bevel, 5
    for outline in outlines:
        spline = curve.splines.new("POLY")
        spline.points.add(len(outline) - 1)
        spline.points.foreach_set("co", [c for x, y in outline for c in (x, y, 0, 1)])
        spline.use_cyclic_u = True
    obj = bpy.data.objects.new(name, curve)
    obj.location, obj.parent = location, parent
    obj.rotation_euler.x = math.pi / 2 if standing else 0
    bpy.context.scene.collection.objects.link(obj)
    curve.materials.append(material)
    return obj


def turned(name, profile, material, parent=None, location=(0, 0, 0), standing=True, knurl=0.0, sides=180):
    """A profile of (radius, height) turned on a lathe. `knurl`: depth of the grip that is cut in its widest part."""
    widest = max(r for r, _ in profile)
    ring = [math.tau * s / sides for s in range(sides)]
    grip = [1 - knurl * (s % 4 < 2) for s in range(sides)]
    points = [((r * (grip[s] if r > 0.97 * widest else 1)) * math.cos(a), (r * (grip[s] if r > 0.97 * widest else 1)) * math.sin(a), z) for r, z in profile for s, a in enumerate(ring)]  # fmt: skip
    faces = [(i * sides + s, i * sides + (s + 1) % sides, (i + 1) * sides + (s + 1) % sides, (i + 1) * sides + s) for i in range(len(profile) - 1) for s in range(sides)]  # fmt: skip
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    obj.location, obj.parent = location, parent
    obj.rotation_euler.x = math.pi / 2 if standing else 0
    bpy.context.scene.collection.objects.link(obj)
    obj.modifiers.new("Edges", "EDGE_SPLIT").split_angle = math.radians(35)
    mesh.materials.append(material)
    return obj


def radio(look):
    """Stands on z = 0 and looks at -Y. Returns the empty that carries it."""
    whole = bpy.data.objects.new("Radio", None)
    bpy.context.scene.collection.objects.link(whole)
    shell = kit.material.ceramic(look["shell"], roughness=0.3, name="Shell")
    dark = kit.material.fabric("#1D1B1A", scale=2.5, name="Speaker cloth")
    steel = kit.material.metal("aluminium", roughness=0.22, name="Aluminium")
    ivory = kit.material.plastic("#F4EBD9", roughness=0.35, name="Ivory")
    ink = kit.material.plastic("#2A2522", roughness=0.5, name="Ink")
    accent = kit.material.plastic(look["accent"], roughness=0.3, name="Accent")
    leather = kit.material.plastic("#9A5B33", roughness=0.5, name="Leather")
    front, middle = -DEEP / 2, TALL / 2 + 0.05

    # the shell: a frame with an opening for the speaker, closed at the back
    opening = rounded(1.42, 1.18, 0.2, x=-0.45)
    plate("Frame", [rounded(WIDE, TALL, 0.36), opening], DEEP, 0.07, shell, whole, (0, 0, middle))
    plate("Cloth", [rounded(1.6, 1.3, 0.2, x=-0.45)], 0.06, 0.01, dark, whole, (0, front + 0.2, middle))
    for i in range(19):  # ribs, long in the middle and short in the corners
        x = -0.45 + (i - 9) * 0.071
        rib = kit.stage.box((x, front + 0.09, middle), (0.036, 0.1, 1.24), bevel=0.016, name="Rib")
        rib.parent = whole
        kit.material.assign(rib, shell)

    # the dial
    x, z = 0.83, middle + 0.2
    turned("Bezel", [(0.40, -0.01), (0.40, 0.035), (0.385, 0.05), (0.37, 0.05), (0.362, 0.02)], steel, whole, (x, front, z))
    turned("Face", [(0.366, 0.02), (0.0001, 0.02)], ivory, whole, (x, front, z))
    for i in range(41):
        angle, long = math.radians(-130 + 6.5 * i), 0.05 if i % 5 == 0 else 0.026
        out = Vector((math.sin(angle), 0, math.cos(angle)))
        tick = kit.stage.box(Vector((x, front - 0.022, z)) + out * (0.345 - long / 2), (0.006, 0.004, long), bevel=0, name="Tick")
        tick.rotation_euler.y, tick.parent = angle, whole
        kit.material.assign(tick, ink)
        if i % 10 == 0:
            number = kit.text.add(str(88 + i // 2), size=0.058, depth=0.02, bevel=0, location=Vector((x, front - 0.022, z - 0.02)) + out * 0.25)  # fmt: skip
            number.parent = whole
            kit.material.assign(number, ink)
    needle = kit.stage.box((0, 0, 0), (0.014, 0.012, 0.16), bevel=0.003, name="Needle")
    needle.rotation_euler.y, needle.parent = math.radians(38), whole
    needle.location = Vector((x, front - 0.03, z)) + Vector((math.sin(math.radians(38)), 0, math.cos(math.radians(38)))) * 0.25
    kit.material.assign(needle, kit.material.plastic("#C8281A", roughness=0.4, name="Needle"))
    turned("Knob", [(0.175, 0.02), (0.175, 0.15), (0.16, 0.17), (0.13, 0.172)], ink, whole, (x, front, z), knurl=0.035)
    turned("Cap", [(0.132, 0.15), (0.132, 0.178), (0.12, 0.186), (0.0001, 0.176)], steel, whole, (x, front, z))
    for i, material in enumerate((accent, ivory, ivory)):
        button = [(0.075, -0.01), (0.075, 0.05), (0.066, 0.062), (0.0001, 0.066)]
        turned("Button", button, material, whole, (x - 0.24 + 0.24 * i, front, middle - 0.46))

    # a leather strap over the top, held by two clamps
    top, half = middle + TALL / 2, WIDE / 2 - 0.42
    arch = [(-half * math.cos(math.pi * i / 60), top + 0.36 * math.sin(math.pi * i / 60) ** 0.6) for i in range(61)]
    strap = bpy.data.meshes.new("Strap")
    strap.from_pydata([(px, side * 0.13, pz) for px, pz in arch for side in (-1, 1)], [], [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(60)])  # fmt: skip
    strap.shade_smooth()
    strap = bpy.data.objects.new("Strap", strap)
    bpy.context.scene.collection.objects.link(strap)
    strap.modifiers.new("Thick", "SOLIDIFY").thickness = 0.045
    edge = strap.modifiers.new("Bevel", "BEVEL")
    edge.width, edge.segments = 0.014, 3
    strap.parent = whole
    kit.material.assign(strap, leather)
    for side in (-1, 1):
        clamp = kit.stage.box((side * half, 0, top + 0.05), (0.1, 0.3, 0.13), bevel=0.02, name="Clamp")
        clamp.parent = whole
        kit.material.assign(clamp, steel)
        for foot in (-1, 1):
            turned("Foot", [(0.09, 0), (0.09, 0.08)], ink, whole, (side * 0.95, foot * 0.2, 0), standing=False)

    # the aerial, in four pieces
    pieces = [z for i in range(4) for z in ((0.030 - 0.006 * i, 0.55 * i), (0.030 - 0.006 * i, 0.55 * (i + 1)))]
    aerial = turned("Aerial", [*pieces, (0.034, 2.2), (0.034, 2.27), (0.0001, 2.28)], steel, whole, (1.12, 0.24, top - 0.06), standing=False, sides=32)  # fmt: skip
    aerial.rotation_euler = (0, math.radians(24), 0)
    return whole


def palm_shadow(sun, target, turn, size, distance=5.0):
    """A leaf that the camera never sees, between the sun and the point where its shadow falls."""
    points, faces = [], []
    for i in range(30):
        along = -2.2 + 0.15 * i
        for side in (-1, 1):
            long, a = 1.6 * math.sin(math.pi * (i + 3) / 35) ** 0.6, side * math.radians(66 - 1.5 * i)
            way, across = Vector((math.sin(a), math.cos(a), 0)) * long, Vector((math.cos(a), -math.sin(a), 0)) * 0.05
            n, root = len(points), Vector((0, along, 0))
            points += [root, root + way * 0.35 + across, root + way, root + way * 0.35 - across]
            faces.append((n, n + 1, n + 2, n + 3))
    mesh = bpy.data.meshes.new("Palm")
    mesh.from_pydata(points, [], faces)
    leaf = bpy.data.objects.new("Palm", mesh)
    leaf.location = Vector(target) + sun.rotation_euler.to_matrix() @ Vector((0, 0, distance))
    leaf.rotation_euler, leaf.scale = sun.rotation_euler, (size,) * 3
    leaf.rotation_euler.rotate_axis("Z", math.radians(turn))
    leaf.visible_camera = leaf.visible_glossy = False
    bpy.context.scene.collection.objects.link(leaf)


def cup(material, location):
    """An espresso on its saucer: it says how large the radio is."""
    saucer = [(0.0001, 0), (0.24, 0), (0.27, 0.02), (0.46, 0.075), (0.47, 0.09), (0.455, 0.092), (0.25, 0.045), (0.0001, 0.04)]
    side = [(0.17 + 0.16 * math.sin(math.pi / 2 * t) ** 0.8, 0.05 + 0.4 * t) for t in (i / 24 for i in range(25))]
    inside = [(r - 0.035, z) for r, z in reversed(side[3:])]
    turned("Saucer", saucer, material, None, location, standing=False)
    turned("Cup", [(0.0001, 0.05), *side, (0.322, 0.462), (0.305, 0.46), *inside, (0.0001, 0.1)], material, None, location, standing=False)  # fmt: skip
    turned("Coffee", [(0.29, 0.375), (0.0001, 0.375)], kit.material.plastic("#3A1D0E", roughness=0.08, name="Coffee"), None, location, standing=False)  # fmt: skip
    ear = kit.stage.torus(Vector(location) + Vector((0.36, -0.04, 0.27)), radius=0.105, thickness=0.028, name="Ear")
    ear.rotation_euler, ear.scale = (math.pi / 2, 0, 0), (1, 1.15, 1)
    kit.material.assign(ear, material)


def build(ctx):
    look = COLOURS[ctx.params.get("colour", "tomato")]
    plaster = kit.material.concrete(look["steps"], scale=0.7, name="Plaster")
    kit.material.assign(kit.stage.cyclorama(back=3.4, radius=0.8), kit.material.concrete(look["wall"], scale=0.5, name="Wall"))
    for location, size in (((0, 0.2, 0.25), (4.3, 2.4, 0.5)), ((-2.35, 2.0, 0.65), (2.6, 1.5, 1.3)), ((2.75, 1.3, 0.4), (2.3, 1.7, 0.8))):
        kit.material.assign(kit.stage.box(location, size, bevel=0.03, name="Step"), plaster)
    cup(kit.material.ceramic(look["accent"], name="Glaze"), (2.35, 1.0, 0.8))

    body = radio(look)
    body.location, body.rotation_euler.z = (0, 0, 0.5), math.radians(-16)

    sun = kit.light.sun(elevation=34, rotation=-48, strength=6.5, color="#FFDDB0", softness=0.7)
    for target, turn, size in (((-1.7, 3.4, 4.1), 120, 1.0), ((2.6, 3.4, 3.4), 65, 0.9), ((-1.6, -0.6, 0.5), 40, 0.6)):
        palm_shadow(sun, target, turn, size)
    kit.light.gradient_sky(horizon="#77809A", zenith="#E8F0FF", strength=0.5)
    kit.light.area("Window", (3.6, -4.5, 3.0), (0, 0, 1.2), 90, 0.8, 4.0)

    rig = kit.camera.Rig(target=(0.12, 0, 1.55), lens=80)
    rig.orbit(radius=13, start=4, end=4, height=1.9)
    rig.focus((0, -0.5, 1.3), fstop=4)
    rig.bake()
    kit.render.color("AgX", look="Medium High Contrast", exposure=-0.4)
