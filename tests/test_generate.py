"""`hf blender asset` and `song` with a folder as the bucket, and recipes that only write files."""

import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from hf_blender import cli
from hf_blender.assets import made_assets
from hf_blender.film.shots import used_assets
from hf_blender.generate import animate, asset, place, presets, song, takes, work
from hf_blender.generate.cli import in_full
from hf_blender.recipes.shared import sheet
from hf_blender.recipes.shared.takes import spread
from hf_blender.spec import Settings, Shot, UserError
from hf_blender.store import Store

PRICES = {"rtx-pro-6000": 0.0458, "l40sx1": 0.03, "t4-small": 0.0067, "l4x1": 0.0133, "a10g-large": 0.025}
PHOTO = b"\xff\xd8\xff a photo"
FACTS = {"seconds": {"gpu": 9.0}, "place": "job", "hardware": "a GPU", "models": [], "settings": {}, "faces": 1000, "bytes": 5, "warnings": []}


class Hub(Store):
    """A folder is the bucket; copies and deletions as the Hub does them."""

    bucket = "me/films"

    def __init__(self, root):
        self.root = root
        self.api = SimpleNamespace(endpoint="https://hub", get_bucket_paths_info=self.info, batch_bucket_files=self.change)

    def info(self, bucket, paths):
        return [SimpleNamespace(path=path, xet_hash=path) for path in paths if (self.root / path).is_file()]

    def change(self, bucket, copy=(), delete=()):
        for _, _, old, new in copy:
            self.upload({new: self.root / old})
        for path in delete:
            (self.root / path).unlink()

    def files(self, prefix=""):
        found = [p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()]
        return {path: 1 for path in found if path.startswith(prefix)}

    def folders(self, prefix=""):
        return sorted(p.name for p in (self.root / prefix).iterdir() if p.is_dir()) if (self.root / prefix).is_dir() else []

    def read(self, path):
        return (self.root / path).read_bytes() if (self.root / path).is_file() else None

    def upload(self, files, last=""):
        for path, content in files.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(content if isinstance(content, bytes) else Path(content).read_bytes())

    def fetch(self, files):
        for path, local in files.items():
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes((self.root / path).read_bytes())


@pytest.fixture
def film(tmp_path, monkeypatch):
    """The folder of a film, its bucket, and a Job that answers at once: `film.job(request, folder)` makes the takes."""
    here = tmp_path / "My Film"
    here.mkdir()
    monkeypatch.chdir(here)
    monkeypatch.setattr(work.jobs_api, "prices", lambda api: PRICES)
    monkeypatch.setattr(asset, "update_project_page", lambda *_: None)
    monkeypatch.setattr(animate, "update_project_page", lambda *_: None)
    monkeypatch.setattr(song, "update_project_page", lambda *_: None)
    store = Hub(tmp_path / "bucket")
    monkeypatch.setattr(place, "Store", lambda: store)
    kept = SimpleNamespace(here=here, store=store, asked=[], said=[], job=an_asset)

    def start(kind, run_id, flavors, options, place, price, max_usd, typed, say):
        for request in json.loads(store.read(f"{place.project}/runs/{run_id}/requests.json")):
            kept.asked.append(request)
            kept.job(request, store.root / place.project / (request.get("out") or request["folder"]).removeprefix("/project/"))
        return work.Made(SimpleNamespace(id=run_id), 0.09)

    monkeypatch.setattr(work, "start", start)
    monkeypatch.setattr(animate, "running", lambda place: [])
    kept.options = {"say": kept.said.append}
    return kept


def an_asset(request: dict, folder: Path, **facts) -> None:
    files = [folder.parent.parent / name for name in ("model.glb", "preview.jpg", "input.png")]
    for file in files:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(f"{file.name} seed {request['settings']['seed']}".encode())
    spread(files, {**FACTS, **facts}, folder)


def a_song(request: dict, folder: Path) -> None:
    made = folder.parent.parent / "made"
    made.mkdir(parents=True)
    several = [{"seed": n, "seconds": 20.0 + n, "score": score, "bpm": 100, "sung": score, "warnings": []} for n, score in enumerate((0.9, 1.0, 0.8))]
    for number in range(1, 4):
        for name in ("song.flac", "beats.json", "captions.json"):
            (made / f"take-{number}.{name}").write_text(f"{name} {number}")
    spread(sorted(made.iterdir()), {**FACTS, "takes": several, "best": 2}, folder)


