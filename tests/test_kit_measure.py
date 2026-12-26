"""Measures, the record, plain solids and the sun inside a real Blender (`python tests/in_blender.py`). Skipped elsewhere."""

import math

import pytest

bpy = pytest.importorskip("bpy")

from hf_scene.kit import measure, record, solid, sunlight  # noqa: E402


@pytest.fixture(autouse=True)
def empty_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    record.clear()


def room(width=2.2, depth=2.4):
    return solid.box("Floor", (0, width, 0, depth, -0.1, 0))


# ---- solids


def test_a_box_has_the_sides_of_the_plan_and_flat_faces():
    box = solid.box("Wall", (1, 3, -1, 0, 0.5, 2))
    assert measure.box(box) == pytest.approx((1, 3, -1, 0, 0.5, 2))
    assert measure.size(box) == pytest.approx((2, 1, 1.5))
    assert not any(face.use_smooth for face in box.data.polygons)
    soft = solid.box("Seat", (1, 3, -1, 0, 0.5, 2), bevel=0.05)
    assert measure.size(soft) == pytest.approx((2, 1, 1.5))  # a bevel takes nothing away
    with pytest.raises(ValueError, match="x from, x to"):
        solid.box("Wrong", (3, 1, 0, 1, 0, 1))


@pytest.mark.parametrize("turn", [1, -1])
def test_a_slab_with_a_hole_looks_outwards(turn):
    import bmesh

    slab = solid.slab("Yard", [(0, 0), (4, 0), (4, 4), (0, 4)][::turn], 0, 0.5, holes=[[(1, 1), (2, 1), (2, 2), (1, 2)]])
    mesh = bmesh.new()
    mesh.from_mesh(slab.data)
    assert mesh.calc_volume(signed=True) == pytest.approx((16 - 1) * 0.5)
    assert all(len(edge.link_faces) == 2 for edge in mesh.edges)
    mesh.free()


# ---- in a plan


def test_free_circle_between_a_wall_and_things():
    room()
    assert measure.free_circle((0, 2.2, 0, 2.4)).radius == pytest.approx(1.1, abs=0.001)
    bath = solid.box("Bath", (0, 0.7, 0, 2.4, 0, 0.56))
    found = measure.free_circle((0, 2.2, 0, 2.4))
    assert found.radius == pytest.approx(0.75, abs=0.001) and found.x == pytest.approx(1.45, abs=0.002)
    assert measure.free_circle((0, 2.2, 0, 2.4), ignore=[bath]).radius == pytest.approx(1.1, abs=0.001)
    solid.box("Shelf", (1.5, 2.2, 0, 2.4, 1.2, 1.3))  # above the band: no matter
    assert measure.free_circle((0, 2.2, 0, 2.4), 0.02, 1.0).radius == pytest.approx(0.75, abs=0.001)
    assert measure.free_circle((0, 2.2, 0, 2.4), 0.02, 1.25).radius == pytest.approx(0.4, abs=0.001)


def test_free_circle_in_a_corner_worked_out_by_hand():
    room(2, 2)
    solid.box("Post", (0, 1, 0, 1, 0, 1))  # the largest circle touches two walls and the corner of the post at (1, 1)
    r = math.sqrt(2) / (1 + math.sqrt(2))
    assert measure.free_circle((0, 2, 0, 2)).radius == pytest.approx(r, abs=0.001)


def test_distance_and_clearance():
    one, other = solid.box("A", (0, 1, 0, 1, 0, 1)), solid.box("B", (2, 3, 3, 4, 0, 1))
    assert measure.distance(one, other) == pytest.approx(math.hypot(1, 2), abs=1e-4)
    assert measure.distance(one, solid.box("C", (0.5, 3, 0.5, 3, 0, 1))) == 0
    assert measure.clearance((1, 1, 0, 1, 0, 1), "+x", ignore=[bpy.data.objects["C"]]) == math.inf
    solid.box("D", (1.8, 2, 0.9, 1.5, 0, 0.1))
    assert measure.clearance((1, 1, 0, 1, 0, 1), "+x", ignore=[bpy.data.objects["C"]]) == pytest.approx(0.8, abs=1e-3)


