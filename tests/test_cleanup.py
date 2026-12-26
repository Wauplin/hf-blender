"""The rules of deletion. The same cases test the web page: studio/test/plan.test.js."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf_blender import cleanup

CASES = json.loads((Path(__file__).parent / "cleanup_cases.json").read_text())["cases"]


def analysis_of(case):
    rows = (line.rsplit("|", 2) for line in case["files"])
    files = [(path, int(size), case["now"] - int(age)) for path, size, age in rows]
    active = case.get("active")
    return cleanup.analyse(
        case["project"],
        files,
        case["runs"],
        case["states"],
        case["bakes"],
        case["now"],
        None if active is None else set(active),
    )


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_case(case):
    expect, analysis = case["expect"], analysis_of(case)
    assert [code for code, _ in analysis.refusals] == expect["refusals"]
    if "notes" in expect:
        assert [code for code, _ in analysis.notes] == expect["notes"]
    if "films" in expect:
        assert analysis.films == expect["films"]
    categories = {item.path: item.category for item in analysis.items}
    assert {path: categories[path] for path in expect.get("categories", {})} == expect.get("categories", {})
    for level, paths in expect.get("levels", {}).items():
        assert sorted(item.path for item in analysis.select(level)) == sorted(paths), level
    for extra, paths in expect.get("extras", {}).items():
        assert sorted(item.path for item in analysis.select(None, (extra,))) == sorted(paths), extra
    for level, path in expect.get("first", {}).items():
        assert analysis.select(level)[0].path == path
    prices = cleanup.frame_prices(analysis, case["states"])
    for level, usd in expect.get("render_again", {}).items():
        assert cleanup.render_again(analysis.select(level), prices) == (usd if usd is None else pytest.approx(usd))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_never(case):
    """Whatever the case: nothing outside of the project, no source, record or current film."""
    analysis = analysis_of(case)
    chosen = analysis.select("films", cleanup.EXTRAS)
    analysis.guard([item.path for item in chosen])
    for item in chosen:
        assert item.path.startswith(case["project"] + "/")
        name = item.path.split("/", 1)[1]
        assert name != "PROJECT.md" and not name.startswith(("latest/", "source/"))
        assert not name.startswith(("audio/", "assets/")) or name.split("/")[2] == "takes"
        assert "/source/" not in name and "/src/" not in name and "/film/" not in name.replace("/code/", "")
        assert not name.endswith(("/run.json", "/state.json", "/job.json", "/shot.json", "/probe.json"))
        assert not any(f"/{film}/out/" in name for film in [f"runs/{run}" for run in analysis.films])
        assert item.category in {*cleanup.LEVELS["films"], *cleanup.EXTRAS}


def test_guard_refuses():
    analysis = analysis_of(CASES[0])
    film = f"film/runs/{analysis.films[0]}"
    for path in (
        f"{film}/out/film.mp4",
        f"{film}/run.json",
        "film/PROJECT.md",
        "film-2/shots/a-11111111/frames/0001.png",
    ):
        with pytest.raises(RuntimeError):
            analysis.guard([path])


class FakeStore:
    bucket = "me/blender-projects"

    def __init__(self, case):
        self.case, self.content = case, {}
        self.tree = {line.rsplit("|", 2)[0]: line.rsplit("|", 2)[1:] for line in case["files"]}
        self.api = SimpleNamespace(list_bucket_tree=self.list, batch_bucket_files=self.batch)
        self.batches = []

    def list(self, bucket, prefix, recursive):
        return [SimpleNamespace(path=p, size=int(size), uploaded_at=None) for p, (size, _) in self.tree.items()]

    def batch(self, bucket, delete):
        self.batches.append(delete)
        for path in delete:
            self.tree.pop(path, None)

    def read_json(self, path):
        _, folder, name, file = path.split("/")
        table = {"run.json": "runs", "state.json": "states", "bake.json": "bakes"}[file]
        return self.case[table].get(name)

    def files(self, prefix):
        return {path: 1 for path in self.tree}


def test_clean_asks_then_deletes_what_was_shown():
    store = FakeStore(CASES[0])
    before = set(store.tree)
    arguments = (store, "film", "versions", (), lambda: set())
    cleanup.clean(*arguments, lambda report: False, print)
    assert set(store.tree) == before

    def confirm(report):
        store.tree["film/shots/a-11111111/frames/0009.png"] = ("5", "0")  # not in the preview
        return True

    report = cleanup.clean(*arguments, confirm, print)
    assert before - set(store.tree) == set(CASES[0]["expect"]["levels"]["versions"])
    assert "film/shots/a-11111111/frames/0009.png" in store.tree
    assert report["deleted"] == {"files": len(report["paths"]), "bytes": report["bytes"], "left": 0}


def test_clean_stops_when_a_run_starts_meanwhile():
    store, answers = FakeStore(CASES[0]), [set(), {CASES[0]["expect"]["films"][0]}]
    before = set(store.tree)
    with pytest.raises(cleanup.UserError, match="Nothing was deleted"):
        cleanup.clean(store, "film", "films", (), lambda: answers.pop(0), lambda report: True, print)
    assert set(store.tree) == before