def test_names():
    said = ["a red toy robot with big eyes", "a small brown and white dog standing, short fur", "lamps/Desk Lamp.JPG", "photo 12.png", "2 - chair.webp"]
    assert [place.name_from(text) for text in said] == ["toy-robot", "white-dog", "desk-lamp", "photo-12", "chair"]
    assert asset.unique(["photo", "photo", "photo"]) == ["photo", "photo-2", "photo-3"]
    with pytest.raises(UserError, match="start with a letter"):
        place.check_name("3d")


def test_the_project_is_the_folder(film, tmp_path):
    assert (place.find(None).project, place.find(None).here) == ("my-film", film.here)
    (film.here / "teaser").mkdir()
    assert place.find("teaser").here == film.here / "teaser" and place.find("teaser").project == "teaser"
    assert place.find("other").project == "other" and place.find("other").here == film.here


def test_an_asset_and_its_takes(film):
    Path("Desk Lamp.jpg").write_bytes(PHOTO)
    [lamp] = asset.make(["Desk Lamp.jpg"], count=2, **film.options)
    assert (lamp.name, lamp.takes, lamp.record["take"], lamp.record["file"]) == ("desk-lamp", [1, 2], 1, "desk-lamp.glb")
    assert [request["settings"]["seed"] for request in film.asked] == [0, 1]
    run = f"my-film/runs/{lamp.chosen['run']}"
    assert film.store.read(f"{run}/source/1.jpg") == PHOTO and list(film.store.files(f"{run}/source/")) == [f"{run}/source/1.jpg"]  # one for all takes
    folder = film.here / "assets" / "desk-lamp"
    assert sorted(p.name for p in folder.iterdir()) == ["asset.json", "desk-lamp.glb", "input.png", "preview.jpg"]
    assert lamp.chosen["cost_usd"] == 0.045 and lamp.chosen["from"] == "Desk Lamp.jpg"

    asset.pick("desk-lamp", "take-2")
    assert (folder / "desk-lamp.glb").read_bytes() == b"model.glb seed 1" == film.store.read("my-film/assets/desk-lamp/desk-lamp.glb")
    [again] = asset.make(["Desk Lamp.jpg"], count=1, settings={"seed": 40}, **film.options)
    assert again.takes == [3] and film.asked[-1]["settings"]["seed"] == 40 and len(again.record["takes"]) == 3
    with pytest.raises(UserError, match="no take-9. It has take-1, take-2, take-3"):
        asset.pick("desk-lamp", "9")


def test_a_take_that_failed_is_told_and_the_best_one_is_chosen(film):
    def job(request, folder):
        seed = request["settings"]["seed"]
        an_asset(request, folder, **({"error": "nothing in the picture"} if seed == 0 else {"warnings": ["odd"] if seed == 1 else []}))

    film.job = job
    [robot] = asset.make(["a red toy robot"], count=3, **film.options)
    assert robot.failed == {1: "nothing in the picture"} and robot.record["take"] == 3
    film.job = lambda request, folder: an_asset(request, folder, error="nothing in the picture")
    with pytest.raises(UserError, match="No take of lamp worked: nothing in the picture"):
        asset.make(["a desk lamp"], name="lamp", **film.options)


def test_a_take_is_not_lost_when_the_computer_was_closed(film):
    an_asset({"settings": {"seed": 0}}, film.store.root / "my-film/assets/lamp/takes/1")
    assert asset.pick("lamp", "take-1").record["take"] == 1
    [lamp] = asset.make(["a desk lamp"], name="lamp", count=1, **film.options)
    assert lamp.takes == [2]


def test_the_take_that_is_suggested_and_why():
    def facts(warnings=(), pieces=1, likeness=0.97):
        return {"warnings": list(warnings), "mesh": {"pieces": pieces}, "likeness": likeness}

    assert asset.suggest({1: facts(["odd"]), 2: facts(pieces=7), 3: facts()}) == (3, {"take": 3, "why": "fewest warnings, fewest loose pieces"})
    assert asset.suggest({1: facts(likeness=0.9), 2: facts()})[1]["why"] == "its outline is 97% that of the picture"
    same = {"take": 1, "why": "the measures do not tell them apart"}
    assert asset.suggest({1: facts(), 2: facts(likeness=0.98)}) == (1, same)
    assert asset.suggest({1: {}, 2: {}}) == (1, same) and asset.suggest({1: {}})[0] == 1  # a recipe that measures nothing


