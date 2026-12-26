"""Framing and cut-outs of finished pictures, in Blender's own Python."""

import pytest

bpy = pytest.importorskip("bpy")

from hf_scene.remote import picture  # noqa: E402


@pytest.fixture
def scene():
    """A ball on a floor, in front of a wall."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    for name, add, options in (
        ("Floor", bpy.ops.mesh.primitive_plane_add, {"size": 60}),
        ("Wall", bpy.ops.mesh.primitive_plane_add, {"size": 60, "location": (0, 8, 0), "rotation": (1.5708, 0, 0)}),
        ("Ball", bpy.ops.mesh.primitive_uv_sphere_add, {"radius": 1, "location": (0, 0, 1)}),
    ):
        add(**options)
        bpy.context.object.name = name
    bpy.ops.object.light_add(type="AREA", location=(0, -9, 1.2))  # in front of the lens: no backdrop
    bpy.ops.object.camera_add(location=(0, -10, 1.5), rotation=(1.5208, 0, 0))
    scene.camera = bpy.context.object
    bpy.context.view_layer.update()
    return scene


def half_square(camera, width, height) -> float:
    """What half of the short side sees at one metre."""
    return picture.short_half(camera.sensor_fit, camera.sensor_width, camera.sensor_height, width, height) / camera.lens


@pytest.mark.parametrize("fit", ["AUTO", "HORIZONTAL", "VERTICAL"])
def test_the_middle_stays_the_same_in_every_shape(scene, fit):
    camera = scene.camera.data
    camera.sensor_fit, camera.shift_x = fit, 0.1
    before, seen = (1920, 1080), half_square(camera, 1920, 1080)
    for size in ((1080, 1080), (1080, 1920), (3508, 4961)):
        picture.keep_middle(camera, before, size)
        assert half_square(camera, *size) == pytest.approx(seen, rel=1e-4)
        before = size


def test_a_cut_out_finds_floor_and_wall(scene):
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    made = picture.cut_out(scene, "shadow")
    assert made["mode"] == "shadow" and sorted(made["removed"]) == ["Floor", "Wall"]
    assert scene.objects["Floor"].is_shadow_catcher and not scene.objects["Ball"].is_shadow_catcher
    assert picture.cut_out(scene, "clean")["mode"] == "of the scene"  # it has shadow catchers now


def test_clean_hides_the_backdrop_but_keeps_its_light(scene):
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    assert picture.cut_out(scene, "clean")["mode"] == "clean"
    floor = scene.objects["Floor"]
    assert not floor.visible_camera and not floor.hide_render and scene.objects["Ball"].visible_camera


def test_prepare_says_what_the_price_needs(scene):
    asked = {"draft": {"short_side": 720, "samples": 64}}
    scene.render.resolution_x, scene.render.resolution_y, scene.cycles.samples = 3840, 2160, 256
    own = picture.own_settings(scene, {"width": 3840})
    assert own["samples"] == 256 and "width" not in own and own["engine"] == "cycles"
    said = picture.prepare(scene, asked, (3840, 2160), 5)
    assert said["cameras"] == ["Camera"] and scene.frame_current == 5
    assert picture.size_of(scene) == (1280, 720) and scene.cycles.samples == 64
    assert scene.render.image_settings.color_mode == "RGB"


def test_a_scale_that_a_script_chose_is_kept_and_another_one_is_said(scene):
    camera = scene.camera
    camera.data.type, camera.data.ortho_scale = "ORTHO", 3.6
    assert picture.reframe(camera, "perspective", (3840, 2160), (1000, 1000)) == {} and camera.data.ortho_scale == pytest.approx(3.6)
    assert picture.reframe(camera, True, (3840, 2160), (1000, 1000)) == {"rescaled": [3.6, 2.025]}
    camera.data.type, camera.data.lens = "PERSP", 50
    before = camera.data.sensor_width
    assert picture.reframe(camera, "perspective", (1920, 1080), (1080, 1080)) == {}
    assert camera.data.sensor_width == pytest.approx(before * 9 / 16)
