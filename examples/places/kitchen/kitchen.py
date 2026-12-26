"""A kitchen of 2.60 x 3.10 m: an L, or two lines that face each other? Can two people pass, and can the oven open with somebody behind?

hf scene image kitchen.py --assets plan.json check.py people.py --vary version=L,facing --camera Door,Above --size 1600x1200 --draft
"""

import sys
from pathlib import Path

import bpy
from mathutils import Vector

from hf_scene import kit
from hf_scene.kit import measure, record, solid

sys.path.insert(0, str(Path(__file__).parent))
import check  # noqa: E402
import people  # noqa: E402

PLAN = check.PLAN
CUT = 2.2  # height of the cut of the view from above
WALL = 0.1


def build(ctx):
    name = ctx.params.get("version", "L")
    version = PLAN["versions"][name]
    record.question("Can we pass each other, and open the oven with somebody behind?")
    record.version(version["name"])
    record.note("An invented kitchen. Not for construction: water, power and extraction are not shown.")

    walls = shell()
    units, others, leaf = furnish(version)
    given(walls, units, others)
    size = {what: row[0] for what, row in PLAN["assumed"].items() if what != "about"}
    edge, middle = PLAN["units"][1] + size["open oven door"], sum(PLAN["oven"]) / 2
    two = [
        *people.bends(edge, middle, "#2F5D73"),
        *people.stands(edge + size["somebody who bends to the oven"], middle + 0.05, "#C2703D"),
    ]
    questions(name, size, leaf, two)
    lights()
    cameras(ctx.scene)


def given(walls, units, others):
    wide, long, _ = PLAN["room"]
    side = {name: measure.box(wall) for name, wall in walls.items()}
    record.given("room, inside: width and length", [wide, long], "plan.json",
                 built=lambda: (side["east"][0] - side["west"][1], side["north"][2] - side["south"][3]))  # fmt: skip
    record.given("depth of the units", 0.60, "plan.json", built=lambda: measure.size(units)[0])
    record.given("depth of the other units", 0.60, "plan.json", built=lambda: min(measure.size(others)[:2]))
    for name, (value, plus_minus, why) in list(PLAN["assumed"].items())[1:]:
        record.assumed(name, value, why, plus_minus=plus_minus)
    for name, (value, why) in PLAN["wanted"].items():
        record.assumed(name, value, why)


def questions(name, size, leaf, two):
    """Flat faces that move from the units to the first thing on their way. The two people are there for the eye, and left out."""
    doubt = {what: row[1] for what, row in PLAN["assumed"].items() if what != "about"}
    edge, (y1, y2) = PLAN["units"][1], PLAN["oven"]
    bends, stands, works = "somebody who bends to the oven", "somebody who stands", "somebody who works at the units"
    record.assumed("both behind the oven door", size[bends] + size[stands], "one bends, one stands")
    free = lambda: measure.clearance((edge, edge, y1 + 0.02, y2 - 0.02, 0.3, 0.85), "+x", ignore=[*two, leaf])  # noqa: E731
    behind = lambda: measure.clearance((edge + size["open oven door"],) * 2 + (y1 + 0.02, y2 - 0.02, 0.1, 0.85), "+x", ignore=two)  # noqa: E731
    record.answer("free in front of the units", free, at_least="two cooks", check=check.across(name), tolerance=0.01)
    record.answer("to pass behind somebody who works there", lambda: free() - size[works], at_least="one person who passes",
                  plus_minus=doubt[works], check=check.behind_the_cook(name), tolerance=0.01)  # fmt: skip
    record.answer("behind the open oven door", behind, at_least="both behind the oven door",
                  plus_minus=doubt["open oven door"] + doubt[bends] + doubt[stands], check=check.across(name, oven_open=True), tolerance=0.01)  # fmt: skip


def shell():
    """Four walls and a ceiling, a door in the south, a window in the north."""
    wide, long, high = PLAN["room"]
    paint = kit.material.plastic("#ECE8DF", roughness=0.8, name="Paint")
    solid.box("Floor", (-WALL, wide + WALL, -1.5, long + WALL, -0.1, 0), kit.material.concrete("#C9C4BA", name="Floor"))
    solid.box("Ceiling", (-WALL, wide + WALL, -WALL, long + WALL, high, high + WALL), paint)
    left, right, top = PLAN["door"]
    south = [solid.box("South", (*sides[:2], -WALL, 0, *sides[2:]), paint) for sides in ((0, left, 0, high), (right, wide, 0, high), (left, right, top, high))]
    for part in south:
        part.visible_camera = False  # we look through it
    x1, x2, low, up = PLAN["window"]
    north = [solid.box("North", (*sides[:2], long, long + WALL, *sides[2:]), paint) for sides in ((0, wide, 0, low), (0, wide, up, high), (0, x1, low, up), (x2, wide, low, up))]
    solid.box("Pane", (x1, x2, long + 0.07, long + 0.08, low, up), kit.material.glow("#EAF3FF", 3.0))
    white, centre = kit.material.plastic("#FFFFFF", name="Frame"), (x1 + x2) / 2
    for a, b in ((x1, x1 + 0.04), (centre - 0.025, centre + 0.025), (x2 - 0.04, x2)):
        solid.box("Frame", (a, b, long + 0.03, long + 0.07, low, up), white)
    return {
        "west": solid.box("West", (-WALL, 0, -WALL, long + WALL, 0, high), paint),
        "east": solid.box("East", (wide, wide + WALL, -WALL, long + WALL, 0, high), paint),
        "south": south,
        "north": north,
    }


