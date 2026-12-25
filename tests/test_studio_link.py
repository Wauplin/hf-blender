"""The line that points people to the studio: where it helps, never in the way of a program."""

import json
import sys
from types import SimpleNamespace

import pytest

from hf_blender import cli
from hf_blender.film import cli as film_cli
from hf_blender.layout import STUDIO, studio_url

HERE = f"{STUDIO}/#/me/blender-projects"


@pytest.fixture
def bucket(monkeypatch):
    store = SimpleNamespace(bucket="me/blender-projects", api=None, projects=lambda: ["film"], private=True)
    store.create = lambda: None
    store.read_json = lambda _: None
    store.url = lambda path="": f"hf://buckets/{store.bucket}/{path}"
    monkeypatch.setattr(cli, "Store", lambda: store)
    monkeypatch.setattr("hf_blender.store.Store", lambda: store)
    monkeypatch.setattr(cli, "list_runs", lambda *_: [{"run": "r", "kind": "render"}])
    monkeypatch.setattr(cli.jobs_api, "prices", lambda _: {})
    monkeypatch.setattr(cli.jobs_api, "billed", lambda _: {})
    monkeypatch.setattr(cli.jobs_api, "list_jobs", lambda *_, **__: [])
    return store


COMMANDS = {("projects",): HERE, ("projects", "My Film"): f"{HERE}/my-film", ("costs",): HERE, ("costs", "film"): f"{HERE}/film", ("init",): HERE}  # fmt: skip


@pytest.mark.parametrize("command", COMMANDS)
def test_a_person_sees_the_address_of_the_project(command, bucket, monkeypatch, capsys):
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True, raising=False)
    assert cli.main(list(command)) == 0
    out, err = capsys.readouterr()
    assert STUDIO not in out and err.count(STUDIO) == 1 and err.rstrip().endswith(COMMANDS[command])


@pytest.mark.parametrize("command", COMMANDS)
def test_programs_do_not(command, bucket, monkeypatch, capsys):
    assert cli.main(list(command)) == 0  # not a terminal
    assert STUDIO not in "".join(capsys.readouterr())
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True, raising=False)
    assert cli.main([*command, "--json"]) == 0
    out, err = capsys.readouterr()
    json.loads(out)
    assert STUDIO not in out + err


@pytest.mark.parametrize("kind", ["render", "film"])
@pytest.mark.parametrize("extra", [[], ["--json"], ["--detach"]])
def test_a_finished_render_gives_the_address_to_agents_too(kind, extra, bucket, monkeypatch, capsys, tmp_path):
    run = SimpleNamespace(project="film", id="r", url="hf://r", store=bucket, meta={"run": "r"}, download=lambda _: [])
    run.outputs = run.frame_folders = dict
    for target in ("hf_blender.cli", "hf_blender.estimate"):
        monkeypatch.setattr(f"{target}.prepare", lambda *_, **__: ([], None, 1))
    for target in ("hf_blender.cli", "hf_blender.render"):
        monkeypatch.setattr(f"{target}.render", lambda *_, **__: run)
    for target in ("hf_blender.cli", "hf_blender.sizes"):
        monkeypatch.setattr(f"{target}.after_render", lambda *_: [])
    monkeypatch.setattr(cli, "summary", lambda _: "done")
    if kind == "film":
        film_cli.shutil.copytree(film_cli.TEMPLATES / "totem", tmp_path / "film")
        command = ["film", "render", str(tmp_path / "film")]
    else:
        (tmp_path / "scene.py").write_text("def build(ctx):\n    pass\n")
        command = ["render", str(tmp_path / "scene.py"), "--project", "film", "--frames", "1-2"]
    assert cli.main([*command, *extra]) == 0
    out, err = capsys.readouterr()
    assert STUDIO not in out
    assert err.count(f"{HERE}/film") == (0 if extra else 1)


def test_the_address_is_the_page_itself():
    assert studio_url("org/box", "film") == "https://wauplin-hf-blender-studio.static.hf.space/#/org/box/film"


def test_the_costs_of_a_project_that_does_not_exist_are_not_zero(bucket, monkeypatch, capsys, tmp_path):
    assert cli.main(["costs", "nothing-here"]) == 1
    assert "No jobs of a project named nothing-here. Projects: film" in capsys.readouterr().err
    (tmp_path / "My Film").mkdir()
    monkeypatch.chdir(tmp_path / "My Film")
    asked = []
    monkeypatch.setattr(cli.jobs_api, "list_jobs", lambda *_, **labels: asked.append(labels) or [])
    cli.main(["costs", "."])
    cli.main(["costs", "../My Film/"])
    assert asked == [{"project": "my-film"}] * 2
