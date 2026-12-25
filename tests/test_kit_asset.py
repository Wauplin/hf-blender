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
    from hf_blender.kit import asset

    model = asset.load(bar, height=1.0)
    asset.hop(model, [(101, (0, 0)), (125, (1, 0)), (149, (2, 0))])
    assert abs(_points(model, 101)[:, 2].min()) < 0.01
    assert _points(model, 113)[:, 2].min() > 0.05
    landed = _points(model, 160)
    assert abs(landed[:, 2].min()) < 0.01
    assert abs((landed[:, 0].min() + landed[:, 0].max()) / 2 - 2) < 0.05


def test_a_model_without_a_skeleton_swims_the_same_way_twice(bar):
    from hf_blender.kit import asset

    seen = []
    for _ in range(2):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.scene.frame_start, bpy.context.scene.frame_end = 101, 200
        model = asset.load(bar, height=1.0)
        asset.rig(model, "long")
        asset.swim(model, 101, 200)
        seen.append(_points(model, 140))
        moved = np.linalg.norm(_points(model, 101 + 45) - _points(model, 101 + 56), axis=1).max()
        assert moved > 0.02
    assert np.array_equal(*seen)


def test_a_thing_sings_with_its_whole_body(bar):
    """The words of a film, (text, first frame, last frame), and those of captions, in seconds."""
    from hf_blender.kit import asset

    model = asset.load(bar, height=1.0)
    assert asset.sing(model, [("hello", 110, 116), ("wooorld", 125, 150)]) == 150
    tall = [model.scale[model.frame(f), 2] for f in (103, 112, 140)]
    assert (
        abs(tall[0] - 1) < 0.02 and tall[1] < 0.95 and tall[2] > 1.05
    )  # squashed on the word, stretched on the long note
    seconds = [{"text": "hello", "start": 0.5, "end": 0.8}]
    assert asset.sing(model, {"words": seconds}, start=101) == 101 + round(0.8 * bpy.context.scene.render.fps)


def test_the_mouth_is_a_wish_and_lies_on_the_face(bar):
    from hf_blender.kit import asset

    model = asset.load(bar, height=1.0, at=(-0.7, 0.9, 0))
    count = len(bpy.data.objects)
    asset.sing(model, [("hello", 106, 120)])
    assert len(bpy.data.objects) == count
    lips = asset.mouth(model, [("hello", 106, 120)], at=(0, 0.6))
    bpy.context.scene.frame_set(101)
    place = lips.matrix_world.translation
    assert abs(place.x + 0.7) < 0.1 and abs(place.y - _points(model, 101)[:, 1].min()) < 0.15
    assert max(_scale(lips, f) for f in range(106, 121)) > 4 * _scale(lips, 101)


def _scale(obj, frame):
    bpy.context.scene.frame_set(frame)
    return obj.scale.y


def test_a_file_without_a_skeleton_stands_on_the_floor_at_the_size_asked(bar):
    from hf_blender.kit import asset

    model = asset.load(bar, height=0.4, at=(1, 2))
    points = _points(model, 120)
    assert abs(points[:, 2].min()) < 1e-3 and abs(points[:, 2].max() - 0.4) < 1e-3
    assert abs(points[:, 0].mean() - 1) < 1e-2 and abs(points[:, 1].mean() - 2) < 1e-2
    assert np.allclose(points, asset.places(model))


def test_the_file_says_where_its_front_is(bar, tmp_path):
    from hf_blender.kit import asset
    from hf_blender.recipes.motion.glbfile import Glb

    glb = Glb(bar)
    glb.json["nodes"][0]["extras"] = {"front": 90}
    glb.save(tmp_path / "turned.glb")
    wide = [np.ptp(_points(asset.load(p, height=1.0), 101), axis=0) for p in (bar, tmp_path / "turned.glb")]
    assert np.allclose(wide[0][[1, 0]], wide[1][[0, 1]], atol=1e-3)


def test_a_clip_whose_joints_travel_is_played(bar, tmp_path):
    """The files made from a video: joints without a hierarchy, which move by their place."""
    from hf_blender.kit import asset

    model = asset.load(bar, height=1.0)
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
    model = asset.load(path, height=1.0)
    clip = next(iter(model.clips))
    asset.play(model, [(101, clip)])
    tops = [_points(model, f)[:, 2].max() for f in range(101, 122)]
    assert max(tops) - min(tops) > 0.2
