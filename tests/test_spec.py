import hashlib
import json
import re
from datetime import datetime

import pytest

from hf_blender import jobs, spec
from hf_blender.layout import frame_name, new_run_id, parse_frame_name, slugify
from hf_blender.render import trim_fleet
from hf_blender.spec import RenderJob, Settings, Shot, UserError, kit_modules, parse_duration, parse_fleet, parse_frames

SCENE = "def build(ctx):\n    pass\n"


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "scene.py").write_text(SCENE)
    (tmp_path / "scene.blend").write_bytes(b"BLENDER")
    (tmp_path / "textures" / "wood").mkdir(parents=True)
    (tmp_path / "textures" / "wood" / "oak.png").write_bytes(b"oak")
    (tmp_path / "textures" / ".hidden").write_bytes(b"x")
    return tmp_path


def test_key_changes_with_what_changes_pixels(folder):
    base = Settings(samples=64)
    key = Shot(folder / "scene.py", frames=(1, 10)).key(base)
    assert key == Shot(folder / "scene.py", frames=(1, 10)).key(base)
    assert key.startswith("scene-") and len(key) == len("scene-") + 8
    others = {
        Shot(folder / "scene.py", frames=(1, 10)).key(Settings(samples=65)),
        Shot(folder / "scene.py", frames=(1, 11)).key(base),
        Shot(folder / "scene.py", frames=(1, 10), params={"a": 1}).key(base),
        Shot(folder / "scene.py", frames=(1, 10), assets=[folder / "textures"]).key(base),
        Shot(folder / "scene.py", frames=(1, 10), camera="Top").key(base),
    }
    (folder / "scene.py").write_text(SCENE + "CHANGED = 1\n")
    others.add(Shot(folder / "scene.py", frames=(1, 10)).key(base))
    assert key not in others and len(others) == 6


def test_key_ignores_what_does_not(folder):
    full = Shot(folder / "scene.py", frames=(1, 10)).key(Settings())
    assert full == Shot(folder / "scene.py", frames=(1, 10), only=[3]).key(Settings())  # stills share frames
    blend = Shot(folder / "scene.blend", frames=(1, 10)).key(Settings())
    assert blend == Shot(folder / "scene.blend", frames=(1, 20)).key(Settings())  # a longer range reuses frames


def test_key_ignores_comments_docstrings_and_formatting(folder):
    scene, helper = folder / "scene.py", folder / "helper.py"

    def key(code: str, helped: str = "SIZE = 2") -> str:
        scene.write_text(code)
        helper.write_text(helped)
        spec._file_hash.cache_clear()  # it knows a file by its time and size: here both can stay the same
        return Shot(scene, frames=(1, 10), assets=[helper]).key(Settings())

    code = 'import helper\n\ndef build(ctx):\n    label = "a # b"\n    size = (1, 2.0)\n    return f"{size}"\n'
    same = """# the first scene
    \"\"\"A docstring that mentions kit.light\"\"\"
import helper  # and kit.scatter
def build( ctx ):
    'Another docstring.'
    label = 'a # b'
    size = (
        1, 2.0,
    )

    return f'{size}'
""".replace('    """A', '"""A')
    assert key(code) == key(same) == key(code, "# the size\nSIZE  =  2\n")
    changes = [("2.0", "2"), ("a # b", "a  # b"), ("return ", "return not "), ("size}", "size!r}")]
    keys = {key(code.replace(before, after)) for before, after in changes} | {key(code, "SIZE = 3")}
    assert len(keys) == 5 and key(code) not in keys
    reads_its_docstring = '"""a"""\ndef build(ctx):\n    ctx.title(__doc__)\n'
    assert key(reads_its_docstring) != key(reads_its_docstring.replace('"a"', '"b"'))


