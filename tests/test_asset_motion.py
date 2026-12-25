"""Motion of generated models, inside a real Blender (`pip install bpy`), without rendering. Skipped elsewhere."""

import numpy as np
import pytest

bpy = pytest.importorskip("bpy")


@pytest.fixture
def bar(tmp_path):
    """A long box that looks along +Z of its file, as a GLB without a skeleton."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 101, 200
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=4, y_subdivisions=30)
    bpy.context.object.scale = (0.1, 1, 1)
    bpy.ops.object.modifier_add(type="SOLIDIFY")
    bpy.context.object.modifiers[0].thickness = 0.3
    path = tmp_path / "bar.glb"
    bpy.ops.export_scene.gltf(filepath=str(path), export_apply=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 101, 200
    return path


def _points(model, frame):
    bpy.context.scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    seen = [o.evaluated_get(graph) for o in model.meshes]
    return np.array([o.matrix_world @ v.co for o in seen for v in o.data.vertices])


def test_a_hop_leaves_the_floor_and_lands_where_asked(bar):
    from hf_blender.kit import asset_motion

    model = asset_motion.load(bar, height=1.0)
    asset_motion.hop(model, [(101, (0, 0)), (125, (1, 0)), (149, (2, 0))])
    assert abs(_points(model, 101)[:, 2].min()) < 0.01
    assert _points(model, 113)[:, 2].min() > 0.05
    landed = _points(model, 160)
    assert abs(landed[:, 2].min()) < 0.01
    assert abs((landed[:, 0].min() + landed[:, 0].max()) / 2 - 2) < 0.05


def test_a_model_without_a_skeleton_swims_the_same_way_twice(bar):
    from hf_blender.kit import asset_motion

    seen = []
    for _ in range(2):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.frame_start, bpy.context.scene.frame_end = 101, 200
        model = asset_motion.load(bar, height=1.0)
        asset_motion.rig(model, "long")
        asset_motion.swim(model, 101, 200)
        seen.append(_points(model, 140))
        moved = np.linalg.norm(_points(model, 101 + 45) - _points(model, 101 + 56), axis=1).max()
        assert moved > 0.02
    assert np.array_equal(*seen)


def test_the_mouth_lies_on_the_face_wherever_the_model_stands(bar):
    from hf_blender.kit import asset_motion

    model = asset_motion.load(bar, height=1.0, at=(-0.7, 0.9, 0))
    asset_motion.groove(model, beats=range(103, 200, 12))
    lips = asset_motion.sing(model, [(0.2, 0.8, "hello")], start=101, mouth=(0, 0.6))
    bpy.context.scene.frame_set(101)
    front = _points(model, 101)[:, 1].min()
    place = lips.matrix_world.translation
    assert abs(place.x + 0.7) < 0.1 and abs(place.y - front) < 0.1
    bpy.context.scene.frame_set(101 + round(0.35 * bpy.context.scene.render.fps))
    assert lips.scale.y > 0.02


def test_a_clip_whose_joints_travel_is_played(bar, tmp_path):
    """The files made from a video: joints without a hierarchy, which move by their place."""
    from hf_blender.kit import asset_motion

    model = asset_motion.load(bar, height=1.0)
    bpy.ops.object.armature_add(location=(0, 0, 0))
    rig = bpy.context.object
    bpy.ops.object.mode_set(mode="EDIT")
    child = rig.data.edit_bones.new("j0")
    child.head, child.tail, child.parent = (0, 0, 0.5), (0, 0, 0.8), rig.data.edit_bones[0]
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh = model.meshes[0]
    mesh.parent = rig
    mesh.vertex_groups.new(name="j0").add(range(len(mesh.data.vertices)), 1.0, "REPLACE")
    mesh.modifiers.new("Armature", "ARMATURE").object = rig
    bone = rig.pose.bones["j0"]
    for frame, up in ((101, 0.0), (111, 0.5), (121, 0.0)):
        bone.location = (0, up, 0)
        bone.keyframe_insert("location", frame=frame)
    path = tmp_path / "travels.glb"
    for obj in (rig, mesh):
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(path), use_selection=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 101, 200
    model = asset_motion.load(path, height=1.0)
    clip = next(iter(model.clips))
    asset_motion.play(model, [(101, clip)])
    tops = [_points(model, f)[:, 2].max() for f in range(101, 122)]
    assert max(tops) - min(tops) > 0.2