def test_the_sheet_of_the_takes(tmp_path):
    sizes = []
    for number in range(1, 15):
        folder = tmp_path / "takes" / str(number)
        folder.mkdir(parents=True)
        Image.new("RGB", (38, 76), (number * 10, 0, 0)).save(folder / "front-back.jpg")
        sheet.write(tmp_path / "takes")
        sizes.append(Image.open(tmp_path / "takes.jpg").size if (tmp_path / "takes.jpg").is_file() else None)
    high = 76 + sheet.BAR
    assert sizes[:6] == [None, (76, high), (114, high), (152, high), (152, 2 * high), (152, 2 * high)] and sizes[-1] == (152, 3 * high)
    first = Image.open(tmp_path / "takes.jpg").getpixel((19, high - 10))
    assert abs(first[0] - 30) < 6  # take-3: the last twelve


def test_a_glb_made_elsewhere(film):
    scene = json.dumps({"accessors": [{"count": 30}], "meshes": [{"primitives": [{"indices": 0}]}], "animations": [{"name": "walk"}]}).encode()
    data = b"glTF" + struct.pack("<II", 2, 20 + len(scene)) + struct.pack("<I", len(scene)) + b"JSON" + scene
    Path("fox.glb").write_bytes(data)
    [fox] = asset.make(["fox.glb"], **film.options)
    assert fox.chosen["facts"]["faces"] == 10 and fox.chosen["facts"]["clips_inside"] == ["walk"] and film.asked == []
    Path("bad.glb").write_bytes(b"nothing")
    with pytest.raises(UserError, match="not a GLB"):
        asset.make(["bad.glb"], **film.options)


def test_what_is_wrong_is_said_before_it_costs(film):
    def problem(function, *given, **options):
        with pytest.raises(UserError) as error:
            function(*given, **{**film.options, **options})
        return str(error.value)

    Path("words.txt").write_text("la la la")
    assert "Give a photo or a sentence" in problem(asset.make, [])
    assert "nope.jpg does not exist" in problem(asset.make, ["nope.jpg"])
    assert "is no file" in problem(asset.make, ["lamp"])
    assert "--name is for one" in problem(asset.make, ["a.jpg", "b.jpg"], name="x")
    assert "above --max-usd 0.05" in problem(asset.make, ["a red toy robot"], max_usd=0.05)
    assert "use one of best, fast" in problem(asset.make, ["a red toy robot"], preset="huge")
    assert "Give a text file with the lyrics" in problem(song.make)
    assert "--instrumental has no lyrics" in problem(song.make, "words.txt", "pop", instrumental=True)
    assert "Describe the music" in problem(song.make, "words.txt")
    assert "no asset ghost. It has: none yet" in problem(animate.animate, ["ghost"], "waves")
    assert film.asked == []
    with pytest.raises(UserError):
        asset.make(["a glass bottle"], max_usd=0.01, **film.options)
    assert any("glass" in text for text in film.said)


def test_a_song_and_its_lines_for_the_film(film):
    Path("monday.txt").write_text("[verse]\nLe matin est dans la rue\nEt je danse avec toi\n")
    film.job = a_song
    made = song.make("monday.txt", "soft pop", count=3, **film.options)
    [request] = film.asked
    assert request["settings"]["takes"] == 3 and request["settings"]["language"] == "fr" and request["inputs"]["style"] == "soft pop"
    assert made.takes == [1, 2, 3] and made.record["take"] == 2 and made.chosen["facts"]["seconds"] == 21.0
    assert (film.here / "audio/monday/song.flac").read_text() == "song.flac 2" and (film.here / "audio/monday/lyrics.txt").is_file()
    assert 'file = "audio/monday/captions.json"' in song.film_lines(made) and made.link("song.flac").startswith("https://")
    assert asset.pick("monday", "take-3", kind="song").record["take"] == 3


