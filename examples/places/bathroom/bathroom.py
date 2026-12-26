"""Can a wheelchair turn in this bathroom, and do you see your face in the mirror? Three plans of the same invented room.

    hf scene image bathroom.py --assets plans.json check.py things.py --vary layout=today,swap,open --camera Entrance,Above,Seated --size 1600x1200

All sizes are in plans.json. The scene measures its own finished meshes; check.py finds the same numbers from the plan alone.
Not a proof of conformity, and no advice of an occupational therapist.
"""

import itertools

import bpy
import check
import things
from mathutils import Vector

from hf_scene import kit
from hf_scene.kit import measure, record, solid


def build(ctx):
    plan, wanted = check.PLANS["layouts"][ctx.params.get("layout", "today")], check.PLANS["wanted"]
    record.question("Can a wheelchair turn here, and do you see your face?")
    record.version(plan["name"])
    record.note("An invented bathroom, measured in the scene. Not a proof of conformity.")

    walls(*check.PLANS["room"], plan["door"])
    made = furnish(plan)
    for name, thing in made.items():
        record.given(name, plan[name], "plans.json", built=thing, tolerance=0.012)

    eye = Vector((plan["mirror"][0] - check.AWAY, (plan["basin"][2] + plan["basin"][3]) / 2, check.EYE))
    you = things.person(eye - Vector((0.045, 0, 0)))  # the camera is just before the face
    record.assumed("eyes of the person", check.EYE, "usual for somebody seated: measure yours")
    record.assumed("from the eyes to the mirror", check.AWAY, "the knees are under the basin")
    questions(plan, wanted, made, you, eye)
    lights()
    cameras(ctx.scene, eye)
    plan_cut([thing for thing in bpy.data.objects if thing.name.split(".")[0].endswith((" wall", " tiles", "Door", " door", "Cabinet"))])


def walls(wide, long, high, door, t=0.10):
    """A window in the north, a door in the south, the hall behind it."""
    paint, tiles = kit.material.plastic("#E9ECEC", roughness=0.8, name="Paint"), things.tiles("Wall tiles", "#EDEFEE", 0.2, "#9FA8AA", upright=True)
    left, right = door
    solid.box("Floor", (-t, wide + t, -1.6, long + t, -0.1, 0), things.tiles("Floor tiles", "#B9BEC0", 0.3, "#8E9496"))
    solid.box("Ceiling", (-t, wide + t, -t, long + t, high, high + t), paint)
    solid.box("West wall", (-t, 0, -t, long + t, 0, high), paint)
    solid.box("East wall", (wide, wide + t, -t, long + t, 0, high), paint)
    solid.box("Hall", (-1.5, wide + 1.5, -2.6, -2.5, 0, high), paint)
    for sides in ((0, left, 0, high), (right, wide, 0, high), (left, right, 2.04, high)):
        south = solid.box("South wall", (*sides[:2], -t, 0, *sides[2:]), paint)
        south.visible_camera = False  # the photographer stands in the hall
    for sides in ((0, wide, 0, 1.45), (0, wide, 2.15, high), (0, 1.25, 1.45, 2.15), (2.0, wide, 1.45, 2.15)):
        solid.box("North wall", (*sides[:2], long, long + t, *sides[2:]), paint)
    solid.box("Window", (1.25, 2.0, long + 0.05, long + 0.055, 1.45, 2.15), kit.material.glow("#EAF3FF", 3.0))
    solid.box("West tiles", (0, 0.008, 0, long, 0, 2.04), tiles)
    solid.box("North tiles", (0, wide, long - 0.008, long, 0, 1.45), tiles)
    solid.box("East tiles", (wide - 0.008, wide, 0, long, 0, 1.20), tiles)


