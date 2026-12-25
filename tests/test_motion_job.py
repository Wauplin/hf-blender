"""The job that moves assets, without its models and without Blender: what it reads, writes and survives."""

import json
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
from hf_blender.recipes.motion import run  # noqa: E402
from hf_blender.recipes.motion.glbfile import Glb  # noqa: E402


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A folder with one box as model.glb, and a Blender that draws nothing."""

    def fake(command, **options):
        items = json.loads(Path(command[-1]).read_text())
        said = []
        for item in items:
            wheels = any(".rig(" in line and "wheels" in line for line in item["lines"])
            if not wheels:
                Path(item["out"]).write_bytes(b"jpg")
            said.append(
                {
                    "name": item["name"],
                    **({"error": "ValueError: no wheels found"} if wheels else {"warnings": ["it hardly moves"]}),
                }
            )
        return subprocess.CompletedProcess(command, 0, "".join(f"STRIP {json.dumps(s)}\n" for s in said))

    monkeypatch.setattr(run.subprocess, "run", fake)
    return tmp_path


def _box(folder: Path) -> Path:
    glb = object.__new__(Glb)
    glb.json, glb.bin = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}]}, bytearray()
    points = np.array([[x, y, z] for x in (0, 1) for y in (0, 2) for z in (0, 1)], np.float32)
    faces = np.array([[0, 1, 2], [1, 3, 2], [4, 6, 5], [5, 6, 7]], np.uint32)
    place, index = glb.add(points, "<f4", "VEC3"), glb.add(faces.reshape(-1, 1), "<u4", "SCALAR")
    glb.json["meshes"] = [{"primitives": [{"attributes": {"POSITION": place}, "indices": index}]}]
    folder.mkdir(parents=True)
    glb.save(folder / "model.glb")
    return folder


def _ask(project: Path, *requests) -> int:
    (project / "requests.json").write_text(json.dumps(requests))
    return run.main(str(project / "requests.json"))


def test_a_thing_gets_its_lines_and_pictures(project, capsys):
    folder = _box(project / "assets/lamp/takes/1")
    assert _ask(project, {"name": "lamp", "folder": str(folder), "motion": "dances"}) == 0
    said = json.loads((folder / "motion.json").read_text())
    assert (said["file"], said["route"], said["kind"]) == ("model.glb", "code", "object")
    assert said["scene"][1].startswith("kit.asset.groove(lamp, ctx.beats)")
    assert said["warnings"] == ["it hardly moves"]
    assert (folder / "motion.jpg").exists() and not (folder / "rigged.glb").exists()
    assert "[1] 80% renders the strip" in capsys.readouterr().out


def test_one_bad_request_does_not_lose_the_others(project):
    good, empty = _box(project / "assets/lamp/takes/1"), project / "assets/ghost/takes/1"
    empty.mkdir(parents=True)
    asked = [
        {"name": "ghost", "folder": str(empty), "motion": "dances"},
        {"name": "lamp", "folder": str(good), "motion": "hops", "route": None, "kind": None, "takes": None},
    ]
    assert _ask(project, *asked) == 1
    assert "no model.glb" in json.loads((empty / "motion.json").read_text())["error"]
    assert json.loads((good / "motion.json").read_text())["steps"] == ["hop"]


def test_a_vehicle_without_wheels_slides(project):
    folder = _box(project / "assets/sledge/takes/1")
    assert _ask(project, {"name": "sledge", "folder": str(folder), "motion": "drives", "subject": "a train"}) == 0
    said = json.loads((folder / "motion.json").read_text())
    assert not any("rig(" in line for line in said["scene"]) and "slides" in said["warnings"][0]


def test_a_glb_comes_back_as_it_was_written(tmp_path):
    glb = Glb(_box(tmp_path / "box") / "model.glb")
    ((node, _, points, faces, _),) = glb.parts()
    assert node == 0 and points.shape == (8, 3) and faces.shape == (4, 3) and np.ptp(points[:, 1]) == 2
    glb.json["nodes"][0]["extras"] = {"kind": "object", "front": 90}
    glb.save(tmp_path / "again.glb")
    assert Glb(tmp_path / "again.glb").facts() == {"kind": "object", "front": 90}