def test_the_language_of_the_lyrics():
    said = {"en": "I am a lamp and you are the sun", "fr": "je suis une lampe et tu es le soleil", "es": "yo soy una lámpara y tú el sol", "ja": "月曜日のうた"}
    said |= {"ko": "[verse]\n월요일 아침", "zh": "[chorus]\n星期一的早晨", "ru": "утро понедельника", "uk": "їхав поїзд уночі", "ar": "صباح الاثنين"}
    assert {language: song.guess(words) for language, words in said.items()} == {language: language for language in said}


def test_an_asset_that_moves(film):
    asset.make(["a red toy robot"], name="robot", **film.options)

    def moves(request, folder):
        assert request["motion"] == "walks in and waves" and request["subject"] == "a red toy robot"
        assert len(request["run"]) > 8
        (folder / "rigged.glb").write_bytes(b"with bones")
        (folder / "motion.jpg").write_bytes(b"strip")
        said = {"route": "clips", "kind": "biped", "file": "rigged.glb", "clips": [{"name": "walk"}], "scene": ["robot = 1"], "warnings": [], "run": request["run"]}
        (folder / "motion.json").write_text(json.dumps(said))

    film.job = moves
    [robot] = animate.animate(["robot"], "walks in and waves", say=film.said.append)
    assert (film.here / "assets/robot/robot.glb").read_bytes() == b"with bones" and (film.here / "assets/robot/motion.jpg").is_file()
    assert robot.record["motion"]["scene"] == ["robot = 1"]
    film.job = an_asset
    asset.make(["a red toy robot"], name="robot", **film.options)  # a new take stands still: no picture of the motion of the other one
    assert not (film.here / "assets/robot/motion.jpg").exists() and "motion" not in takes.read(place.find(None), "asset", "robot")
    assert asset.pick("robot", "take-1").record["motion"]["route"] == "clips"
    assert (film.here / "assets/robot/robot.glb").read_bytes() == b"with bones"


def test_presets(tmp_path):
    for kind in ("asset", "song"):
        for name in presets.names(kind):
            found = presets.find(kind, name)
            assert (presets.RECIPES / found.recipe / "recipe.py").is_file() and found.models
    with pytest.raises(UserError, match="use one of best, fast, or a recipe FILE.py of yours"):
        presets.find("asset", "you/model")
    path = tmp_path / "mine.py"
    path.write_text("# /// script\n# dependencies = ['torch']\n# ///\n# flavor = a10g-large\ndef load(): ...\n")
    with pytest.raises(UserError, match="Missing: CARD, prepare, generate, finish"):
        presets.find("asset", str(path))
    path.write_text(path.read_text() + "CARD = {}\ndef prepare(): ...\ndef generate(): ...\ndef finish(): ...\n")
    own = presets.find("asset", str(path))
    assert own.flavors == ("a10g-large",) and own.requirements().startswith("torch\n")
    code = work.code_of(own)
    assert code["code/hf_blender/recipes/own/recipe.py"] == path and "code/hf_blender/recipes/shared/job.py" in code


def test_the_code_of_a_job_is_small():
    code = work.code_of(presets.find("song"))
    assert "code/hf_blender/recipes/songs/recipe.py" in code and not any("/assets/" in path or "/kit/" in path for path in code)


def test_a_scene_finds_what_was_made(tmp_path):
    folder = tmp_path / "assets" / "lamp"
    folder.mkdir(parents=True)
    for name in ("lamp.glb", "preview.jpg", "asset.json", "take-1.jpg"):
        (folder / name).write_text("{}")
    code = 'lamp = kit.asset.load(ctx.asset("lamp"))'
    assert made_assets(tmp_path, code) == [folder / "lamp.glb"] and used_assets(tmp_path, code) == ["assets/lamp/lamp.glb"]
    assert used_assets(tmp_path, "kit.asset.load(ctx.asset(name))") == ["assets/lamp/lamp.glb"]  # never its pictures
    with pytest.raises(UserError, match="Make it: hf blender asset make photo.jpg --name chair"):
        made_assets(tmp_path, 'ctx.asset("chair")')
    (tmp_path / "shots").mkdir()
    (tmp_path / "shots" / "desk.py").write_text(f"def build(ctx):\n    {code}\n")
    shot = Shot(tmp_path / "shots" / "desk.py", assets=[folder / "lamp.glb"])
    assert "assets/lamp/lamp.glb" in shot.files()
    before = shot.key(Settings())
    (folder / "asset.json").write_text('{"take": 2}')
    assert shot.key(Settings()) == before
    (folder / "lamp.glb").write_text("another take")
    assert Shot(shot.source, assets=shot.assets).key(Settings()) != before


