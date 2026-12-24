import pytest

bpy = pytest.importorskip("bpy")

from hf_blender.remote import view  # noqa: E402


@pytest.fixture
def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.object.camera_add(location=(0, 0, 0), rotation=(1.5708, 0, 0))
    scene = bpy.context.scene
    scene.camera = bpy.context.object
    return scene


def test_a_camera_inside_of_an_object(scene):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1)
    [warning] = view.hidden(scene, [1, 2, 3])
    assert "'Sphere' at frame 1" in warning
    bpy.context.object.location.y = 5
    assert view.hidden(scene, [1, 2, 3]) == []


def test_the_camera_enters_later(scene):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=(0, 0, 0))
    scene.camera.location.y = -5
    scene.camera.keyframe_insert("location", frame=1)
    scene.camera.location.y = 0
    scene.camera.keyframe_insert("location", frame=20)
    assert "frame 20" in view.hidden(scene, list(range(1, 21)))[0] and scene.frame_current == 1


def test_a_room_is_fine(scene):
    bpy.ops.mesh.primitive_cube_add(size=20)
    bpy.ops.mesh.primitive_monkey_add(location=(0, 4, 0))
    assert view.hidden(scene, [1]) == []
