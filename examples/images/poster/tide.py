"""A poster made of cut paper: a small boat, a low sun, and a whale under them. The sky is left free for the title.

hf blender image examples/images/poster/tide.py --size a3 --text examples/images/poster/poster.toml
"""

import math
import random

import bpy
from mathutils import Vector, noise

from hf_blender import kit

WIDE, TALL = 6.0, 8.5  # of the sheet, and a little more on each side for the bleed
SEA = -0.2  # height of the water line
SUN = Vector((0.7, 0.62))
SKY = ["#F2B48C", "#F5C093", "#F8CD9D", "#FBDAAB", "#FDE7BF"]  # from the front to the back
WATER = ["#0B2B3D", "#0F3A4E", "#15495E", "#1C5B6E", "#2A7180", "#478D95", "#74ACAB"]


class Papers:
    """Sheets of coloured paper, one material for each colour, with the white core that shows where they are cut."""

    def __init__(self):
        self.made = {}
        self.core = kit.material.paper("#F6EFE2", name="Core")

    def material(self, color):
        if color not in self.made:
            self.made[color] = kit.material.paper(color, name=f"Paper {color}")
            shader = self.made[color].node_tree.nodes["Principled BSDF"]
            shader.inputs["Sheen Weight"].default_value = 0.1
            fibres = next(n for n in self.made[color].node_tree.nodes if n.type == "BUMP")
            fibres.inputs["Strength"].default_value = 0.4  # one sees the paper at the size of the print
        return self.made[color]

    def sheet(self, outline, color, depth, name="Sheet", thick=0.02, hole=None, tilt=(0, 0)):
        """Cuts an outline of (x, y) points. `depth`: how far behind the front."""
        curve = bpy.data.curves.new(name, "CURVE")
        curve.dimensions, curve.fill_mode = "2D", "FRONT"
        for line in (outline, hole) if hole else (outline,):
            spline = curve.splines.new("POLY")
            spline.points.add(len(line) - 1)
            spline.points.foreach_set("co", [c for x, y in line for c in (x, y, 0, 1)])
            spline.use_cyclic_u = True
        flat = bpy.data.objects.new(name, curve)
        bpy.context.scene.collection.objects.link(flat)
        mesh = bpy.data.meshes.new_from_object(flat.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        bpy.data.objects.remove(flat)
        obj = bpy.data.objects.new(name, mesh)
        obj.location, obj.rotation_euler = (0, depth, 0), (math.pi / 2 + tilt[0], 0, tilt[1])
        bpy.context.scene.collection.objects.link(obj)
        mesh.materials.clear()
        mesh.materials.append(self.material(color))
        mesh.materials.append(self.core)
        solid = obj.modifiers.new("Thick", "SOLIDIFY")
        solid.thickness, solid.material_offset_rim, solid.offset = thick, 1, 0
        return obj


def smooth(points, steps=10, closed=True):
    """A soft curve through a few points."""
    points, out, n = [Vector(p) for p in points], [], len(points)
    for i in range(n if closed else n - 1):
        a, b, c, d = (points[(i + k) % n] if closed else points[min(max(i + k, 0), n - 1)] for k in (-1, 0, 1, 2))
        for s in range(steps):
            t = s / steps
            out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t**3))
    return out if closed else [*out, points[-1]]


def bowed(corners, bulges, steps=24):
    """Straight cuts between corners, each with a little belly."""
    out = []
    for a, b, bulge in zip(map(Vector, corners), map(Vector, [*corners[1:], corners[0]]), bulges):
        side = Vector((b.y - a.y, a.x - b.x))
        out += [a.lerp(b, i / steps) + side * bulge * 4 * (i / steps) * (1 - i / steps) for i in range(steps)]
    return out


def circle(center, radius, wobble=0.0, seed=0, sides=160):
    out = []
    for i in range(sides):
        a = math.tau * i / sides
        r = radius * (1 + wobble * noise.noise((math.cos(a) * 1.3, math.sin(a) * 1.3, seed)))
        out.append((center[0] + r * math.cos(a), center[1] + r * math.sin(a)))
    return out