def test_the_command_line(film, capsys):
    def job(request, folder):
        an_asset(request, folder)
        folder.parent.parent.joinpath("takes.jpg").write_bytes(b"sheet")

    film.job = job
    cli.main(["assets", "make", "a red toy robot"])
    out = capsys.readouterr()
    said = out.out
    assert len(film.asked) == 4 and "4 takes in one GPU Job, about" in out.err  # the price before
    assert "assets/toy-robot/takes.jpg  LOOK AT IT" in said and 'ctx.asset("toy-robot")' in said
    assert "take-1  1,000 faces; in use; suggested\n" in said and "Suggested: take-1, the measures do not tell them apart. " in said
    assert "Choose another, free: hf blender assets pick toy-robot take-2" in said
    cli.main(["assets", "pick", "toy-robot", "2", "--json"])
    answer = json.loads(capsys.readouterr().out)
    assert answer["take"] == 2 and answer["chosen"]["take"] == 2 and [row["take"] for row in answer["takes"]] == [1, 2, 3, 4]
    assert answer["suggested"]["take"] == 1 and answer["takes"][2]["faces"] == 1000 and answer["sheet"].endswith("assets/toy-robot/takes.jpg") and len(film.asked) == 4
    with pytest.raises(UserError, match="Fewer: --takes 1"):
        asset.make(["a red ball", "a blue ball"], max_usd=0.1, **film.options)


def test_pick_finds_objects_and_songs(film, capsys):
    rows = [{"take": n, "made": "2026-12-25T10:00:00Z", "facts": {"warnings": []}, "place": "job", "cost_usd": 0.1, "gpu_seconds": 1, "hardware": "l4x1"} for n in (1, 2)]
    for kind, folder, record, file, own in (("asset", "assets/lamp", "asset.json", "lamp.glb", "model.glb"), ("song", "audio/lamp", "song.json", "song.flac", "song.flac"), ("song", "audio/monday", "song.json", "song.flac", "song.flac")):
        root, name = f"my-film/{folder}", folder.partition("/")[2]
        film.store.upload({f"{root}/{record}": json.dumps({"kind": kind, "name": name, "file": file, "take": 1, "takes": rows}).encode(), f"{root}/{file}": b"1"} | {f"{root}/takes/{n}/{own}": str(n).encode() for n in (1, 2)})
    for take, now in (("2", 2), ("take-1", 1)):
        assert asset.pick("monday", take).record["take"] == now  # nobody said that it is a song
    assert asset.pick("monday").record["take"] == 1  # only looks
    assert cli.main(["assets", "pick", "lamp", "take-2"]) == 1 and "--kind song" in capsys.readouterr().err
    assert asset.pick("lamp", "take-2", kind="asset").kind == "asset" and asset.pick("lamp", kind="song").record["take"] == 1
    assert cli.main(["assets", "pick", "lamp", "last", "--kind", "asset"]) == 1 and "write take-2, or 2" in capsys.readouterr().err
    assert cli.main(["assets", "pick", "nothing"]) == 1 and "no asset or song nothing" in capsys.readouterr().err


def test_a_file_alone_means_make(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "chair.jpg").write_bytes(b"")
    assert in_full(["assets", "chair.jpg", "--takes", "1"]) == ["assets", "make", "chair.jpg", "--takes", "1"]
    assert in_full(["assets", "chiar.jpg"]) == ["assets", "chiar.jpg"]  # an error, and not an object drawn from this word
    assert in_full(["assets", "song"]) == ["assets", "song"] and in_full(["render", "chair.jpg"])[0] == "render" and in_full([]) == []


def test_the_steps_of_a_job(monkeypatch):
    lines = ["[1] 0% reading[2] 0% reading", "noise", "[1] 5% a", "[1] 25% painting", "[2] 90% writing", "Traceback: no"]
    said = []
    monkeypatch.setattr(work.threading, "Thread", lambda target, daemon: SimpleNamespace(start=target))
    work.follow_log(SimpleNamespace(fetch_job_logs=lambda job_id, follow: lines), "job", said.append)
    assert said == ["  [1] 0% reading", "  [2] 0% reading", "  [1] 25% painting", "  [2] 90% writing"]


