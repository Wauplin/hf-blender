"""When does the driver see the child who waits at the crossing, behind a parked van? Five versions of the same invented street.

    hf scene image crossing.py --assets street.json check.py looks.py --vary version=today,law,ten,built,both --camera Driver,Corner --size 1200x900
    hf scene draft crossing.py --vary version=today,law,built --params '{"drive": 1}' --frames 1-101      # the driver comes closer at 30 km/h

All sizes are in street.json. The scene counts what is seen from the eye of the driver; check.py finds the same distances without Blender.
A clear and dry day, the windows of parked cars count as closed, the child does not move. It is no road safety study.
"""

import bpy
import check
import looks
from mathutils import Vector

from hf_scene import kit
from hf_scene.kit import measure, record, solid

STREET, EYE, CHILD = check.STREET, check.EYE, check.CHILD
FAR = STREET["parking width"] + STREET["lanes"] * STREET["lane width"]  # y of the other kerb


def build(ctx):
    version, look = STREET["versions"][ctx.params.get("version", "today")], looks.make()
    record.question("When does the driver see the child who waits behind a parked van?")
    record.version(version["name"])
    record.note(f"An invented street. To stop before the crossing: {check.needed(30):.1f} m at 30 km/h, {check.needed(50):.1f} m at 50, on a dry road.")

    ground(version, look)
    looks.houses(-STREET["pavement width"], -1, look, ctx.rng)
    looks.houses(FAR + 2.6, 1, look, ctx.rng)
    looks.ends(look, ctx.rng)
    row = [looks.vehicle(kind, check.VEHICLES[kind], nose, middle, look, n) for n, (kind, nose, middle) in enumerate(check.parked(version))]
    child = looks.child(CHILD["x"], check.child_y(version), STREET["kerb height"], CHILD["height"], look)
    dimensions(version, row, child)
    if ctx.params.get("drive"):
        drive(ctx, child)
    else:
        questions(version, child)

    def camera(name, place, target, lens):
        obj = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        obj.location, obj.data.lens, obj.data.clip_end = place, lens, 400
        obj.rotation_euler = (Vector(target) - Vector(place)).to_track_quat("-Z", "Y").to_euler()
        ctx.scene.collection.objects.link(obj)
        return obj

    waits = Vector((CHILD["x"], check.child_y(version), 0.7))
    eye = (-check.needed(30), EYE["y"], EYE["height"])  # where one must brake at 30 km/h
    ctx.scene.camera = ctx.scene.camera or camera("Driver", eye, waits + Vector((0, 0.7, 0)), 60)
    camera("Corner", (9.5, 9.6, 5.2), (-4.5, 1.2, 0.6), 30)
    camera("Above", (-14, 3, 40), (-14, 3, 0), 50).data.type = "ORTHO"
    bpy.data.cameras["Above"].ortho_scale = 38  # metres across the picture
    kit.light.sky(elevation=42, rotation=-150, strength=0.075)
    ctx.scene.view_settings.look, ctx.scene.view_settings.exposure = "AgX - Medium High Contrast", -0.35


def ground(version, look, start=-80.0, end=78.0):
    wide, high, long, free = STREET["parking width"], STREET["kerb height"], STREET["crossing length"], version["free"]
    solid.box("Road", (start, end, -0.2, FAR + 0.2, -0.2, 0), look["asphalt"])
    near = [(start, -STREET["pavement width"]), (end, -STREET["pavement width"]), (end, 0)]
    if version["wider pavement"]:  # it comes out to the lane, over the free metres and the crossing
        near += [(long + 2.2, 0), (long + 1, wide), (1 - free, wide), (0.2 - free, 0)]
    solid.slab("Pavement", [*near, (start, 0)], -0.2, high, look["pavement"], bevel=0.02)
    solid.slab("Far pavement", [(start, FAR), (end, FAR), (end, FAR + 2.6), (start, FAR + 2.6)], -0.2, high, look["pavement"], bevel=0.02)
    edge = wide if version["wider pavement"] else 0
    bands = [(0, long, edge + 0.25 + 1.1 * n, edge + 0.75 + 1.1 * n, 0, 0.006) for n in range(int((FAR - edge) / 1.1))]
    dashes = [(x, x + 1.5, wide + 2.94, wide + 3.06, 0, 0.005) for x in range(int(start), int(end), 5) if not -4 < x < long + 1]
    bays = [(x - 1, x, wide - 0.1, wide, 0, 0.005) for x in range(-70, int(-free), 2)] + [(-free, 0.1 - free, 0.05, wide, 0, 0.005)]
    looks.boxes("Paint on the road", bands + dashes + bays, look["white"])
    studs = [(0.06 + 0.12 * i, 0.1 + 0.12 * i, edge - 0.55 - 0.12 * j, edge - 0.51 - 0.12 * j, high, high + 0.008) for i in range(int(long / 0.12)) for j in range(3)]
    looks.boxes("Studs that a cane finds", studs, look["white"])