def waves(level, height, length, shift, seed):
    """Crests with a sharp top, like scissors make them, down to the bottom of the sheet."""
    line = []
    for i in range(601):
        x = -WIDE / 2 - 1 + (WIDE + 2) * i / 600
        crest = 1 - abs(math.sin(math.pi * (x / length + shift + 0.12 * noise.noise((x * 0.5, seed, 0))))) ** 0.75
        line.append((x, level + height * crest + 0.18 * noise.noise((x * 0.35, seed, 3))))
    return [*line, (WIDE / 2 + 1, -TALL), (-WIDE / 2 - 1, -TALL)]


def cloud(x, y, wide, rng):
    """Round heads over a flat base."""
    heads = [(x + wide * (i / 5 - 0.5) * 0.8, wide * (0.13 + 0.12 * math.sin(math.pi * (i + 0.5) / 6)) * rng.uniform(0.85, 1.2)) for i in range(6)]
    top = []
    for i in range(241):
        at = x - wide * 0.62 + 1.24 * wide * i / 240
        rise = max((math.sqrt(max(0, r * r - (at - c) ** 2)) for c, r in heads))
        if rise > 0:
            top.append((at, y + rise))
    return [(top[0][0] - 0.12, y), *top, (top[-1][0] + 0.12, y)]


def along(spine, upper, lower, steps=300):
    """A body: a soft spine, and how far the back and the belly are from it, from the head (0) to the tail (1)."""
    line = smooth(spine, 30, closed=False)
    upper, lower = smooth(upper, 30, closed=False), smooth(lower, 30, closed=False)

    def value(table, t):
        a, b = next((a, b) for a, b in zip(table, table[1:]) if t <= b.x)
        return a.y + (b.y - a.y) * (t - a.x) / (b.x - a.x)

    back, belly = [], []
    for i in range(steps + 1):
        t = i / steps
        k = t * (len(line) - 2)
        here, way = line[int(k)].lerp(line[int(k) + 1], k % 1), (line[int(k) + 1] - line[int(k)]).normalized()
        side = Vector((-way.y, way.x))  # the body swims to the left: this is up
        back.append(here + side * value(upper, t))
        belly.append(here - side * value(lower, t))
    return back, belly


def whale(paper, depth):
    spine = [(-2.3, -1.45), (-1.5, -1.55), (-0.6, -1.78), (0.35, -2.1), (1.2, -2.22), (1.85, -1.95), (2.2, -1.4)]
    upper = [(0, 0), (0.008, 0.09), (0.04, 0.2), (0.13, 0.37), (0.27, 0.49), (0.45, 0.46), (0.72, 0.22), (0.93, 0.07), (1, 0.06)]
    lower = [(0, 0), (0.008, 0.11), (0.04, 0.24), (0.13, 0.46), (0.25, 0.58), (0.42, 0.53), (0.72, 0.2), (0.93, 0.07), (1, 0.06)]
    back, belly = along(spine, upper, lower)
    for near, color, fluke in ((0, "#33586E", [(2.19, -1.56), (2.26, -1.16), (2.55, -0.9), (2.95, -0.86), (2.78, -1.12), (2.34, -1.44)]),
                         (1, "#3E6A80", [(2.3, -1.6), (2.2, -1.14), (1.84, -0.82), (1.36, -0.74), (1.6, -1.04), (2.04, -1.42)])):  # fmt: skip
        paper.sheet(smooth(fluke), color, depth - 0.03 - 0.03 * near, "Fluke")
    paper.sheet([*back, *reversed(belly)], "#4C7D92", depth, "Whale")
    # the belly: pale paper, with long cuts
    jaw = [b.lerp(a, 0.36 * (1 - i / 200) ** 0.5) for i, (a, b) in enumerate(zip(back[4:204], belly[4:204]))]
    low = belly[4:204]
    paper.sheet([*jaw, *reversed(low)], "#E9DDC6", depth - 0.05, "Belly")
    for k in range(1, 7):
        cut = [a.lerp(b, k / 7) for a, b in zip(jaw, low)][6 + 2 * k : 184 - 14 * k]
        thin = [Vector((0, 0.011 * math.sin(math.pi * i / (len(cut) - 1)) ** 0.4)) for i in range(len(cut))]
        paper.sheet([*(p + t for p, t in zip(cut, thin)), *(p - t for p, t in reversed(list(zip(cut, thin))[1:-1]))], "#7F9A9E", depth - 0.075, "Cut", 0.006)  # fmt: skip
    fin = smooth([(-0.95, -2.0), (-0.68, -1.92), (-0.42, -2.22), (-0.2, -2.72), (-0.1, -3.16), (-0.4, -3.02), (-0.75, -2.6), (-0.98, -2.22)])
    paper.sheet(fin, "#3E6A80", depth - 0.16, "Fin", tilt=(0.06, 0.0))
    eye = Vector((-1.62, -1.62))
    paper.sheet(circle(eye, 0.07), "#F6EFE2", depth - 0.05, "Eye")
    paper.sheet(circle(eye + Vector((-0.008, 0)), 0.045), "#0B2B3D", depth - 0.08, "Eye")