def test_one_bad_input_does_not_lose_the_others(film, capsys):
    def job(request, folder):
        an_asset(request, folder, **({"error": "Nothing in the picture."} if "ball" in request["inputs"]["text"] else {}))

    film.job = job
    assert cli.main(["assets", "make", "a red ball", "a blue chair", "--json"]) == 1
    said = capsys.readouterr()
    assert json.loads(said.out)["name"] == "blue-chair" and "No take of red-ball worked: Nothing in the picture." in said.err
    assert takes.read(place.find(None), "asset", "blue-chair")["take"] == 1


@pytest.mark.parametrize("command", [["assets", "make", "a red ball"], ["assets", "animate", "ball", "--motion", "hops"], ["assets", "song", "--instrumental", "--style", "piano"]])
def test_there_is_one_place_to_run(film, capsys, command):
    for where in ("space", "job"):
        with pytest.raises(SystemExit):
            cli.main([*command, "--on", where])
        assert "--on no longer exists: everything is made on a GPU Job. Leave it out." in capsys.readouterr().err
    assert film.asked == []


def test_what_was_made_on_a_space_still_loads(film, capsys):
    """Until 25 December 2026 a Space could make them: no run, no price."""
    row = {"take": 1, "seed": 0, "from": "a desk lamp", "made": "2026-12-25T10:00:00Z", "preset": "best", "place": "space", "hardware": "ZeroGPU", "gpu_seconds": 34.0, "cost_usd": 0.0, "run": None, "models": [], "settings": {}, "facts": {"faces": 9, "warnings": []}}
    old = {"kind": "asset", "name": "lamp", "file": "lamp.glb", "take": 1, "takes": [row, {**row, "take": 2}]}
    root = "my-film/assets/lamp"
    film.store.upload({f"{root}/asset.json": json.dumps(old).encode(), f"{root}/lamp.glb": b"1"} | {f"{root}/takes/{n}/model.glb": str(n).encode() for n in (1, 2)})
    cli.main(["assets", "pick", "lamp", "take-2"])
    assert (film.here / "assets/lamp/lamp.glb").read_bytes() == b"2" and "take-1" in capsys.readouterr().out
    [lamp] = asset.make(["a desk lamp"], name="lamp", count=1, **film.options)
    assert [(one["take"], one["place"], one["cost_usd"]) for one in lamp.record["takes"]] == [(1, "space", 0.0), (2, "space", 0.0), (3, "job", 0.09)]


def test_two_commands_at_once_get_other_numbers(film):
    inside = []

    def job(request, folder):
        if not inside:  # another command starts while the first one waits
            film.job = an_asset
            inside.extend(asset.make(["a red toy robot"], name="robot", count=1, **film.options))
            film.job = job
        an_asset(request, folder)

    film.job = job
    [robot] = asset.make(["a red toy robot"], name="robot", count=2, **film.options)
    assert inside[0].takes == [3] and robot.takes == [1, 2] and sorted(row["take"] for row in robot.record["takes"]) == [1, 2, 3]


def test_a_motion_of_another_run_is_not_taken_for_this_one(film):
    asset.make(["a red toy robot", "a blue chair"], count=1, **film.options)
    said = {"route": "clips", "clips": [], "scene": [], "warnings": []}

    def job(request, folder):
        wrong = request["name"] == "blue-chair" and len(film.asked) > 4
        (folder / "motion.json").write_text(json.dumps({**said, "run": "an-older-one" if wrong else request["run"]}))

    film.job = job
    assert len(animate.animate(["toy-robot", "blue-chair"], "dances")) == 2
    with pytest.raises(asset.SomeFailed, match="blue-chair does not move: the Job left nothing") as caught:
        animate.animate(["toy-robot", "blue-chair"], "waves")
    assert [one.name for one in caught.value.done] == ["toy-robot"]


