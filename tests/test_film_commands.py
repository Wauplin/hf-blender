"""`draft`, `still`, `estimate` and `render` take a scene or a film: a folder with film.toml. Each has the options of what it is given."""

import json

import pytest

from hf_blender import cli
from hf_blender.film import cli as film_cli
from hf_blender.film.cli import is_film


@pytest.fixture
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "my-film", "--film"]) == 0
    (tmp_path / "empty").mkdir()
    (tmp_path / "scene.py").write_text("def build(ctx):\n    pass\n")
    return tmp_path


@pytest.mark.parametrize(
    "words, film",
    [
        ("draft my-film", True),
        ("render --max-usd 1 my-film", True),
        ("draft --detach my-film", True),
        ("still my-film --at 1,totem:0.5 --out empty", True),
        ("render ./my-film/ --format 9:16", True),
        ("render scene.py", False),
        ("render scene.py --project my-film", False),
        ("render scene.py --out my-film", False),
        ("draft", False),
        ("draft empty", False),
        ("image my-film", False),
        ("status my-film", False),
        ("", False),
    ],
)
def test_a_film_is_a_folder_with_film_toml(here, words, film):
    assert is_film(words.split()) is film


def test_in_the_folder_of_a_film_no_name_is_needed(here, monkeypatch):
    monkeypatch.chdir(here / "my-film")
    assert is_film(["draft"]) and is_film(["render", "--shot", "a"]) and is_film(["still", "--help"])
    assert not is_film(["render", "../scene.py"])


@pytest.mark.parametrize("name", film_cli.ON_FILM)
def test_the_command_of_a_film_gets_its_options(here, monkeypatch, name):
    got = []
    monkeypatch.setattr(film_cli, f"cmd_{name}", got.append)
    monkeypatch.setattr(cli, f"cmd_{name}", lambda args: pytest.fail("a scene"))
    assert cli.main([name, "my-film", "--format", "9:16", "--project", "other", *(["--at", "1"] if name == "still" else [])]) == 0
    assert got[0].film == "my-film" and got[0].format == ["9:16"] and got[0].project == "other"


def test_the_command_of_a_scene_stays(here, monkeypatch):
    got = []
    monkeypatch.setattr(cli, "cmd_render", got.append)
    assert cli.main(["render", "scene.py", "--size", "640x360", "--format", "jpg"]) == 0
    assert got[0].scenes == ["scene.py"] and got[0].format == "jpg"


@pytest.mark.parametrize("words, said", [("draft empty", "without a film.toml"), ("render my-film my-film", "give it alone"), ("image my-film", "hf blender still my-film --at")])
def test_what_is_not_a_film_or_a_scene_is_said(here, capsys, words, said):
    assert cli.main(words.split()) == 1
    assert said in capsys.readouterr().err


def test_check_is_free_and_at_the_first_level(here, capsys):
    capsys.readouterr()
    assert cli.main(["check", "my-film", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["frames_to_render"] > 0


def test_there_is_one_way_to_say_it(here):
    for words in ("film draft my-film", "film init other", "preview my-film"):
        with pytest.raises(SystemExit):
            cli.main(words.split())