def test_a_modifier_counts_and_a_hidden_thing_does_not():
    box = solid.box("A", (0, 1, 0, 1, 0, 1))
    more = box.modifiers.new("Array", "ARRAY")
    more.count = 3
    assert measure.size(box) == pytest.approx((3, 1, 1))
    room(4, 1)
    box.hide_render = True
    assert measure.free_circle((0, 4, 0, 1)).radius == pytest.approx(0.5, abs=0.001)


# ---- from an eye


def test_half_of_a_thing_is_seen_and_both_ways_agree():
    child = solid.box("Child", (-0.5, 0.5, 10, 10.2, 0, 1))
    assert measure.seen(child, (0, 0, 0.5)) == 1
    van = solid.box("Van", (-3, 0, 9.98, 9.99, 0, 3))
    assert measure.seen(child, (0, 0, 0.5)) == pytest.approx(0.5, abs=0.01)
    assert measure.seen_by_lines(child, (0, 0, 0.5)) == pytest.approx(0.5, abs=0.03)
    assert measure.seen(child, (0, 0, 0.5), ignore=[van]) == 1


def test_a_camera_sees_only_its_picture():
    child = solid.box("Child", (-0.5, 0.5, 10, 10.2, 0, 1))
    data = bpy.data.cameras.new("Eye")
    camera = bpy.data.objects.new("Eye", data)
    bpy.context.scene.collection.objects.link(camera)
    camera.location, camera.rotation_euler = (0, 0, 0.5), (math.radians(90), 0, 0)
    assert measure.seen(child, camera) == 1
    camera.rotation_euler = (math.radians(90), 0, math.radians(180))
    assert measure.seen(child, camera) == 0
    camera.rotation_euler = (math.radians(90), 0, 0)
    data.type, data.ortho_scale = "ORTHO", 4
    camera.location = (2, 0, 0.5)  # its frame begins at x = 0
    assert measure.seen(child, camera) == pytest.approx(0.5, abs=0.01)


# ---- the sun


def test_a_wall_throws_the_shadow_that_trigonometry_says():
    solid.box("Ground", (-20, 20, -20, 20, -1, 0))
    solid.box("Wall", (-20, 20, 0, 0.001, 0, 2))
    lamp = sunlight.sun(48.85, 2.35, "2026-07-21 15:00", "Europe/Paris")
    azimuth, height = sunlight.position(48.85, 2.35, "2026-07-21 15:00", "Europe/Paris")
    way = sunlight.direction(lamp)
    assert math.degrees(math.asin(way.z)) == pytest.approx(height, abs=1e-3)
    assert math.degrees(math.atan2(way.x, way.y)) % 360 == pytest.approx(azimuth, abs=1e-3)
    reach = 2 / math.tan(math.radians(height)) * -math.cos(math.radians(azimuth))  # northwards, for a sun in the south
    ground = measure.points([(-5, 0.002), (5, 0.002), (5, 4), (-5, 4)], 0.05)
    assert measure.shade(ground, lamp) == pytest.approx(reach / 4, abs=0.02)


def test_north_turns_the_sun_and_the_record_agrees():
    lamp = sunlight.sun(48.85, 2.35, "2026-07-21 15:00", "Europe/Paris", north=30)
    way, (azimuth, _) = sunlight.direction(lamp), sunlight.position(48.85, 2.35, "2026-07-21 15:00", "Europe/Paris")
    assert math.degrees(math.atan2(way.x, way.y)) % 360 == pytest.approx(azimuth + 30, abs=1e-3)
    assert record.read()["given"][0]["off"] < 0.01
    lamp.rotation_quaternion = (1, 0, 0, 0)  # somebody turns it by hand
    with pytest.raises(record.Mismatch, match="azimuth, height"):
        record.read()


