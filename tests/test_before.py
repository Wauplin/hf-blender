"""What was made before 26 December 2026, when this tool had another name, still shows, with its costs, and its frames are not rendered again."""

import json
from types import SimpleNamespace

import pytest

from hf_scene import cleanup, jobs, spec
from hf_scene.images.plan import subject
from hf_scene.render import ShotFiles, new_sources
from hf_scene.spec import Settings, Shot, UserError
from hf_scene.versions import _identity

WAS, LABEL_WAS = "hf_blender", "hf-blender"  # old name


def shot(folder, code):
    folder.mkdir(exist_ok=True)
    (folder / "a.py").write_text(code)
    return Shot(folder / "a.py")


SCENE = "from hf_scene import kit\n\n\ndef build(ctx):\n    kit.stage.floor()\n    ctx.say('hf scene')\n"


def test_a_scene_keeps_its_hash_when_only_the_module_changes_its_name(tmp_path):
    before = shot(tmp_path / "before", SCENE.replace("hf_scene", WAS))
    now = shot(tmp_path / "now", SCENE)
    assert before.identity(Settings())["files"] == now.identity(Settings())["files"]
    drawn = shot(tmp_path / "drawn", SCENE.replace("'hf scene'", "'hf blender'"))  # old name, drawn in the picture
    assert drawn.key(Settings()) != now.key(Settings())


def test_the_context_of_a_film_is_the_same(tmp_path):
    new = Shot(shot(tmp_path, SCENE).source, context="hf_scene.film.runtime:context")
    assert new.identity(Settings())["context"] == f"{WAS}.film.runtime:context"
    remote = new.remote(Settings())
    assert remote["context"] == "hf_scene.film.runtime:context"  # what the job imports
    old = json.loads(json.dumps(remote).replace("hf_scene", WAS))
    assert subject(old) == subject(remote) and spec.changes(_identity(old, old["files"]), _identity(remote, remote["files"])) == []


def test_a_scene_that_imports_the_module_of_before_is_refused_before_paying(tmp_path):
    with pytest.raises(UserError, match="is now hf_scene"):
        shot(tmp_path, SCENE.replace("hf_scene", WAS)).validate()
    shot(tmp_path, SCENE).validate()


def test_the_rest_of_a_shot_of_before_is_rendered_from_the_scene_with_the_new_name(tmp_path):
    now = shot(tmp_path, SCENE)
    size = len(SCENE.replace("hf_scene", WAS))  # same hash, but the job would import the module of before
    files = ShotFiles(now.remote(Settings()), "p/shots/a-00000000", now.files(), {"p/shots/a-00000000/src/a.py": size}, {1, 2}, None, None)
    assert new_sources(files) == {"p/shots/a-00000000/src/a.py": now.source}
    files.stored = {"p/shots/a-00000000/src/a.py": len(SCENE)}
    assert new_sources(files) == {}


def test_jobs_of_before_are_found_and_stopped():
    here = [SimpleNamespace(id=label, labels={label: "1"}, status=SimpleNamespace(stage="RUNNING")) for label in ("hf-scene", LABEL_WAS, "other")]
    stopped = []
    api = SimpleNamespace(list_jobs=lambda labels, status: [job for job in here if labels.items() <= job.labels.items()], cancel_job=lambda job_id: stopped.append(job_id))
    assert [job.id for job in jobs.list_jobs(api)] == ["hf-scene", LABEL_WAS]
    jobs.cancel(api, here)
    assert sorted(stopped) == sorted(["hf-scene", LABEL_WAS])
    assert LABEL_WAS not in jobs.job_labels("film")


def test_copies_of_the_code_of_before_can_be_cleaned():
    for package in ("hf_scene", WAS):
        assert cleanup.locate(f"runs/20261224-0900-film-aaaa/code/{package}/cli.py")[0] == "engine"
    assert cleanup.locate("runs/20261224-0900-film-aaaa/code/other/cli.py")[0] == "other"
