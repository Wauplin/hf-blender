"""`hf blender bake`: the job in a real Blender (`pip install bpy`), the launcher against a bucket made of a folder."""

import importlib.util
import json
import shutil
from types import SimpleNamespace

import pytest

from hf_blender import bake as launcher
from hf_blender.render import RenderError
from hf_blender.spec import Shot, UserError

FALLING = """
import bpy

def bake(ctx):
    from hf_blender.kit import bake
    bpy.ops.rigidbody.world_add()
    ctx.scene.rigidbody_world.point_cache.frame_end = ctx.frame_end
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 5))
    bpy.ops.rigidbody.object_add(type="ACTIVE")
    poses = bake.record_objects([bpy.context.object], ctx.frame_start, ctx.frame_end)
    print("fell", round(float(poses[0, 0, 2] - poses[-1, 0, 2]), 1))
    bake.save_objects(ctx.out / "cube.npz", poses)
"""


@pytest.fixture
def blender(tmp_path, monkeypatch):
    pytest.importorskip("bpy")
    from hf_blender.remote import bake_host

    monkeypatch.setattr(bake_host, "LOCAL", tmp_path / "local")
    return bake_host


class Bucket:
    """The part of Store that a bake uses, in a folder. `job(folder)` plays the CPU job."""

    bucket = "me/projects"

    def __init__(self, root, job):
        self.root, self.job, self.started = root, job, 0
        self.api = SimpleNamespace(
            run_job=self.run_job,
            inspect_job=lambda job_id: SimpleNamespace(
                id="1", status=SimpleNamespace(stage="COMPLETED", message=None), started_at=None
            ),
            list_jobs_hardware=lambda: [],
            fetch_job_logs=lambda job_id, tail: ["Killed"],
        )

    def run_job(self, command, volumes, labels, **options):
        self.started += 1
        assert labels["hf-blender"] == "1" and options["timeout"]
        self.job(self.root / volumes[0].path / command[-1].split(" -- ")[1].removeprefix("/project/"))
        return SimpleNamespace(id="1", url="https://job")

    def upload(self, files):
        for path, source in files.items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source if isinstance(source, bytes) else source.read_bytes())

    def write_json(self, path, data):
        self.upload({path: json.dumps(data).encode()})

    def read_json(self, path):
        return json.loads((self.root / path).read_text()) if (self.root / path).exists() else None

    def download(self, folder, target):
        shutil.copytree(self.root / folder, target, dirs_exist_ok=True)

    def url(self, path):
        return f"hf://buckets/{self.bucket}/{path}"


def fake_job(folder):
    (folder / "out").mkdir(exist_ok=True)
    (folder / "out/cube.npz").write_bytes(b"123")
    (folder / "bake.json").write_text(json.dumps({"ok": True, "files": {"cube.npz": 3}, "log": ["hello"]}))


@pytest.fixture
def scene(tmp_path):
    path = tmp_path / "scenes/falling_sim.py"
    path.parent.mkdir()
    path.write_text(FALLING)
    return path


def test_a_bake_is_paid_once(tmp_path, scene):
    bucket = Bucket(tmp_path / "bucket", fake_job)
    first = launcher.bake(Shot(scene, frames=(1, 20)), "p", store=bucket)
    assert (scene.parent / "bakes/falling-sim/cube.npz").read_bytes() == b"123"
    assert not first.reused and first.log == ["hello"]
    # the result is an asset: it keeps its place next to the scene, so that ctx.root / "bakes/..." works in the jobs
    assert "bakes/falling-sim/cube.npz" in Shot(scene, assets=[first.out]).files()
    assert launcher.bake(Shot(scene, frames=(1, 20)), "p", store=bucket).reused and bucket.started == 1
    launcher.bake(Shot(scene, frames=(1, 21)), "p", store=bucket)
    assert bucket.started == 2


def test_errors_are_readable(tmp_path, scene):
    def broken(folder):
        (folder / "bake.json").write_text(json.dumps({"ok": False, "error": "NameError: cloth"}))

    with pytest.raises(RenderError, match="NameError: cloth"):
        launcher.bake(Shot(scene), "p", store=Bucket(tmp_path / "a", broken))
    with pytest.raises(RenderError, match="Killed"):  # out of memory: nothing was written
        launcher.bake(Shot(scene), "p", store=Bucket(tmp_path / "b", lambda folder: None))
    scene.write_text("def build(ctx): pass")
    with pytest.raises(UserError, match="no bake"):
        launcher.bake(Shot(scene), "p", store=Bucket(tmp_path / "c", fake_job))