def standing(path: Path, feet: list[tuple[float, float]], body: tuple[float, float], deep: float = 0.3) -> None:
    """A model made of boxes: legs at `feet`, and a body from `body` over them. One high."""
    points, order = [], []
    for x, z, wide, long, low, high in [(x, z, 0.12, 0.12, 0.0, 0.5) for x, z in feet] + [(0, 0, *body, 0.45, 1.0)]:
        first = len(points) // 3
        for a, b, c in ((a, b, c) for a in (-1, 1) for b in (low, high) for c in (-1, 1)):
            points += [x + a * wide / 2, b, z + c * long / 2]
        for a, b, c, d in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
            order += [first + i for i in (a, b, c, a, c, d)]
    data = struct.pack(f"<{len(points)}f", *points) + struct.pack(f"<{len(order)}I", *order)
    scene = {
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(points) // 3}, {"bufferView": 1, "componentType": 5125, "count": len(order)}],
        "bufferViews": [{"byteOffset": 0}, {"byteOffset": 4 * len(points)}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
    }
    text = json.dumps(scene).encode()
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 0) + struct.pack("<I", len(text)) + b"JSON" + text + struct.pack("<I", len(data)) + b"BIN\0" + data)


TWO, FOUR = [(-0.12, 0), (0.12, 0)], [(x, z) for x in (-0.15, 0.15) for z in (-0.4, 0.4)]


def test_legs_are_counted_on_the_mesh(tmp_path):
    for feet, body, legs in ((TWO, (0.4, 0.3), 2), ([*TWO, (0, -0.25)], (0.4, 0.3), 2), (FOUR, (0.4, 1.0), 4), ([(0, 0)], (0.4, 0.3), 2), ([(0, -0.4), (0, 0.4)], (0.3, 1.0), 0), ([], (0.9, 0.9), 0)):
        standing(tmp_path / "a.glb", feet, body)
        assert animate.body.legs(tmp_path / "a.glb") == legs
    (tmp_path / "a.glb").write_bytes(b"no model")
    assert animate.body.legs(tmp_path / "a.glb") == 0


def test_a_bear_on_two_legs_is_no_animal_on_four(film):
    def job(request, folder):
        said = {"route": "clips", "kind": request.get("kind"), "file": "rigged.glb", "clips": [], "scene": [], "warnings": [], "run": request["run"]}
        (folder / "rigged.glb").write_bytes(b"bones")
        (folder / "motion.json").write_text(json.dumps(said | {"asked": {k: v for k, v in request.items() if k != "run"}}))

    asset.make(["a wooden toy bear", "a brown bear walking"], count=1, **film.options)
    standing(film.here / "assets/toy-bear/toy-bear.glb", TWO, (0.4, 0.3))
    standing(film.here / "assets/bear-walking/bear-walking.glb", FOUR, (0.4, 1.0))
    film.job = job
    animate.animate(["toy-bear"], "walks in, waves and dances", say=film.said.append)
    assert film.asked[-1]["kind"] == "biped" and any("it stands on two legs. If not: --subject" in text for text in film.said)
    assert not any("video" in text for text in film.said)

    animate.animate(["bear-walking"], "waves", say=film.said.append)  # the dearer way, with the difference
    assert film.asked[-1]["kind"] == "quadruped" and any("dearer: about $0." in text and "instead of $0." in text for text in film.said)
    animate.animate(["bear-walking"], "waves", subject="a toy robot with two arms", way="clips", say=film.said.append)
    assert film.asked[-1]["kind"] == "biped"  # whatever it was taken for before
    with pytest.raises(UserError, match="this is an animal on four legs"):
        animate.animate(["toy-bear"], "waves", subject="a small dog", way="clips")
    assert len(film.asked) == 5  # that one was refused before a job


def test_a_motion_made_after_its_command_was_closed_is_not_paid_again(film):
    asset.make(["a desk lamp"], name="lamp", **film.options)

    def job(request, folder):
        said = {"route": "code", "kind": "object", "file": "model.glb", "clips": [], "scene": [], "warnings": [], "run": request["run"]}
        (folder / "motion.json").write_text(json.dumps(said | {"asked": {k: v for k, v in request.items() if k != "run"}}))

    def closed(request, folder):
        job(request, folder)
        raise KeyboardInterrupt

    film.job = closed
    with pytest.raises(KeyboardInterrupt):
        animate.animate(["lamp"], "dances")
    film.job, before = job, len(film.asked)
    [lamp] = animate.animate(["lamp"], "dances", say=film.said.append)
    assert len(film.asked) == before and "nothing to pay" in film.said[-1] and lamp.record["motion"]["route"] == "code" and "asked" not in lamp.record["motion"]
    animate.animate(["lamp"], "dances")  # another one is another Job
    animate.animate(["lamp"], "hops")
    assert len(film.asked) == before + 2


