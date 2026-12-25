"""The code that a Space and a Job share (recipes/shared/host.py), with a small recipe and without a GPU."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).parents[1]
SHARED = ROOT / "src" / "hf_blender" / "recipes" / "shared"


@pytest.fixture
def host(monkeypatch):
    monkeypatch.syspath_prepend(str(SHARED))
    cuda = SimpleNamespace(
        reset_peak_memory_stats=lambda: None,
        synchronize=lambda: None,
        get_device_name=lambda: "a GPU",
        max_memory_allocated=lambda: 2.5e9,
    )
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    sys.modules.pop("host", None)
    import host

    yield host
    sys.modules.pop("host", None)


def recipe(host):
    def generate(work, settings):
        yield 0.1, "drawing"
        yield 0.6, "painting"
        return work * settings["size"]

    def finish(result, settings, folder):
        (folder / "model.txt").write_text(result)
        return {"model.txt": folder / "model.txt"}, {"faces": len(result)}

    return SimpleNamespace(
        CARD={"name": "toy", "models": [], "settings": {"size": (2, 1, 9), "kind": ("a", ("a", "b"))}},
        prepare=lambda inputs, settings: inputs["text"],
        generate=generate,
        finish=finish,
    )


def test_make_gives_the_files_and_the_facts(host, tmp_path):
    toy, seen = recipe(host), []
    steps = host.make(toy, host.timed(toy.generate), {"text": "ab"}, {"size": 3}, tmp_path / "out")
    files, facts = host.drain(steps, lambda share, text: seen.append(text))
    assert files["model.txt"].read_text() == "ababab"
    assert seen == ["reading the inputs", "drawing", "painting", "writing the files"]
    assert facts["settings"] == {"size": 3, "kind": "a"} and facts["place"] == "job" and facts["faces"] == 6
    assert list(facts["gpu_steps"]) == ["drawing", "painting"] and facts["gpu_peak_gb"] == 2.5


@pytest.mark.parametrize(
    "given, message",
    [
        ({"sise": 3}, "Unknown setting: sise"),
        ({"size": 10}, "between 1 and 9"),
        ({"size": "many"}, "is not a int"),
        ({"kind": "c"}, "use one of a, b"),
    ],
)
def test_wrong_settings_are_refused(host, given, message):
    with pytest.raises(host.Refused, match=message):
        host.settings_of(recipe(host), given)


@pytest.mark.parametrize("name", ["hf-blender-assets", "hf-blender-songs"])
def test_a_space_is_its_folder_and_the_shared_files(tmp_path, name):
    subprocess.run([sys.executable, ROOT / "spaces" / "build.py", name, tmp_path / "space"], check=True)
    names = {path.name for path in (tmp_path / "space").iterdir()}
    assert {"app.py", "recipe.py", "README.md", "requirements.txt", "host.py", "job.py", "page.py", "VERSION"} <= names


def test_client_and_spaces_speak_the_same_api(host):
    from hf_blender import space_client

    assert space_client.API == host.API