def boat(paper, x, y, depth):
    at = lambda points: [(x + 0.9 * px, y + 0.9 * py) for px, py in points]  # noqa: E731
    paper.sheet(at([(-0.02, 0.1), (0.02, 0.1), (0.015, 1.32), (-0.015, 1.32)]), "#4A2A22", depth, "Mast")
    paper.sheet(at(bowed([(-0.05, 0.25), (-0.05, 1.22), (-0.54, 0.29)], (0, -0.07, -0.05))), "#F6EFE2", depth - 0.05, "Sail", tilt=(0, 0.12))
    paper.sheet(at(bowed([(0.05, 0.24), (0.05, 1.28), (0.64, 0.3)], (0, 0.09, 0.05))), "#1C5B6E", depth - 0.03, "Sail", tilt=(0, -0.12))
    paper.sheet(at([(0.0, 1.28), (0.24, 1.37), (0.0, 1.46)]), "#C2452D", depth - 0.025, "Flag")
    paper.sheet(at(bowed([(-0.64, 0.2), (0.72, 0.24), (0.42, -0.17), (-0.42, -0.17)], (0.05, 0.08, 0.02, 0.08))), "#7A3322", depth - 0.08, "Hull")


def kelp(paper, x, tall, color, depth, rng):
    """A stem with its leaves, cut in one go."""
    base, sway = -TALL / 2 - 0.3, rng.uniform(0, 6)
    stem = [Vector((x + 0.14 * math.sin(sway + 1.3 * tall * t), base + tall * t)) for t in (i / 60 for i in range(61))]
    half = [Vector((0.026 - 0.0004 * i, 0)) for i in range(61)]
    paper.sheet([*(p + h for p, h in zip(stem, half)), *(p - h for p, h in reversed(list(zip(stem, half))))], color, depth, "Stem")
    for i in range(5, 61, 5):
        side, size = 1 if i // 4 % 2 else -1, (0.62 - 0.0055 * i) * rng.uniform(0.85, 1.15)
        way = Vector((side * 0.8, 0.75)) * size
        across = Vector((-way.y, way.x)).normalized() * 0.09 * (0.5 + size)
        root = stem[i]
        paper.sheet(smooth([root, root + way * 0.35 + across, root + way * 0.75 + across * 0.7, root + way, root + way * 0.7 - across * 0.8, root + way * 0.3 - across * 0.8], 6), color, depth - 0.02 - 0.01 * (i % 3), "Leaf", tilt=(0, side * 0.15))  # fmt: skip


def fish(paper, x, y, size, color, depth):
    body = smooth([(-1, 0), (-0.5, 0.3), (0.1, 0.28), (0.72, 0.05), (1.15, 0.3), (1.05, 0), (1.15, -0.3), (0.72, -0.05), (0.1, -0.28), (-0.5, -0.28)], 6)
    paper.sheet([(x + size * p.x, y + size * p.y) for p in body], color, depth, "Fish", 0.012)


