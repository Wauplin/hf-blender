"""A camera of the kit without `frames=` moves over the frames that were asked, and only the scenes that this changes get other frames."""

import json

import pytest

from hf_scene.spec import Settings, Shot

RIG = """
from hf_scene import kit

def build(ctx):
    rig = kit.camera.Rig(target=(0, 0, 1){frames})
    rig.dolly((0, -10, 1), (0, -4, 1), ease="linear")
    rig.bake()
"""


def shot(folder, text, name="scene", **options):
    file = folder / f"{name}.py"
    file.write_text(text)
    return Shot(file, **{"frames": (1, 60), **options})


def ranged(made):
    return "remote/frame_range.py" in made.package_code()


@pytest.mark.parametrize(
    "text, asks",
    [
        (RIG.format(frames=""), True),
        (RIG.format(frames=", frames=(ctx.frame_start, ctx.frame_end)"), False),
        (RIG.format(frames=", lens=50.0, frames=(1, 60)"), False),
        ("def build(ctx):\n    last = ctx.scene.frame_end\n", True),
        ("def build(ctx):\n    last = ctx.frame_end\n", False),
        ("from hf_scene import kit\ndef build(ctx):\n    ctx.scene.frame_end = ctx.frame_end\n    kit.camera.Rig().bake()\n", False),
        ("from hf_scene import kit\ndef build(ctx):\n    kit.asset.spin(kit.asset.load('a.glb'))\n", True),
        ("from hf_scene import kit\ndef build(ctx):\n    kit.stage.sphere()\n", False),
    ],
)
def test_only_scripts_that_ask_the_scene_get_other_frames(tmp_path, text, asks):
    assert ranged(shot(tmp_path, text)) == asks
    assert not ranged(shot(tmp_path, text, frames=(1, 1))) and not ranged(shot(tmp_path, text, picture={"defaults": {}}))
    assert not ranged(shot(tmp_path, text, context="hf_scene.film.runtime:film"))  # a film gives the range itself


@pytest.mark.parametrize("frames", ["", ", frames=(1, 60)"])
def test_the_move_ends_with_the_video(tmp_path, frames):
    bpy = pytest.importorskip("bpy")
    from hf_scene.remote import blender_host

    asked = json.loads(json.dumps(shot(tmp_path, RIG.format(frames=frames)).remote(Settings())))

    def end(described):
        blender_host.load(described, tmp_path, allow_cpu=True)
        bpy.context.scene.frame_set(60)
        return bpy.context.scene.camera.matrix_world.translation.y

    assert end(asked) == pytest.approx(-4, abs=0.02)
    if not frames:  # as it was, and as --keep-frames goes on: a quarter of the way
        assert end({**asked, "package": {}}) == pytest.approx(-8.58, abs=0.05)
