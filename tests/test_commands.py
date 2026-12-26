"""The labels of every job, drafts, and the runs that render nothing: `hf scene run` and `hf scene assemble`."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf_scene import command, draft, estimate, hardware, jobs, render
from hf_scene.spec import RenderJob, Settings, Shot, UserError
from hf_scene.store import Store

ROOT = Path(__file__).parent.parent
PRICES = {"cpu-upgrade": 0.0005, "cpu-basic": 0.0002, "t4-small": 0.0067}


# ---- labels


def test_every_job_is_created_by_launch_start():
    """A job without `hf-scene` and `group` is invisible for `stop`, `costs` and the studio. In the package only
    Launch.start creates jobs, and it adds them."""
    creates = {"run_job", "run_uv_job", "create_scheduled_job", "create_scheduled_uv_job"}
    for path in (ROOT / "src").rglob("*.py"):
        tree = ast.parse(path.read_text())
        passed = {
            id(argument)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "start"
            for argument in node.args
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in creates and ast.unparse(node.value).endswith("api"):
                assert id(node) in passed, f"{path}:{node.lineno}: give it to jobs.Launch.start"


def test_scripts_that_create_jobs_name_both_labels():
    for path in [*(ROOT / "runtime").rglob("*.py"), *(ROOT / "benchmarks").rglob("*.py")]:
        source = path.read_text()
        if (".run_job(" in source or ".run_uv_job(" in source) and "**LABELS" not in source:
            assert "hf-scene" in source and "group" in source, path


def test_labels_cannot_be_replaced(monkeypatch):
    monkeypatch.setenv("HF_SCENE_LABELS", "agent=me,group=mine,hf-scene=0,project=x,run=y,role=z")
    labels = jobs.job_labels("film", run="r", role="worker")
    assert labels == {
        "agent": "me",
        "hf-scene": "1",
        "group": "film",
        "project": "film",
        "run": "r",
        "role": "worker",
    }
    assert jobs.job_labels(role="doctor") == {"agent": "me", "hf-scene": "1", "group": "hf-scene", "role": "doctor"}


# ---- a store and a Jobs API that only take notes


@pytest.fixture
def hub(monkeypatch):
    sent, files = [], {}

    def run_job(**options):
        sent.append(options)
        return SimpleNamespace(id=f"job-{len(sent)}", url=f"https://jobs/{len(sent)}")

    store = Store.__new__(Store)
    store.api, store.bucket = SimpleNamespace(run_job=run_job, endpoint="https://hub"), "me/b"
    monkeypatch.setattr(Store, "upload", lambda self, new: files.update(new))
    monkeypatch.setattr(Store, "write_json", lambda self, path, value: files.update({path: value}))
    monkeypatch.setattr(Store, "read_json", lambda self, path: files.get(path))
    monkeypatch.setattr(jobs, "prices", lambda api: PRICES)
    monkeypatch.setattr(command, "check_flavors", lambda *_: None)
    return SimpleNamespace(store=store, sent=sent, files=files)


def test_run_starts_a_command_in_labelled_jobs(hub, tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "farm.py").write_text("print(1)")
    run = command.run_command("My Film", ["python3", "tools/farm.py", "a b"], flavor="t4-small", timeout=600, workers=2,
                              files=[str(tmp_path / "tools")], env={"A": "1", "WORKERS": "99"}, store=hub.store)  # fmt: skip
    assert [job["env"]["WORKER"] for job in hub.sent] == ["0", "1"] and hub.sent[0]["env"]["WORKERS"] == "2"
    first = hub.sent[0]
    assert first["command"][-3:] == ["python3", "tools/farm.py", "a b"] and first["timeout"] == 600
    assert first["labels"].items() >= {"hf-scene": "1", "group": "my-film", "run": run.id, "role": "run"}.items()
    assert f"my-film/runs/{run.id}/source/tools/farm.py" in hub.files
    meta = hub.files[f"my-film/runs/{run.id}/run.json"]
    assert meta["kind"] == "run" and meta["jobs"] == ["job-1", "job-2"]


def test_run_refuses_what_may_cost_too_much(hub):
    with pytest.raises(UserError, match="above --max-usd"):
        command.run_command("p", ["x"], flavor="t4-small", timeout=3600, workers=10, max_usd=1, store=hub.store)
    with pytest.raises(UserError, match="after --"):
        command.run_command("p", [], flavor="t4-small", timeout=60, store=hub.store)
    assert not hub.sent


def test_assemble_is_one_cpu_job(hub, tmp_path):
    for number in range(3):
        (tmp_path / f"{number}.png").write_bytes(b"x")
    (tmp_path / "voice.wav").write_bytes(b"x")
    run = command.assemble("film", [str(tmp_path)], fps=30, audio=str(tmp_path / "voice.wav"), store=hub.store)
    [job] = hub.sent
    assert job["flavor"].startswith("cpu") and job["labels"]["role"] == "coordinator"
    folder = f"film/runs/{run.id}"
    assert {f"{folder}/frames/0/{number}.png" for number in range(3)} <= set(hub.files)
    described = json.loads(hub.files[f"{folder}/job.json"])
    assert described["finish"]["params"]["audio"] == "source/voice.wav" and described["options"]["workers"] == 0
    with pytest.raises(UserError, match="no PNG or JPG"):
        command.assemble("film", [str(ROOT / "src")], fps=30, store=hub.store)


# ---- drafts and rough fleets


def files_of(shot: Shot, frames: int | None) -> render.ShotFiles:
    remote = shot.remote(Settings(engine="cycles", samples=64))
    remote["frames"] = frames and [1, frames]
    return render.ShotFiles(remote, "p/shots/s-00000000", {}, {}, set(), None, None)


def test_a_draft_has_its_own_frames(tmp_path):
    (tmp_path / "s.py").write_text("def build(ctx):\n    pass\n")
    (tmp_path / "s.blend").write_bytes(b"BLENDER")
    plain = Shot(tmp_path / "s.py")
    keys = {Shot(tmp_path / "s.py", **more).key(Settings()) for more in ({}, {"look": {"name": "eevee"}},
            {"look": {"name": "cycles"}}, {"base": tmp_path / "s.blend"})}  # fmt: skip
    assert len(keys) == 4
    assert Shot(tmp_path / "s.py", step=2).key(Settings()) == plain.key(Settings())  # the same pictures, fewer of them


def test_a_draft_says_its_price_and_stays_below_its_cap(tmp_path, monkeypatch):
    (tmp_path / "s.py").write_text("def build(ctx):\n    pass\n")
    monkeypatch.setattr(hardware, "flavors", known_flavors)
    monkeypatch.setattr(hardware, "coordinators", lambda api: [hardware.Coordinator("cpu-upgrade", 0.0005, 7)])
    look = draft.look(resolution="480p")
    shots = [files_of(Shot(tmp_path / "s.py", look=look, step=2), 1200)]
    job = RenderJob(project="p", shots=[])
    option, message = draft.plan_draft(job, shots, SimpleNamespace(api=None), None, None, 1.0)
    assert option.workers > 2 and option.cost_p90 <= 1 and "$" in message and job.fleet == option.fleet
    with_its_light = [files_of(Shot(tmp_path / "s.py", step=2), 1200)]  # draft --engine cycles: no raw look
    assert draft.plan_draft(job, with_its_light, SimpleNamespace(api=None), None, None, 1.0)[0].workers > 2
    with pytest.raises(UserError, match="higher --max-usd"):
        draft.plan_draft(job, shots, SimpleNamespace(api=None), None, 20, 0.05)
    assert "DRAFT" in draft.goodbye("https://x") and "https://x" in draft.goodbye("https://x")


def known_flavors(api=None):
    known = hardware.data()["flavors"]["t4-small"]
    split = {key: known[key] for key in ("overhead", "gpu", "cpu") if key in known}
    more = {"supply": 50, "split": split or None, "cpus": 4, "ram_gb": 15}
    flavor = hardware.Flavor("t4-small", 0.0067, "T4", 16, "available", known["speed"], "measured", 0.1, **more)
    return {"t4-small": flavor}


def test_many_frames_get_many_jobs_without_an_estimate(tmp_path, monkeypatch):
    (tmp_path / "s.py").write_text("def build(ctx):\n    pass\n")
    monkeypatch.setattr(hardware, "flavors", known_flavors)
    monkeypatch.setattr(hardware, "coordinators", lambda api: [hardware.Coordinator("cpu-upgrade", 0.0005, 7)])
    monkeypatch.setattr(estimate.jobs_api, "prices", lambda api: PRICES)
    store = SimpleNamespace(api=None, read_json=lambda _: None)
    counts = {}
    for frames in (1, 12, 1500, None):
        shots = [files_of(Shot(tmp_path / "s.py"), frames)]
        [(flavor, counts[frames])], why = estimate.rough_fleet(
            RenderJob(project="p", shots=[]), shots, store, "t4-small"
        )
        assert flavor == "t4-small" and f"{counts[frames]} x t4-small" in why
    assert counts[1] == 1 < counts[12] < counts[1500] and counts[None] > 1


# ---- status


def test_status_takes_the_project_as_the_other_commands_write_it(monkeypatch, capsys):
    from hf_scene import cli

    asked = []

    def opened(store, project, run_id):
        asked.append((project, run_id))
        raise UserError("no such run")

    monkeypatch.setattr(cli, "Store", lambda: None)
    monkeypatch.setattr(cli.Run, "open", opened)
    for words in (["kitchen"], ["--project", "kitchen"], ["kitchen", "r1"], ["r1", "--project", "kitchen"], ["a", "b", "--project", "c"]):
        assert cli.main(["status", *words]) == 1
    assert asked == [("kitchen", None), ("kitchen", None), ("kitchen", "r1"), ("kitchen", "r1")]
    assert "Two projects" in capsys.readouterr().err