def dimensions(version, row, child):
    """What the answers depend on, measured again."""
    van, shape, source = row[0], check.VEHICLES["van"], "street.json"
    pavement, across = bpy.data.objects["Pavement"], STREET["parking width"] * version["wider pavement"]
    record.given("free before the crossing", version["free"], source, built=lambda: -measure.box(van)[1])
    record.given("the van: length, width, top", [5.4, shape["width"], 2.5], source, built=lambda: (*measure.size(van)[:2], measure.box(van)[5]), tolerance=0.02)
    record.given("from kerb to kerb at the crossing", FAR - across, source, built=lambda: measure.box(bpy.data.objects["Far pavement"])[2] - measure.box(pavement)[3], tolerance=0.02)
    record.given("height of the child, on the pavement", CHILD["height"], source, built=lambda: measure.box(child)[5] - measure.box(pavement)[5], tolerance=0.02)
    coat = child[0]
    record.given("place of the child: x, y", [CHILD["x"], check.child_y(version)], source, built=lambda: [sum(measure.box(coat)[i : i + 2]) / 2 for i in (0, 2)], tolerance=0.02)
    record.assumed("eye of the driver, height", EYE["height"], "a usual car")
    record.assumed("eye of the driver, from the parking lane", EYE["y"] - STREET["parking width"], "a car in the middle of its lane")
    record.assumed("to stop: 1 s to react, then a braking of", check.STREET["stopping"]["braking"], "a dry road", unit="m/s2")


def questions(version, child):
    from_the_eye = lambda _, distance: measure.seen(child, (-distance, EYE["y"], EYE["height"]))  # noqa: E731
    enough, limit = round(check.needed(30), 1), 0.5
    record.answer("half of the child is seen from", lambda: check.half_seen(version, from_the_eye), at_least=enough, check=check.half_seen(version), tolerance=0.4)
    record.answer(f"of the child is seen where one must brake at 30 km/h ({enough:.1f} m)", lambda: 100 * from_the_eye(version, enough), unit="%",
                  at_least=100 * limit, check=100 * check.seen(version, enough), tolerance=5)


def drive(ctx, child, start=40.0, end=5.0):
    """The driver comes closer at 30 km/h; the camera turns 10 degrees to the right, the child stays in the picture."""
    eye = bpy.data.objects.new("Drive", bpy.data.cameras.new("Drive"))
    ctx.scene.collection.objects.link(eye)
    eye.data.lens, eye.data.clip_end = 34, 400
    eye.rotation_euler = Vector((1, -0.176, -0.008)).to_track_quat("-Z", "Y").to_euler()
    for frame in range(ctx.frame_start, ctx.frame_end + 1):
        x = -start + 30 / 3.6 * (frame - ctx.frame_start) / ctx.fps
        eye.location = (min(x, -end), EYE["y"], EYE["height"])
        eye.keyframe_insert("location", frame=frame)
    ctx.scene.camera = eye
    record.answer("to the crossing", lambda: -eye.matrix_world.translation.x, live=True)
    record.answer("of the child seen", lambda: 100 * measure.seen(child, eye.matrix_world.translation), unit="%", live=True)
