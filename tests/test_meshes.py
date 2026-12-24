"""Warning about motion blur on meshes that are new in each frame, in a real Blender (`pip install bpy`)."""

import pytest

bpy = pytest.importorskip("bpy")
from hf_blender.remote import meshes  # noqa: E402

FRAMES = list(range(1, 21))


@pytest.fixture
def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine, scene.render.use_motion_blur = "CYCLES", True
    yield scene
    bpy.app.handlers.frame_change_pre.clear()


def growing(name: str, modifier: str | None):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3)
    thing = bpy.context.object
    thing.name = name
    if modifier:
        remesh = thing.modifiers.new("m", modifier)
        remesh.mode, remesh.voxel_size = "VOXEL", 0.2
    for frame in (1, 20):
        thing.scale = [frame / 10] * 3
        thing.data.vertices[0].co.z = frame / 5
        thing.data.vertices[0].keyframe_insert("co", frame=frame)
        thing.keyframe_insert("scale", frame=frame)
    return thing


def test_only_new_points_with_motion_blur_are_reported(scene):
    growing("solid", None)
    assert meshes.remeshed(scene, FRAMES) == []
    liquid = growing("liquid", "REMESH")
    [warning] = meshes.remeshed(scene, FRAMES)
    assert "each frame: liquid." in warning and scene.frame_current == 1
    liquid.cycles.use_deform_motion = False
    assert meshes.remeshed(scene, FRAMES) == []
    liquid.cycles.use_deform_motion = True
    scene.render.use_motion_blur = False
    assert meshes.remeshed(scene, FRAMES) == []


def test_a_mesh_replaced_by_a_handler(scene):
    thing = growing("splash", None)

    def replace(scene, *_):
        thing.data.clear_geometry()
        thing.data.from_pydata([(i, 0, 0) for i in range(scene.frame_current)], [], [])

    bpy.app.handlers.frame_change_pre.append(replace)
    assert "splash" in meshes.remeshed(scene, FRAMES)[0]