def job_folder(tmp_path, shot):
    folder = tmp_path / "bake"
    (folder / "src").mkdir(parents=True)
    shutil.copy(shot.source, folder / "src")
    (folder / "shot.json").write_text(json.dumps(shot.remote(launcher.Settings(fps=30))))
    return folder


def test_script_in_blender(tmp_path, blender, scene):
    folder = job_folder(tmp_path, Shot(scene, frames=(1, 20)))
    assert blender.main(folder) == 0
    result = json.loads((folder / "bake.json").read_text())
    assert result["ok"] and "cube.npz" in result["files"] and result["log"] == ["fell 2.0"]
    assert (folder / "out/cube.npz").exists()


def test_blend_keeps_its_physics_inside(tmp_path, blender):
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.rigidbody.world_add()
    bpy.ops.mesh.primitive_cube_add(location=(0, 0, 5))
    bpy.ops.rigidbody.object_add(type="ACTIVE")
    path = tmp_path / "drop.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(path))
    folder = job_folder(tmp_path, Shot(path, frames=(1, 20)))
    assert blender.main(folder) == 0

    def height(file):
        bpy.ops.wm.open_mainfile(filepath=str(file))
        bpy.context.scene.frame_set(20)  # like a worker: straight to its frame
        cube = bpy.data.objects["Cube"].evaluated_get(bpy.context.evaluated_depsgraph_get())
        return cube.matrix_world.translation.z

    assert height(path) == pytest.approx(5)  # without a bake the cube has not fallen, and nothing says so
    assert height(folder / "out/drop.blend") < 4


@pytest.mark.skipif(not importlib.util.find_spec("bpy"), reason="needs bpy")
def test_play_back_in_any_order(tmp_path):
    import bpy
    import numpy as np

    from hf_blender import kit

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ball = kit.stage.sphere(detail=2)
    ball.modifiers.clear()
    rest = np.empty(len(ball.data.vertices) * 3, np.float32)
    ball.data.attributes["position"].data.foreach_get("vector", rest)
    rest = rest.reshape(-1, 3)
    period = 20
    samples = np.array([rest + [np.sin(2 * np.pi * k / period), 0, 0] for k in range(4 * period)], np.float32)
    samples[33:40] += 1  # a moment that does not repeat: the seam has to avoid it
    loop, gap = kit.bake.close_loop(samples, period, 5, settle=0)
    assert gap < 1e-5
    samples[33:40] -= 1
    kit.bake.save_mesh(tmp_path / "a.pc2", loop, loop=True)
    kit.bake.play_mesh(ball, tmp_path / "a.pc2", first=101)

    def x(frame, subframe=0.0):
        bpy.context.scene.frame_set(frame, subframe=subframe)
        mesh = ball.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        return mesh.vertices[0].co.x - rest[0][0]

    # in phase with the recording, whatever the order, and right half a frame outside of the loop as well
    for frame in (117, 101, 109):
        assert x(frame) == pytest.approx(np.sin(2 * np.pi * (frame - 101) / period), abs=1e-3)
    assert x(100, 0.5) == pytest.approx(np.sin(2 * np.pi * -0.5 / period), abs=0.01)
    assert x(120, 0.5) == pytest.approx(x(100, 0.5), abs=1e-4)


@pytest.mark.skipif(not importlib.util.find_spec("bpy"), reason="needs bpy")
def test_objects_do_not_spin_the_long_way(tmp_path):
    import bpy
    import numpy as np

    from hf_blender import kit

    bpy.ops.wm.read_factory_settings(use_empty=True)
    cube = kit.stage.box()
    poses = np.zeros((2, 1, 7), np.float32)
    poses[0, 0, 3], poses[1, 0, 3] = 1, -1  # the same rotation, written in two ways
    kit.bake.save_objects(tmp_path / "a.npz", poses)
    kit.bake.play_objects([cube], tmp_path / "a.npz", first=1)
    bpy.context.scene.frame_set(1, subframe=0.5)
    assert abs(cube.rotation_quaternion.w) == pytest.approx(1)