def test_assets_keep_their_place(folder, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "sky.hdr"
    elsewhere.write_bytes(b"sky")
    files = Shot(folder / "scene.blend", assets=[folder / "textures", elsewhere]).files()
    assert sorted(files) == ["assets/sky.hdr", "scene.blend", "textures/wood/oak.png"]


def test_validation_messages(folder):
    def problem(**changes):
        with pytest.raises(UserError) as error:
            RenderJob(**{"project": "p", "shots": [Shot(folder / "scene.py")], **changes}).validate()
        return str(error.value)

    assert "does not exist" in problem(shots=[Shot(folder / "nope.py")])
    assert ".blend or a .py" in problem(shots=[Shot(folder / "scene.gltf")])
    assert "empty" in problem(shots=[Shot(folder / "scene.py", frames=(5, 1))])
    assert "outside" in problem(shots=[Shot(folder / "scene.py", frames=(1, 5), only=[9])])
    assert "unique" in problem(shots=[Shot(folder / "scene.py"), Shot(folder / "scene.blend")])
    assert "at most 99" in problem(fleet=[("l4x1", 120)])
    assert "engine" in problem(settings=Settings(engine="arnold"))
    (folder / "bad.py").write_text("def build(:\n")
    assert "not valid Python" in problem(shots=[Shot(folder / "bad.py")])


def test_parsing():
    assert parse_frames("1-240") == (1, 240) and parse_frames("7") == (7, 7)
    assert parse_fleet("l4x1", 8) == [("l4x1", 8)]
    assert parse_fleet("l4x1:6,t4-small:4", None) == [("l4x1", 6), ("t4-small", 4)]
    for bad in (("l4x1:6", 4), ("l4x1:x", None)):
        with pytest.raises(UserError):
            parse_fleet(*bad)


def test_durations():
    texts = {"90s": 90, "5m": 300, "1m30s": 90, "1h": 3600, "2": 120, "1h05m": 3900, "0.5m": 30}
    assert {text: parse_duration(text) for text in texts} == texts
    for bad in ("", "soon", "5x"):
        with pytest.raises(UserError):
            parse_duration(bad)


def test_trim_fleet():
    assert trim_fleet([("l4x1", 4)], None) == [("l4x1", 4)]
    assert trim_fleet([("l4x1", 4), ("t4-small", 4)], 5) == [("l4x1", 4), ("t4-small", 1)]
    assert trim_fleet([("l4x1", 4), ("t4-small", 4)], 3) == [("l4x1", 3)]
    assert trim_fleet([("l4x1", 4)], 0) == [("cpu-upgrade", 1)]


def test_layout():
    assert slugify("My Scene_v2.blend") == "my-scene-v2-blend" and slugify("??") == "untitled"
    assert new_run_id("First try", datetime(2027, 1, 31, 9, 15)).startswith("20270131-0915-first-try-")
    assert parse_frame_name("p/frames/" + frame_name(12)) == 12
    assert parse_frame_name("p/shot.json") is None


def test_kit_modules_in_use():
    assert kit_modules("rig.bake()  # no light here") == set()
    assert kit_modules("kit = ctx.kit\nkit.light.studio()\nrig.bake()") == {"light"}
    assert kit_modules("from hf_blender.kit import (camera,\n  light as l)") == {"camera", "light"}
    assert kit_modules("color = ctx.kit.rgb('#fff')") == {"material"}
    hidden = kit_modules(
        "k = ctx.kit\nk.light.studio()"
    )  # behind a name: all of them, but those that films from before cannot use
    assert {"camera", "text"} <= hidden and "asset" not in hidden
    assert "asset" in kit_modules("k = ctx.kit\nk.asset.load(ctx.asset('lamp'))")
    assert kit_modules("lamp = kit.asset.load(ctx.asset('lamp'))") == {"asset"}


def test_a_kit_module_counts_with_the_files_it_is_made_of():
    assert spec.with_parts({"light", "camera"}) == {"light", "camera"}
    parts = {path.stem for path in (spec.PACKAGE / "kit").glob("_asset_*.py")}
    assert len(parts) > 3 and spec.with_parts({"asset"}) == {"asset", *parts}


def surroundings() -> str:
    """Hash of the code that sets how every scene is rendered."""
    names = {"Context", "run_script", "apply_settings", "prepare_output", "select_device", "render"}
    tree = spec.python_tree(spec.PACKAGE / "remote" / "blender_host.py")
    code = [spec._plain(node) for node in tree.body if getattr(node, "name", "") in names]
    return hashlib.sha256(json.dumps([code, spec.PY_DEFAULTS.explicit()]).encode()).hexdigest()[:12]


def test_what_surrounds_the_scenes_did_not_change_silently():
    """Failed? If finished frames would now look different, give spec.ENVIRONMENT a new name. Then write the new hash."""
    assert (spec.ENVIRONMENT, surroundings()) == ("blender-5.2.6", "a2428088a634")
    dockerfile = spec.PACKAGE.parent.parent / "runtime" / "image" / "Dockerfile"
    assert f"BLENDER_VERSION={spec.ENVIRONMENT.split('-')[1]}" in dockerfile.read_text()


def test_the_default_image_is_pinned_and_keeps_finished_frames(folder, monkeypatch):
    """Frames are found again by ENVIRONMENT, not by the address of our image: moving it to another registry renders nothing again."""
    version, digest = re.fullmatch(
        r"cr\.hf\.co/[a-z0-9/-]+:([\d.]+)-\d+@sha256:([0-9a-f]{64})", jobs.DEFAULT_IMAGE
    ).groups()
    assert digest and spec.ENVIRONMENT == f"blender-{version}"
    monkeypatch.setattr(jobs, "IMAGE", jobs.DEFAULT_IMAGE)
    here = Shot(folder / "scene.py").remote(Settings())
    assert here["environment"] == "blender-5.2.6"
    monkeypatch.setattr(jobs, "DEFAULT_IMAGE", "registry.example/moved:1")
    monkeypatch.setattr(jobs, "IMAGE", "registry.example/moved:1")
    assert Shot(folder / "scene.py").remote(Settings())["key"] == here["key"]


def test_another_environment_makes_other_frames(folder, monkeypatch):
    shot = Shot(folder / "scene.py")
    before = shot.remote(Settings())
    monkeypatch.setattr(spec, "ENVIRONMENT", "blender-5.3.0")
    after = shot.remote(Settings())
    assert before["key"] != after["key"] and after["environment"] == "blender-5.3.0"
    monkeypatch.undo()
    monkeypatch.setattr("hf_blender.jobs.IMAGE", "me/blender:latest")
    assert shot.remote(Settings())["key"] not in (before["key"], after["key"])