def furnish(version):
    """Returns the units with the oven, the other units, and the open door of the oven."""
    steel, black = kit.material.metal("steel", roughness=0.3, name="Steel"), kit.material.plastic("#1C1E20", roughness=0.2, name="Black")
    front = kit.material.plastic("#6F8A7B", roughness=0.45, name="Fronts")
    units = row_of_units("Units", PLAN["units"], "x", front, gap=PLAN["oven"])
    across = version["other units"]
    others = row_of_units("Other units", across, "y" if across[1] - across[0] > across[3] - across[2] else "x", front, turned=True)
    solid.box("Fridge", PLAN["fridge"], kit.material.metal("steel", roughness=0.5, name="Fridge"), bevel=0.01)
    solid.box("Handle", (0.60, 0.62, 0.52, 0.54, 0.9, 1.5), steel)

    edge, y1, y2 = PLAN["units"][1], PLAN["oven"][0] + 0.005, PLAN["oven"][1] - 0.005
    reach = PLAN["assumed"]["open oven door"][0]
    enamel = kit.material.plastic("#2B2D31", roughness=0.6, name="Enamel")
    sides = {"back": (0.02, 0.10, y1, y2, 0.10, 0.86), "left": (0.10, edge - 0.02, y1, y1 + 0.05, 0.10, 0.86), "right": (0.10, edge - 0.02, y2 - 0.05, y2, 0.10, 0.86)}
    sides |= {"floor": (0.10, edge - 0.02, y1, y2, 0.10, 0.27), "roof": (0.10, edge - 0.02, y1, y2, 0.71, 0.86)}
    for side, box in sides.items():
        solid.box(f"Oven {side}", box, enamel)
    for k in range(12):  # the rack
        y = y1 + 0.07 + k * (y2 - y1 - 0.14) / 11
        solid.box(f"Rack {k}", (0.12, edge - 0.03, y - 0.002, y + 0.002, 0.46, 0.464), steel)
    solid.box("Oven panel", (edge - 0.02, edge, y1, y2, 0.74, 0.86), steel)
    solid.box("Oven drawer", (edge - 0.02, edge, y1, y2, 0.10, 0.24), front)
    solid.box("Lamp of the oven", (0.10, 0.11, y2 - 0.16, y2 - 0.10, 0.62, 0.68), kit.material.glow("#FFB46A", 12))
    leaf = solid.box("Oven door", (edge, edge + reach, y1, y2, 0.24, 0.27), black, bevel=0.003)
    solid.box("Hob", (0.06, 0.54, y1 + 0.02, y2 - 0.02, 0.90, 0.906), black)
    a, b, c, d = version["sink"]
    solid.box("Sink", (a, b, c, d, 0.90, 0.904), steel)
    solid.box("Bowl", (a + 0.03, b - 0.03, c + 0.03, d - 0.03, 0.904, 0.906), black)
    return units, others, leaf


def row_of_units(name, sides, depth, front, turned=False, gap=None):
    """Units of 60 cm: plinth, body, a front with 4 mm between two of them, worktop. `depth`: the axis across them. `turned`: they open to the lower side."""
    oak, dark = kit.material.wood("#B98A5A", scale=0.6, axis="Y", name="Oak"), kit.material.plastic("#33403A", roughness=0.8, name="Carcass")
    x1, x2, y1, y2, _, top = sides
    (near, far), (start, end) = ((x1, x2), (y1, y2)) if depth == "x" else ((y1, y2), (x1, x2))

    def box(what, back, face, a, b, low, high, material):
        """`back` and `face`: metres behind the fronts."""
        across = (near + face, near + back) if turned else (far - back, far - face)
        return solid.box(f"{name}: {what}", (*across, a, b, low, high) if depth == "x" else (a, b, *across, low, high), material)

    made = [box("worktop", far - near, 0, start, end, top - 0.04, top, oak), box("plinth", far - near, 0.05, start, end, 0, 0.1, dark)]
    for k in range(round((end - start) / 0.6 + 0.4)):
        a, b = start + 0.6 * k, min(start + 0.6 * (k + 1), end)
        if gap and a < gap[1] - 0.01 and b > gap[0] + 0.01:
            continue
        made += [box("body", far - near, 0.02, a, b, 0.1, top - 0.04, dark), box("front", 0.02, 0, a + 0.002, b - 0.002, 0.1, top - 0.045, front)]
    return made


def lights():
    wide, long, high = PLAN["room"]
    kit.light.background("#F3F6FA", 0.5)
    day = kit.light.area("Day", (wide / 2, long - 0.05, 1.6), (wide / 2, 0.5, 0.6), 45, 1.2, 1.0, "#E9F1FF")
    lamp = kit.light.area("Lamp", (wide / 2, 1.4, high - 0.03), (wide / 2, 1.4, 0), 45, 0.9, 1.6, "#FFF3E4")
    day.visible_camera = lamp.visible_camera = lamp.visible_glossy = False


def cameras(scene):
    wide, long, _ = PLAN["room"]
    middle = wide / 2
    above = camera("Above", (middle, long / 2, 8), (middle, long / 2, 0), 50)
    above.data.type, above.data.ortho_scale, above.data.clip_start = "ORTHO", 4.6, 8 - CUT  # 4.6 m across the picture
    above.rotation_euler = (0, 0, 0)
    scene.camera = camera("Door", (middle, -0.75, 1.6), (middle, long, 0.75), 20)
    scene.view_settings.look = "AgX - Medium High Contrast"


def camera(name, place, target, lens):
    seen = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    bpy.context.scene.collection.objects.link(seen)
    seen.location, seen.data.lens = place, lens
    seen.rotation_euler = (Vector(target) - Vector(place)).to_track_quat("-Z", "Y").to_euler()
    return seen