def furnish(plan):
    """The things of the plan, {name: object}, and what they need to look like themselves."""
    white, steel = kit.material.ceramic("#F1EFEA", name="Sanitary"), kit.material.metal("steel", roughness=0.25, name="Tap")
    oak, long = kit.material.wood("#B98A5A", scale=0.6, axis="Y", name="Oak"), check.PLANS["room"][1]
    made = {"toilet": things.toilet(plan["toilet"], white), "basin": things.bowl("Basin", plan["basin"], 0.11, white, 0.03, 0.05)}
    made["mirror"] = solid.box("Mirror", plan["mirror"], kit.material.metal("#FFFFFF", roughness=0.0, name="Silver"))
    x1, x2, y1, y2, z1, z2 = plan["basin"]
    middle = (y1 + y2) / 2
    things.rod("Tap", (x2 - 0.05, middle, z2), (x2 - 0.05, middle, z2 + 0.14), 0.013, steel)
    things.rod("Spout", (x2 - 0.05, middle, z2 + 0.135), (x2 - 0.18, middle, z2 + 0.12), 0.012, steel)
    solid.box("Towel", (2.125, 2.155, 1.25, 1.52, 0.62, 1.11), kit.material.fabric("#9FB7C6", scale=3, name="Towel"), bevel=0.012)
    things.rod("Towel rail", (2.14, 1.22, 1.1), (2.14, 1.55, 1.1), 0.008, steel)
    if "door leaf" in plan:
        made["door leaf"] = solid.box("Door", plan["door leaf"], white, bevel=0.004)
        solid.box("Pedestal", (x1 + 0.2, x2 - 0.03, middle - 0.09, middle + 0.09, 0, z1 + 0.01), white, bevel=0.04)
    else:
        solid.box("Sliding door", (plan["door"][1] + 0.02, plan["door"][1] + 0.95, -0.16, -0.12, 0.01, 2.06), oak, bevel=0.004).visible_camera = False
    if "bath" in plan:
        made["bath"] = things.bowl("Bath", plan["bath"], 0.42, white, 0.055, 0.12)
        things.rod("Bath tap", (0.35, long, 0.75), (0.35, long - 0.14, 0.75), 0.016, steel)
    if "cabinet" in plan:
        made["cabinet"] = solid.box("Cabinet", plan["cabinet"], white, bevel=0.004)
    if "shower" in plan:
        x1, x2, y1, y2, _, top = plan["shower"]
        made["shower"] = things.bowl("Shower tray", plan["shower"], 0.05, white, 0.05, 0.02)
        pane = kit.material.glass("#F4FAF8", name="Pane")
        solid.box("Pane south", (x1, x2, y1, y1 + 0.008, top, 2.0), pane)
        solid.box("Pane east", (x2 - 0.008, x2, y1, y1 + 0.42, top, 2.0), pane)
    if "bath" not in plan:
        things.rod("Shower bar", (0.05, 2.0, 0.9), (0.05, 2.0, 2.0), 0.011, steel)
        things.rod("Shower head", (0.05, 2.0, 1.95), (0.24, 1.95, 1.98), 0.02, steel)
    if "shower" not in plan and "bath" not in plan:
        solid.box("Folded seat", (0.012, 0.05, 1.45, 1.85, 0.48, 0.86), oak, bevel=0.01)
        things.rod("Shower grab bar", (0.06, 1.30, 0.80), (0.06, 1.95, 0.80), 0.016, steel)
        things.rod("Toilet grab bar", (2.13, 1.62, 0.75), (2.13, 2.32, 0.75), 0.016, steel)
        things.curtain("Curtain", 0.92, 1.98, long - 0.02, kit.material.fabric("#E8DCC6", name="Curtain"))
    return made