def test_a_day_of_sun():
    scene = bpy.context.scene
    lamp = sunlight.sun(48.85, 2.35, "2026-07-21 08:00", "Europe/Paris", until="2026-07-21 20:00", frames=(1, 145))
    found = record.read([1, 85, 145])
    assert found["answers"][0]["live"] == {"1": "21 July 08:00", "85": "21 July 15:00", "145": "21 July 20:00"}
    scene.frame_set(85)
    height = sunlight.position(48.85, 2.35, "2026-07-21 15:00", "Europe/Paris")[1]
    assert math.degrees(math.asin(sunlight.direction(lamp).z)) == pytest.approx(height, abs=1e-3)
    assert measure.shade([(0, 0, 0)], lamp) == 0
    with pytest.raises(ValueError, match="over which frames"):
        sunlight.sun(48.85, 2.35, "2026-07-21 08:00", "Europe/Paris", until="2026-07-21 20:00")


# ---- the record


def test_what_was_built_is_measured_and_a_copy_is_refused():
    bath = solid.box("Bath", (0, 0.7, 0.7, 2.4, 0, 0.56))
    record.given("bath", [0, 0.7, 0.7, 2.4, 0, 0.56], "plans.json", built=bath)
    record.given("street", 12, "a map")
    record.assumed("eyes", 1.15, "usual height")
    record.answer("room", lambda: 2.2 - measure.box(bath)[1], at_least=1.6, check=1.5, tolerance=0.01)
    found = record.read()
    assert found["given"][0]["built"] == pytest.approx([0, 0.7, 0.7, 2.4, 0, 0.56]) and found["given"][0]["off"] < 1e-4
    assert found["given"][1]["built"] is None
    assert found["answers"][0]["value"] == pytest.approx(1.5) and found["answers"][0]["reached"] is False
    with pytest.raises(TypeError):
        record.given("copy", 0.7, "plans.json", built=0.7)
    with pytest.raises(TypeError, match="give a function"):
        record.answer("copy", 1.11)


def test_a_wish_can_be_an_assumption_by_name():
    record.assumed("room to pass", 0.9, "usual", plus_minus=0.1)
    record.given("rule", 1.5, "a decree")
    record.answer("beside", lambda: 0.95, at_least="room to pass", plus_minus=0.2)
    record.answer("circle", lambda: 1.6, at_least="rule")
    record.answer("plain", lambda: 1.6, at_least=1.5)
    beside, circle, plain = record.read()["answers"]
    assert beside["at_least"] == 0.9 and beside["wanted"] == "assumed" and beside["plus_minus"] == 0.2 and beside["reached"]
    assert circle["at_least"] == 1.5 and "wanted" not in circle
    assert set(plain) == {"name", "unit", "value", "at_least", "at_most", "reached"}  # as before
    record.answer("lost", lambda: 1.0, at_least="no such name")
    with pytest.raises(ValueError, match="no such name"):
        record.read()


def test_a_difference_is_said_loudly():
    bath = solid.box("Bath", (0, 0.75, 0.7, 2.4, 0, 0.56))
    record.given("bath", [0, 0.7, 0.7, 2.4, 0, 0.56], "plans.json", built=bath)
    record.answer("room", lambda: 1.45, check=1.5, tolerance=0.01)
    with pytest.raises(record.Mismatch) as error:
        record.read()
    assert "bath: given" in str(error.value) and "0.05 m apart" in str(error.value) and "room: the scene says" in str(error.value)


def test_the_check_of_an_answer_that_changes():
    scene = bpy.context.scene
    record.answer("frame", lambda: scene.frame_current, unit="", live=True, check={3: 3}, tolerance=0)
    assert record.read([1, 2, 3])["answers"][0]["check"] == {3: 3}
    assert "check" not in record.read([1, 2])["answers"][0]  # nobody went there
    record.clear()
    record.answer("frame", lambda: scene.frame_current, unit="", live=True, check={3: 4}, tolerance=0.5)
    with pytest.raises(record.Mismatch, match="at frame 3: the scene says 3"):
        record.read([1, 2, 3])
    with pytest.raises(TypeError, match="frame: number"):
        record.answer("other", lambda: 1, live=True, check=4, tolerance=1)