def test_a_motion_still_being_made_is_awaited(film, monkeypatch):
    asset.make(["a desk lamp"], name="lamp", **film.options)
    left = {}

    def closed(request, folder):
        left.update(request, folder=folder)
        raise KeyboardInterrupt

    film.job = closed
    with pytest.raises(KeyboardInterrupt):
        animate.animate(["lamp"], "dances")

    def inspect_job(job_id):  # the Job ends while we look
        said = {"route": "code", "kind": "object", "file": "model.glb", "clips": [], "scene": [], "warnings": [], "run": left["run"]}
        said["asked"] = json.loads(film.store.read(f"my-film/runs/{left['run']}/requests.json"))[0]
        del said["asked"]["run"]
        (left["folder"] / "motion.json").write_text(json.dumps(said))
        return SimpleNamespace(status=SimpleNamespace(stage="COMPLETED"))

    monkeypatch.setattr(film.store.api, "inspect_job", inspect_job, raising=False)
    monkeypatch.setattr(animate, "running", lambda place: [SimpleNamespace(id="1", labels={"run": left["run"]}, url="https://job")])
    before = len(film.asked)
    [lamp] = animate.animate(["lamp"], "dances", say=film.said.append)
    assert len(film.asked) == before and lamp.record["motion"]["run"] == left["run"]
    assert any("waiting for it" in line for line in film.said)


def test_a_long_sentence_is_no_file(film):
    said = "a wooden toy doll with a bear head. " + "It stands like a person, both arms straight out to the sides, " * 4 + "empty hands"
    assert len(said) > 280
    [doll] = asset.make([said], **film.options)
    assert doll.chosen["from"] == said and len(doll.name) < 30


def test_odd_files_and_settings_are_refused_before_a_job(film):
    def problem(source, **options):
        with pytest.raises(UserError) as error:
            asset.make([source], **{**film.options, **options})
        return str(error.value)

    Path("phone.jpg").write_bytes(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic")
    Path("page.png").write_bytes(b"<!doctype html>")
    assert "is a HEIC picture" in problem("phone.jpg") and "not a picture" in problem("page.png")
    assert "qualty: preset best has no such setting" in problem("a red ball", settings={"qualty": "fast"})
    assert "a seed is a whole number" in problem("a red ball", settings={"seed": "many"})
    assert "at most 500" in problem("a red ball " * 60)
    asset.make(["a red ball " * 30], name="long", **film.options)  # longer than the name of a file may be
    film.asked.clear()
    folder = film.here / "assets" / "ball"
    folder.mkdir(parents=True)
    (folder / "ball.glb").write_bytes(b"made by hand")
    assert "it would be lost" in problem("a red ball", name="ball") and (folder / "ball.glb").read_bytes() == b"made by hand"
    assert film.asked == [] and place.check_name("Été à la mer") == "ete-a-la-mer"


def test_songs_that_the_recipe_would_refuse(film):
    def problem(lyrics=None, **options):
        with pytest.raises(UserError) as error:
            song.make(lyrics, "calm piano", **{"instrumental": not lyrics, **film.options, **options})
        return str(error.value)

    Path("word.txt").write_bytes("Déjà".encode("latin-1"))
    Path("tags.txt").write_text("[verse]\n\n[chorus]\n")
    Path("notepad.txt").write_bytes(b"\xef\xbb\xbf[verse]\r\nPour the tea\r\n")
    assert "takes: 1 to 4" in problem(count=5) and "duration: 10 to 240" in problem(duration=300) and "bpm: 30" in problem(bpm=500)
    assert "key: such as" in problem(key="H minor") and "UTF-8" in problem("word.txt") and "no words to sing" in problem("tags.txt")
    assert song.read_lyrics("notepad.txt").startswith("[verse]") and film.asked == []


def test_the_numbers_kept_for_a_second_singer_are_given_back(film):
    Path("monday.txt").write_text("[verse]\nPour the tea\n")
    film.job = a_song
    made = song.make("monday.txt", "soft pop", count=3, **film.options)
    assert made.takes == [1, 2, 3] and not made.failed and film.store.folders("my-film/audio/monday/takes")[:3] == ["1", "2", "3"]
    assert not film.store.files("my-film/audio/monday/takes/5/") and "Language of the lyrics: en (--language to choose)." in film.said