def questions(plan, wanted, made, you, eye):
    wide, long, _ = check.PLANS["room"]
    circle = measure.free_circle((0, wide, 0, long), 0.02, 1.0, ignore=you)
    color = "#2E9E6B" if 2 * circle.radius >= wanted["circle"] else "#E0482E"
    ring = kit.stage.torus((circle.x, circle.y, 0.008), circle.radius - 0.008, 0.008, name="Largest free circle")
    kit.material.assign(ring, kit.material.glow(color, 1.0, name="Ring"))

    def width():
        """How far the side of the toilet can go west. The curtain can be pushed."""
        left, cloth = plan["toilet"][0] - 0.002, [thing for thing in bpy.data.objects if thing.name == "Curtain"]
        return 0.002 + measure.clearance((left, left, long - 1.29, long - 0.01, 0.03, 0.70), "-x", ignore=[*cloth, *you])

    def lowest():
        """The lowest point of yourself whose light reaches the mirror, then your eyes. Also beside the middle, where the tap hides it."""
        for height, aside in itertools.product(range(0, 2000, 2), (0, 0.1)):
            point = Vector((eye.x, eye.y + aside, height / 1000))
            glass = (point + eye) / 2 + Vector((check.AWAY, 0, 0))
            if all((found := measure.hit(end, glass, ignore=you)) and found[0] == made["mirror"] for end in (point, eye)):
                return point.z

    record.answer("free circle to turn", lambda: 2 * measure.free_circle((0, wide, 0, long), 0.02, 1.0, ignore=you).radius,
                  at_least=wanted["circle"], check=check.free_circle(plan), tolerance=0.05)
    record.answer("beside the toilet", width, at_least=wanted["beside the toilet"], check=check.beside_the_toilet(plan), tolerance=0.06)
    record.answer("lowest point of yourself in the mirror", lowest, check=check.lowest_seen(plan), tolerance=0.01)


def lights():
    kit.light.background("#F3F6FA", 0.35)
    kit.light.area("Day", (1.62, 2.42, 1.8), (1.3, 0.6, 0.4), 26, 0.7, 0.65, "#E4EFFF").visible_camera = False
    lamp = kit.light.area("Ceiling light", (1.1, 1.1, 2.48), (1.1, 1.1, 0), 24, 0.5, 0.5, "#FFF6EA")
    lamp.visible_camera = lamp.visible_glossy = False


CUT = 1.32  # a plan is cut at this height: the camera above draws nothing over it


def plan_cut(solids):
    """What the plan cuts through is grey, with the name of the cabinet: thin plates inside of the walls, that only the camera above sees."""
    grey, light = things.from_above("#4A5056", "Cut"), things.from_above("#C9CDD0", "Cut cabinet")
    for thing in solids:
        x1, x2, y1, y2, low, high = measure.box(thing)
        if low < CUT < high:
            solid.box("Cut", (x1 + 0.001, x2 - 0.001, y1 + 0.001, y2 - 0.001, CUT - 0.02, CUT - 0.01), light if thing.name == "Cabinet" else grey)
        if thing.name == "Door":  # open, with 10 cm of dark behind it
            solid.box("Behind the door", (0.009, x1, y1, y2, CUT - 0.02, CUT - 0.01), light)
        if thing.name == "Cabinet":
            name = kit.text.add("cabinet", size=0.10, depth=0, bevel=0, standing=False, location=((x1 + x2) / 2, (y1 + y2) / 2 - 0.03, CUT - 0.005))
            kit.material.assign(name, grey)


def cameras(scene, eye):
    def camera(name, place, target, lens):
        obj = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        obj.location, obj.data.lens, obj.data.clip_start = place, lens, 0.02
        obj.rotation_euler = (Vector(target) - Vector(place)).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(obj)
        return obj

    scene.camera = camera("Entrance", (0.62, -1.05, 1.35), (1.18, 1.5, 0.86), 18)
    camera("Seated", eye, eye + Vector((1, 0, 0)), 15)
    above = camera("Above", (1.1, 1.2, 6), (1.1, 1.2, 0), 50)
    above.rotation_euler = (0, 0, 0)
    above.data.type, above.data.ortho_scale = "ORTHO", 3.6  # metres across the picture
    above.data.clip_start = 6 - CUT
    scene.view_settings.look, scene.view_settings.exposure = "AgX - Medium High Contrast", 0.1
