"""Who is in the shade on a July afternoon, and what would 24 trees or 8 sails change? Place de la République, Paris, from open data.

    hf scene image square.py --assets square.json roofs.npz plans.json looks.py --vary plan=today,planted,grown,old,sails --at 85
    hf scene draft square.py --vary plan=today,planted,sails                         # the same day as a film, side by side

Frame 1 is 08:00, then one frame every 5 minutes: 85 is 15:00, 145 is 20:00.
Measured by others: buildings, roofs, kerbs, the place and the height of each tree (square.json says by whom). Computed: the sun.
Assumed: how wide and how dense the crowns are, the windows, the people. The plans are invented: nobody proposes them.
"""

import json
import math

import bpy
import looks
import numpy as np
from mathutils import Vector

from hf_scene import kit
from hf_scene.kit import measure, record, solid, sunlight


def build(ctx):
    data, plans = (json.loads((ctx.root / name).read_text()) for name in ("square.json", "plans.json"))
    name = ctx.params.get("plan", "today")
    plan, middle, along = plans["plans"][name], Vector(data["monument"]), Vector(plans["along"])
    ctx.scene.frame_start, ctx.scene.frame_end = 1, 145

    def at(u, v):  # along the square, across it
        return tuple(middle + float(u) * along + float(v) * Vector((-along.y, along.x)))

    record.question("Who is in the shade on 21 July?")
    record.version(plan["name"])
    record.note("Zone: 60 x 60 m around the monument. Buildings and trees: IGN, Ville de Paris (open data). Invented plans, nobody proposes them. No cloud, no wind, no temperature.")
    town(data, np.load(ctx.root / "roofs.npz"))
    monument(*data["monument"])
    trees(data["trees"], ctx.rng)
    record.assumed("width of a crown for each metre of height, trees of today", 0.78, "13 m at most: as much green as on the aerial photo")
    record.assumed("light through a full crown", 12, "a dense crown in July", unit="%")
    if "tree" in plan:
        new_trees(plan["tree"], [at(u, v) for u in plans["tree places"][0] for v in plans["tree places"][1]], ctx.rng)
    if "sail" in plan:
        sails(plan["sail"], [(u, v) for u in plans["sail places"][0] for v in plans["sail places"][1]], at)
    people = crowd(at, ctx.rng)

    sun = sunlight.sun(data["latitude"], data["longitude"], "2026-07-21 08:00", "Europe/Paris", north=data["north"], until="2026-07-21 20:00", frames=(1, 145), strength=4.6, color=(1, 0.93, 0.82))
    zone = plans["zone"]
    (u, v), half = zone["middle"], zone["side"] / 2
    corners = [at(u + a * half, v + b * half) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    ground = measure.points(corners, 0.5, z=0.02)
    ground = ground[np.hypot(*(ground[:, :2] - middle).T) > zone["without the monument"]]
    shade = lambda: 100 * measure.shade(ground, sun, ignore=people)  # noqa: E731
    record.answer("of the zone in the shade", shade, unit="%", live=True, check={85: plans["check"][name]}, tolerance=1)

    kit.light.gradient_sky(horizon="#DCE8F0", zenith="#6E9CCB", strength=0.75)
    ctx.scene.view_settings.look = "AgX - Medium High Contrast"
    ctx.scene.camera = camera("Air", (*at(-46, -128), 88), (*at(3, 14), 0), 34)
    camera("Walk", (*at(29, 33), 1.65), (*at(-14, -8), 5.2), 22)
    camera("Bench", (*at(-8, -24), 1.65), (*at(-3, 20), 5.0), 22)


def town(data, roofs):
    """Walls up to the edge of each roof, then the surface that a laser measured from a plane, a point every metre."""
    stone, zinc = looks.facade(), kit.material.plastic("#8C949B", roughness=0.6, name="Zinc")
    for number, one in enumerate(data["buildings"]):
        outline, *holes = one["outline"]
        walls = solid.slab(f"Building {number}", outline, one["base"] - 3, one["eave"], stone, holes=holes)
        looks.unroll(walls, one["base"])
    heights = roofs["height_in_5_cm"]
    down, right = np.indices(heights.shape)
    x, y = roofs["first"][0] + right, roofs["first"][1] - down
    known = heights > -32768
    index = np.where(known, np.cumsum(known).reshape(known.shape) - 1, -1)
    squares = np.stack([index[:-1, :-1], index[1:, :-1], index[1:, 1:], index[:-1, 1:]], -1)
    looks.mesh("Roofs", np.stack([x[known], y[known], heights[known] / 20], 1), squares[(squares >= 0).all(-1)], zinc)

    solid.box("Road", (-2000, 2000, -2000, 2000, -1, -0.12), kit.material.concrete("#6F7073", name="Asphalt"))
    paving, paint = kit.material.concrete("#B9B2A6", name="Paving"), kit.material.plastic("#A9A9A6", roughness=0.8, name="Paint")
    for kind, bottom, top, material in (("pavements", -0.14, 0.0, paving), ("crossings", -0.13, -0.112, paint)):
        for number, (outline, *holes) in enumerate(data[kind]):
            solid.slab(f"{kind} {number}", outline, bottom, top, material, holes=holes)
    solid.slab("Square", data["square"][0], -0.1, 0.006, looks.slabs(), holes=data["square"][1:])


def monument(x, y):
    """Its outline up to 14 m from the laser, its top from the length of its shadow on the aerial photo."""
    stone, bronze = kit.material.concrete("#CFC6B4", name="Stone"), kit.material.metal("#5C6B5A", roughness=0.5, name="Bronze")
    steps = [(10.2, 0), (10.2, 0.35), (6.6, 0.36), (6.6, 1.2), (5.2, 1.3), (5, 4.2), (3.4, 4.6), (3.2, 7.2), (2.5, 7.6), (2.2, 13.6), (2.6, 13.8), (2.6, 14.3), (0.01, 14.3)]
    looks.turned("Pedestal", steps, x, y, stone)
    looks.turned("Statue", [(1.35, 14.3), (1.15, 16), (0.75, 18), (0.95, 19.6), (0.55, 20.6), (0.28, 20.8), (0.42, 21.4), (0.3, 22), (0.01, 22.2)], x, y, bronze)
    arm = kit.stage.cylinder((x + 0.75, y + 0.3, 21.3), 0.17, 3.0, bevel=0, sides=16, name="Arm")
    arm.rotation_euler.y = 0.35
    kit.material.assign(arm, bronze)


def trees(rows, rng):
    crowns = [[looks.crown(f"Crown {kind} {k}", looks.leaves(color, f"Leaves {kind}"), 10 * kind + k) for k in range(3)] for kind, color in enumerate(("#5E7F35", "#6F8A3C", "#557536"))]
    made = [looks.tree("Tree", x, y, height, max(1.9, min(0.78 * height, 13.0)), rng.choice(crowns[kind]), rng) for x, y, height, kind in rows]
    record.given("heights of the 502 trees of today: least, mean, most", summary(row[2] for row in rows), "Ville de Paris", built=lambda: summary(measure.box(tree)[5] for tree in made), tolerance=0.02)


def summary(heights):
    heights = list(heights)
    return min(heights), sum(heights) / len(heights), max(heights)


def new_trees(size, places, rng):
    leaves = looks.leaves("#8DA644", "Young leaves")
    crowns = [looks.crown(f"New crown {k}", leaves, 50 + k, size["leaves"]) for k in range(3)]
    made = [looks.tree("New tree", x, y, size["height"], size["crown"], rng.choice(crowns), rng) for x, y in places]
    record.given("new trees", len(places), "plans.json", built=lambda: len(made), unit="")
    record.given("a new tree: height", size["height"], "plans.json", built=lambda: measure.box(made[0])[5], tolerance=0.02 * size["height"])
    record.given("new trees: mean width of the crowns", size["crown"], "plans.json", built=lambda: sum(sum(measure.size(one)[:2]) / 2 for one in made) / len(made), tolerance=0.03 * size["crown"])


def sails(size, places, at, n=12):
    """Cloth between four masts: two corners high, two low, the sides drawn in by 9%."""
    cloth, steel = kit.material.plastic("#F2EBDD", roughness=0.9, name="Cloth"), kit.material.metal("steel", roughness=0.4, name="Mast")
    half, middle, swing = size["side"] / 2, (size["low"] + size["high"]) / 2, (size["high"] - size["low"]) / 2
    for u, v in places:
        points = []
        for s in np.linspace(-1, 1, n + 1):
            for t in np.linspace(-1, 1, n + 1):
                points.append((*at(u + half * s * (1 - 0.09 * (1 - t * t)), v + half * t * (1 - 0.09 * (1 - s * s))), middle + swing * s * t))
        corner = np.arange(n * (n + 1)).reshape(n, n + 1)[:, :-1].ravel()
        sail = looks.mesh("Sail", points, np.stack([corner, corner + 1, corner + n + 2, corner + n + 1], 1), cloth)
        sail.data.shade_smooth()
        for s, t in ((-1, -1), (-1, 1), (1, -1), (1, 1)):
            kit.material.assign(kit.stage.cylinder((*at(u + 1.02 * half * s, v + 1.02 * half * t), 2.5), 0.07, 5.0, bevel=0, sides=16, name="Mast"), steel)
    record.given("a sail: lowest and highest point", [size["low"], size["high"]], "plans.json", built=lambda: measure.box(sail)[4:])
    record.given("a sail: from corner to corner", size["side"], "plans.json", built=lambda: math.dist(sail.data.vertices[0].co[:2], sail.data.vertices[n].co[:2]))


def crowd(at, rng):
    """For the scale, 1.70 m tall. Not counted in the shade."""
    coats = [kit.material.plastic(color, roughness=0.8, name="Coat") for color in ("#3D4A5C", "#B5533C", "#E3DDD0", "#6C7F73", "#C79A3B")]
    shape = [(0.02, 0), (0.13, 0.02), (0.17, 0.75), (0.22, 1.15), (0.2, 1.38), (0.07, 1.46), (0.11, 1.56), (0.09, 1.68), (0.01, 1.7)]
    places = [(rng.uniform(-27, 32), rng.uniform(-25, 40)) for _ in range(70)]
    free = [(u, v) for u, v in places if math.hypot(u, v) > 11.5 and min(math.dist((u, v), eye) for eye in ((29, 33), (-8, -24))) > 7]
    people = [looks.turned("Person", shape, *at(u, v), rng.choice(coats), 20) for u, v in free]
    for one in people:
        one.data.shade_smooth()
    return people


def camera(name, place, target, lens):
    obj = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    obj.location, obj.data.lens, obj.data.clip_end = place, lens, 3000
    obj.rotation_euler = (Vector(target) - Vector(place)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(obj)
    return obj