def build(ctx):
    paper, rng = Papers(), random.Random("tide-a3")  # the same at every size: ctx.rng changes with the name of the picture

    # the sky: rings around the sun, each one further behind
    border = [(-4.5, -5.5), (4.5, -5.5), (4.5, 5.5), (-4.5, 5.5)]
    for i, radius in enumerate((1.52, 1.3, 1.1, 0.91)):
        paper.sheet(border, SKY[i], 0.9 + 0.22 * i, "Sky", hole=circle(SUN, radius, 0.05, i))
    paper.sheet(border, SKY[4], 1.95, "Sky")
    paper.sheet(circle(SUN, 0.68), "#EF6A3C", 1.7, "Sun")
    for x, y, wide, color, depth in ((-2.5, 1.35, 1.5, "#FBE9D2", 0.62), (2.6, 1.45, 1.6, "#FBE9D2", 0.7), (-0.5, 0.95, 1.0, "#F9D9B8", 0.75)):
        paper.sheet(cloud(x, y, wide, rng), color, depth, "Cloud", tilt=(0.03, 0))
    for x, y, size in ((-1.0, 1.5, 0.15), (-0.7, 1.66, 0.11), (-1.35, 1.7, 0.1)):
        wing = [(-1, 0.25), (-0.5, 0.42), (0, 0), (0.5, 0.42), (1, 0.25), (0.45, 0.2), (0, -0.22), (-0.45, 0.2)]
        paper.sheet([(x + size * a, y + size * b) for a, b in wing], "#7A3322", 0.55, "Bird", 0.01, tilt=(0.1, 0))

    # an island with its lighthouse, far away
    hill = [(-1.75 + 0.95 * math.cos(math.pi * i / 40), SEA + 0.1 + 0.42 * math.sin(math.pi * i / 40) ** 1.4 + 0.02 * (i % 3)) for i in range(41)]
    paper.sheet(hill, "#C77B58", 0.88, "Island")
    tower = lambda low, high: [(-1.8 + s * (0.1 - 0.05 * z), SEA + 0.45 + 0.62 * z) for s, z in ((-1, low), (1, low), (1, high), (-1, high))]  # fmt: skip # noqa: E731
    paper.sheet(tower(0, 1), "#F6EFE2", 0.84, "Tower")
    for low in (0.22, 0.62):
        paper.sheet(tower(low, low + 0.18), "#C2452D", 0.815, "Band")
    paper.sheet([(-1.88, SEA + 1.07), (-1.72, SEA + 1.07), (-1.75, SEA + 1.2), (-1.8, SEA + 1.27), (-1.85, SEA + 1.2)], "#7A3322", 0.82, "Lantern")

    # the sea, from the back to the front, with the boat between two waves
    paper.sheet(waves(SEA + 0.22, 0.10, 0.62, 0.1, 1), WATER[6], 0.85, "Wave")
    paper.sheet(waves(SEA + 0.05, 0.13, 0.78, 0.4, 2), WATER[5], 0.72, "Wave")
    boat(paper, 0.55, SEA + 0.12, 0.6)
    paper.sheet(waves(SEA - 0.16, 0.16, 0.92, 0.2, 3), WATER[4], 0.46, "Wave")
    whale(paper, 0.3)
    for i in range(16):
        x, y = rng.uniform(0.0, 1.15), rng.uniform(-1.3, -0.72)
        fish(paper, x, y - 0.1 * x, rng.uniform(0.07, 0.11), rng.choice(["#F2A65A", "#E4572E", "#F6EFE2"]), 0.3 - 0.01 * i)
    for i in range(9):
        paper.sheet(circle((-2.12 + 0.12 * math.sin(i * 2.1), -1.12 + 0.09 * i), 0.03 + 0.012 * (i % 3), sides=40), "#A9D0CC", 0.28, "Bubble", 0.01)

    # the floor of the sea, darker and nearer: it frames the whale
    for i, (level, high) in enumerate(((-2.85, 0.4), (-3.1, 0.3), (-3.3, 0.12))):
        hills = [(x := -4 + 8 * k / 200, level + high * noise.noise((x * 0.7, i * 5.1, 0)) + 0.25 * abs(x) ** 1.5 / 3) for k in range(201)]
        paper.sheet([*hills, (4, -6), (-4, -6)], WATER[2 - i], 0.12 - 0.22 * i, "Floor")
        for k in range(5):
            x = rng.uniform(2.35, 3.1) * (1 if k % 2 else -1)
            kelp(paper, x, rng.uniform(1.5, 2.6) - 0.25 * i, ("#1E6A6B", "#175257", "#C2553B")[i], 0.05 - 0.22 * i, rng)

    kit.light.background("#DCE6F2", 0.35)
    kit.light.area("Key", (-9, -12, 14), (0, 0, 0), 7200, 2.0, 2.0, "#FFE9CC")
    kit.light.area("Fill", (6, -8, 0), (0, 0, 0), 160, 5.0, 5.0, "#CFE2FF")

    rig = kit.camera.Rig(target=(0, 0.5, 0), lens=100)
    rig.orbit(radius=rig.distance_for(WIDE, TALL, 1.0), start=0, end=0, height=0)
    rig.bake()
    kit.render.color("AgX", look="Medium High Contrast", exposure=0.15)
