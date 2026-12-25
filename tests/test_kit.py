"""The kit inside a real Blender (`pip install bpy`), without rendering. Skipped elsewhere."""

import importlib.util
import sys
from pathlib import Path

import pytest

bpy = pytest.importorskip("bpy")

KIT = Path(__file__).parent.parent / "src/hf_blender/kit"


@pytest.fixture(autouse=True)
def empty_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 101, 200


ALONE = [p for p in KIT.glob("*.py") if p.stem != "__init__" and "asset" not in p.stem]  # kit.asset has several files


@pytest.mark.parametrize("path", ALONE, ids=lambda p: p.stem)
def test_each_module_works_alone(path):
    loader = importlib.util.spec_from_file_location(f"alone_{path.stem}", path)
    module = importlib.util.module_from_spec(loader)
    before = set(sys.modules)
    loader.loader.exec_module(module)
    assert not [name for name in set(sys.modules) - before if name.startswith("hf_blender")]


def _speeds(rig, step=0.5):
    places = [rig.pose(101 + i * step)[0] for i in range(-40, 240)]
    return [(b - a).length for a, b in zip(places, places[1:])]


def test_camera_moves_have_no_jerk_and_run_through_the_ends():
    from hf_blender import kit

    moves = {
        "orbit": lambda r: r.orbit(6, -40, 50).push_in(0.3),
        "ramp": lambda r: r.orbit(6, -40, 50).speed([(0, 3), (0.5, 0.3), (1, 3)]),
        "path": lambda r: r.follow([(0, -8, 2), (4, -5, 3), (6, 0, 2), (3, 5, 4)]),
    }
    for name, move in moves.items():
        speeds = _speeds(move(kit.camera.Rig(target=(0, 0, 1))))
        jumps = [abs(b - a) for a, b in zip(speeds, speeds[1:])]
        assert max(jumps) < 0.05 * max(speeds), name
        assert min(speeds) > 0, name


def test_animate_and_reveal_write_slotted_actions():
    from hf_blender import kit

    ball = kit.stage.sphere()
    kit.easing.animate(ball, "location", {101: (0, 0, 0), 111: (0, 0, 2)})
    kit.reveal.grow([ball], start=101, length=10)
    scene = bpy.context.scene
    scene.frame_set(101)
    assert ball.scale.x < 0.01
    scene.frame_set(120)
    assert ball.location.z == pytest.approx(2) and ball.scale.x == pytest.approx(1)


def test_letters_follow_the_spacing_of_the_word():
    from hf_blender import kit

    letters = kit.text.letters("AVA")
    bpy.context.view_layer.update()
    edges = [[(o.matrix_world @ __import__("mathutils").Vector(c)).x for c in o.bound_box] for o in letters]
    assert max(edges[-1]) - min(edges[0]) == pytest.approx(kit.text.width("AVA"), rel=0.02)


def test_a_camera_from_matrices():
    from mathutils import Matrix, Vector

    from hf_blender import kit

    def pose(frame):
        turn = Matrix.Rotation(frame / 10, 4, "Z") @ Matrix.Rotation(1.2, 4, "X")
        return Matrix.Translation((frame / 10, 0, 2)) @ turn

    scene = bpy.context.scene
    flights = {
        "function": kit.camera.from_matrices(pose, lens=lambda frame: frame / 2, focus=4),
        "list": kit.camera.from_matrices([[list(row) for row in pose(frame)] for frame in range(101, 201)]),
    }
    for name, camera in flights.items():
        for frame in (101, 137, 200) + ((90,) if name == "function" else ()):
            scene.frame_set(frame)
            assert (camera.matrix_world.translation - pose(frame).translation).length < 1e-4, name
            forward = Vector((0, 0, -1))
            assert (camera.matrix_world.to_3x3() @ forward - pose(frame).to_3x3() @ forward).length < 1e-3, name
    scene.frame_set(140)
    assert scene.camera == flights["list"] and flights["function"].data.lens == pytest.approx(70)
    assert flights["function"].data.dof.use_dof
