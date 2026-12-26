"""`hf scene image`: sizes, names, which GPUs, the price, the files. No network, no Blender."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf_scene.images import cli, make, plan, poster
from hf_scene.images.pictures import (
    DEFAULTS,
    Request,
    check_params,
    expand,
    lookup,
    parse_variants,
    shape_aware,
    title_of,
    to_shots,
)
from hf_scene.images.sizes import LARGEST, parse_size, parse_sizes
from hf_scene.render import inspect_shots
from hf_scene.spec import RenderJob, Settings, Shot, UserError
from hf_scene.store import Store

# ---- sizes


@pytest.mark.parametrize(
    "text, name, pixels, dpi",
    [
        ("4k", "4k", (3840, 2160), None),
        ("Square", "square", (2160, 2160), None),
        ("story", "story", (2160, 3840), None),
        ("16:9", "16x9", (3840, 2160), None),
        ("2.35:1", "2-35x1", (5076, 2160), None),
        ("1200x630", "1200x630", (1200, 630), None),
        ("a3", "a3", (3508, 4961), 300),
        ("a3-wide", "a3-wide", (4961, 3508), 300),
        ("a1@150", "a1-150dpi", (3508, 4967), 150),
        ("letter", "letter", (2550, 3300), 300),
    ],
)
def test_a_size_by_name(text, name, pixels, dpi):
    size = parse_size(text)
    assert (size.width, size.height) == pixels and size.dpi == dpi
    assert expand(Request(["a.py"], size=text))[0].name == f"a-{name}"


@pytest.mark.parametrize("text", ["a0", "huge", "10:1", "0:1", "8x8", f"{LARGEST + 1}x100", "a1@600"])
def test_a_size_that_cannot_be(text):
    with pytest.raises(UserError, match="size|sides"):
        parse_size(text)
    assert parse_sizes(None) == []


# ---- which pictures


def names(**asked) -> list[str]:
    known = asked.pop("known", None)
    return [picture.name for picture in expand(Request(**{"scenes": ["Can_v2.py"], **asked}), known)]


def test_words_are_drawn_on_the_frame_of_the_plain_picture():
    asked = {"scenes": ["can.py"], "vary": ["cap=red,blue"], "size": "square"}
    plain, words = expand(Request(**asked)), expand(Request(**asked, text="Hello"))
    assert [one.folder for one in words] == [one.folder for one in plain] == [one.name for one in plain]
    twice = expand(Request(["can.py"], vary=["cap=red,red"], text="Hello"))  # two pictures never write in one folder
    assert [one.folder for one in twice] == ["can-red", ""] and twice[1].name == "can-red-text-2"


def test_a_name_holds_what_was_asked_and_no_more():
    assert names() == ["can-v2"]
    assert names(size="square") == ["can-v2-square"]
    assert names(vary=["flavour=lemon,lime", "cap=1,2"], size="4k") == [
        "can-v2-lemon-cap-1-4k",
        "can-v2-lemon-cap-2-4k",
        "can-v2-lime-cap-1-4k",
        "can-v2-lime-cap-2-4k",
    ]
    assert names(at="60,1", camera="Front,Side") == [f"can-v2-{c}-{n}" for c in ("front", "side") for n in ("0001", "0060")]  # fmt: skip
    assert names(size="a3", transparent="shadow") == ["can-v2-cutout-a3"]
    assert names(transparent="clean", settings=Settings(color_depth=16)) == ["can-v2-clean-16bit"]
    assert names(text="Hello") == ["can-v2-text"]
    assert names(vary=["v=a,a,a-2"]) == ["can-v2-a", "can-v2-a-2", "can-v2-a-2-2"]
    assert names(scenes=["contact.py"]) == ["contact-2"]  # contact.jpg is the page with all of them
    long = names(vary=["flavour=" + "y" * 60 + "," + "y" * 61], size="a3")
    assert all(len(name) <= 40 for name in long) and len(set(long)) == 2
    with pytest.raises(UserError, match="at most 200"):
        names(at=",".join(map(str, range(201))))


def test_the_scene_of_init_has_the_name_of_its_folder(tmp_path):
    assert title_of(tmp_path / "My Lamp" / "scene.py") == "my-lamp" and title_of("a/can.py") == "can"


def test_variants_are_json_or_words():
    assert parse_variants([]) == [{}]
    assert parse_variants(["on=true,false"]) == [{"on": True}, {"on": False}]
    assert parse_variants(['text=["a, b", "c"]']) == [{"text": "a, b"}, {"text": "c"}]
    [first] = expand(Request(["a.py"], vary=["cap=red"], params={"cap": "blue", "n": 3}))
    assert first.params == {"cap": "red", "n": 3}
    for wrong in (["cap"], ["cap="], ["cap=,"], ["cap=[]"], ["a b=1"], ["cap=1", "cap=2"], ["cap=[1,"]):
        with pytest.raises(UserError, match="--vary"):
            parse_variants(wrong)


def test_a_name_that_the_scene_never_reads_is_not_paid(tmp_path):
    scene, helper = tmp_path / "can.py", tmp_path / "looks.py"
    scene.write_text("def build(ctx):\n    ctx.params.get('colour', 'red')\n    ctx.params['cap']\n")
    helper.write_text("def look(params):\n    return params.get('mood')\n")

    def ask(source=scene, assets=(), **asked):
        check_params(source, Request([source], assets=list(assets), **asked))

    ask(vary=["colour=red,blue"], params={"cap": 1})
    ask(vary=["mood=calm,wild"], assets=[helper])
    with pytest.raises(UserError, match="--vary color: can.py never reads .*'color'.*It reads: cap, colour."):
        ask(vary=["color=red,blue"])
    with pytest.raises(UserError, match="--params mood: can.py never reads"):
        ask(params={"mood": 1})
    with pytest.raises(UserError, match="a .blend has no parameters.*--blend"):
        ask(tmp_path / "robot.blend", vary=["colour=red,blue"])
    scene.write_text("def build(ctx):\n    for name, value in ctx.params.items():\n        print(name)\n")
    ask(vary=["anything=1,2"])


def test_helpers_in_a_folder_are_read_too(tmp_path):
    scene = tmp_path / "can.py"
    scene.write_text("from lib import look\n\ndef build(ctx):\n    ctx.params['cap']\n")
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "look.py").write_text("def look(ctx):\n    return ctx.params['mood'], ctx.width\n")
    check_params(scene, Request([scene], assets=[tmp_path / "lib"], vary=["mood=calm,wild"]))
    assert shape_aware(scene, [tmp_path / "lib"]) and not shape_aware(scene, [])


def test_a_scene_is_opened_with_the_first_variant(tmp_path):
    asked = Request([tmp_path / "can.py"], camera="all", vary=["cap=red,blue"], params={"mood": "calm"})
    opened = lookup(tmp_path / "can.py", asked)
    assert opened.params == {"mood": "calm", "cap": "red"}
    # and with the size and the samples of a picture: what the scene then says makes the price
    assert opened.defaults().items() >= DEFAULTS.items()
    assert lookup(tmp_path / "can.blend", asked).picture == {"lookup": True}


def test_cameras_of_a_blend():
    robot = Path("robot.blend")
    known = {robot: {"cameras": ["Front", "Side view"], "current": 48}}
    pictures = expand(Request([robot], camera="all"), known)
    assert [(p.name, p.camera, p.frame) for p in pictures] == [
        ("robot-front", "Front", 48),
        ("robot-side-view", "Side view", 48),
    ]
    assert expand(Request([robot], camera="front"), known)[0].camera == "Front"
    with pytest.raises(UserError, match="no camera 'Top'. It has: Front, Side view"):
        expand(Request([robot], camera="Top"), known)
    with pytest.raises(UserError, match="no camera. Add one"):
        expand(Request([robot], camera="all"), {robot: {"cameras": []}})


@pytest.mark.parametrize(
    "asked, said",
    [
        ({"scenes": []}, "Give a scene"),
        ({"format": "bmp"}, "Unknown format"),
        ({"transparent": "yes"}, "--transparent yes"),
        ({"transparent": "shadow", "format": "jpg"}, "no transparency"),
        ({"settings": Settings(color_depth=16), "format": "webp"}, "8 bits"),
        ({"text": "Hello", "format": "exr"}, "8-bit"),
    ],
)
def test_what_does_not_go_together(asked, said):
    with pytest.raises(UserError, match=said):
        Request(**{"scenes": ["a.py"], **asked}).validate()


# ---- the shots


@pytest.fixture
def scene(tmp_path):
    path = tmp_path / "can.py"
    path.write_text("def build(ctx):\n    pass\n")
    return path


def shots_of(scene, **asked) -> list[Shot]:
    request = Request([scene], **asked)
    return to_shots(expand(request), request)


def test_a_script_starts_from_the_look_of_a_picture(scene):
    [shot] = shots_of(scene)
    assert shot.remote(Settings())["defaults"] == {**shot.remote(Settings())["defaults"], **DEFAULTS}
    blend = scene.with_suffix(".blend")
    blend.write_bytes(b"BLENDER")
    [shot] = shots_of(blend)
    assert "samples" not in shot.remote(Settings())["defaults"] and "defaults" not in shot.picture


def test_the_same_random_numbers_in_every_size(scene):
    seeds = {shot.remote(Settings())["seed"] for shot in shots_of(scene, size="square,a3", vary=["n=1,2"])}
    assert seeds == {"can"} and "seed" not in Shot(scene).remote(Settings())


def test_a_script_that_reads_the_shape_frames_it_itself(scene):
    assert not shape_aware(scene, []) and all(shot.picture["keep"] for shot in shots_of(scene, size="square,story"))
    scene.write_text("def build(ctx):\n    wide = ctx.width > ctx.height\n")
    assert shape_aware(scene, []) and not any("keep" in shot.picture for shot in shots_of(scene, size="square"))
    scene.write_text("def build(ctx):\n    pass  # ctx.width\n")
    assert not shape_aware(scene, [])


# ---- time and price


def row(**changed) -> dict:
    """A draft, as images.json says it."""
    found = {"name": "can", "source": "can.py", "subject": "s", "engine": "CYCLES", "width": 1280, "height": 720}
    found |= {"samples": 64, "noise": 0, "seconds": 1.2, "sampling_seconds": 1.0, "flavor": "t4-small", "load": 4}
    return found | {"vram_mb": 900, "camera": "Camera", "own": {}} | changed


def test_a_finished_picture_from_the_time_of_a_draft(scene, store):
    _, [shot] = prepared(scene, store)
    look = plan.look_of(shot, [])
    assert look == plan.Look("cycles", 3840, 2160, 256, 0)
    seconds = plan.expected_seconds(row(), look)  # 9 times the pixels, 4 times the samples
    assert 36 < seconds < 40
    assert plan.expected_seconds(row(), plan.Look("cycles", 1280, 720, 64, 0)) == 1.2
    assert plan.Look("cycles", 1, 1, 4096, 0.02).usual_samples == plan.NOISE_SAMPLES
    assert plan.look_of(prepared(scene, store, size="square", draft=True)[1][0], []) == plan.Look(
        "cycles", 720, 720, 64
    )


def test_a_time_is_still_used_after_a_change_but_trusted_less(scene, store):
    _, [shot] = prepared(scene, store)
    exact = row(subject=plan.subject(shot.remote))
    assert plan.work_of(shot, []).error == plan.GUESSED
    known, changed = plan.work_of(shot, [exact]), plan.work_of(shot, [row()])
    assert known.seconds == changed.seconds and known.error < changed.error < plan.GUESSED
    assert not plan.work_of(shot, [row(source="other.py")]).measured
    assert not plan.work_of(shot, [row(engine="BLENDER_EEVEE")]).measured


class Folder(Store):
    """A folder is the bucket, and these are the GPUs."""

    PRICES = {"t4-small": (0.0067, "16 GB"), "l4x1": (0.0133, "24 GB"), "rtx-pro-6000": (0.0458, "96 GB")}

    def __init__(self, root):
        self.root = root
        gpus = [
            SimpleNamespace(
                name=name,
                unit_cost_usd=price,
                accelerator=SimpleNamespace(model=name, vram=vram),
                availability="available",
                cpu="8 vCPU",
                ram="30 GB",
            )
            for name, (price, vram) in self.PRICES.items()
        ]
        self.api = SimpleNamespace(list_jobs_hardware=lambda: gpus)

    def files(self, prefix=""):
        found = {p.relative_to(self.root).as_posix(): p.stat().st_size for p in self.root.rglob("*") if p.is_file()}
        return {path: size for path, size in found.items() if path.startswith(prefix)}

    def folders(self, prefix=""):
        folder = self.root / prefix
        return sorted(p.name for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []

    def read(self, path):
        return (self.root / path).read_bytes() if (self.root / path).is_file() else None

    def add(self, path: str, data) -> None:
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())


@pytest.fixture
def store(tmp_path):
    return Folder(tmp_path / "bucket")


def prepared(scene, store, known=None, **asked):
    request = Request([scene], **asked)
    return make.prepare(request, expand(request, known), "can", known or {}, store)


def price(scene, store, seen=(), flavor=None, workers=None, **asked) -> plan.Price:
    job, shots = prepared(scene, store, **asked)
    found = plan.price(job, shots, store, list(seen), flavor, workers)
    assert not found.option or job.fleet == found.option.fleet
    return found


def test_a_draft_goes_to_a_small_gpu_and_a_heavy_picture_to_a_fast_one(scene, store):
    draft = price(scene, store, draft=True)
    assert draft.option.fleet[0][0] in ("t4-small", "l4x1") and draft.option.price < 0.03
    assert "rule of thumb" in draft.text and "--draft" not in draft.text
    heavy = price(scene, store, seen=[row(seconds=50, sampling_seconds=48)])
    assert heavy.option.fleet == [("rtx-pro-6000", 1)] and "from the times of its pictures" in heavy.text
    assert heavy.to_dict()["max_usd"] >= heavy.to_dict()["usd"] > 0
    chosen = price(scene, store, flavor="l4x1", workers=2, size="square,story,4k")
    assert chosen.option.fleet == [("l4x1", 2)]
    with pytest.raises(UserError, match="No speed data"):
        price(scene, store, flavor="h100")


def test_a_price_above_the_cap_is_refused_with_what_to_change(scene, store):
    asked = {"size": "8k", "settings": Settings(samples=4096)}
    seen = [row(seconds=30, sampling_seconds=29)]
    _, shots = prepared(scene, store, **asked)
    found = price(scene, store, seen=seen, **asked)
    with pytest.raises(UserError, match=r"Not launched: 1 picture .*--samples 512 instead of 4096.*--max-usd \d+"):
        plan.check(found, 0.5, shots, seen)
    plan.check(found, 1000, shots, seen)
    small = price(scene, store, seen=[row()])
    with pytest.raises(UserError, match=r"--max-usd 0\.\d+\."):
        plan.check(small, 0.01, prepared(scene, store)[1], [row()])


# ---- what is there already


def finished(store, shots, run="r1") -> None:
    for shot in shots:
        store.add(f"{shot.folder}/frames/{shot.remote['only'][0]:04d}.png", b"x")
        store.add(f"{shot.folder}/shot.json", {**shot.remote, "info": {"frames": [1, 1]}})
    rows = [
        row(name=shot.remote["name"], subject=plan.subject(shot.remote), params=shot.remote["params"]) for shot in shots
    ]
    meta = {"run": run, "actual": {"status": "done", "result": {"images": rows}}}
    store.add(f"can/runs/{run}/run.json", meta)


def test_what_is_a_new_picture(scene, store):
    def key(**asked) -> str:
        return prepared(scene, store, **asked)[1][0].remote["key"].rsplit("-", 1)[1]

    assert (
        len({key(), key(format="webp"), key(format="jpg"), key(text="Hello")}) == 1
    )  # files made from the same render
    assert len({key(), key(draft=True), key(transparent="shadow"), key(transparent="clean"), key(format="exr")}) == 5
    assert Shot(scene).key(Settings()).rsplit("-", 1)[1] != key()  # a frame of a video is another thing


def test_a_finished_picture_is_not_paid_twice(scene, store):
    finished(store, prepared(scene, store, size="square")[1])
    again = price(scene, store, size="square")
    assert again.option is None and "nothing to render" in again.text and again.to_dict()["usd"] == 0
    more = price(scene, store, size="square,story")
    assert more.pictures == 1


def test_an_earlier_run_gives_the_times_and_spares_the_check(scene, store):
    _, shots = prepared(scene, store, draft=True)
    finished(store, shots)
    seen = plan.records(store, "can", {"can.py"})
    assert [found["name"] for found in seen] == ["can"] and plan.records(store, "can", {"x.py"}) == []
    _, [shot] = prepared(scene, store)
    info = make.info_from(seen, shot)
    assert info["frames"] == [1, 1] and (info["width"], info["samples"], info["engine"]) == (3840, 256, "CYCLES")
    scene.write_text("def build(ctx):\n    print()\n")
    assert make.info_from(seen, prepared(scene, store)[1][0]) is None  # changed: it is checked before a GPU starts


def test_a_value_or_a_camera_never_seen_is_checked_before_a_gpu_starts(scene, store):
    scene.write_text("def build(ctx):\n    ctx.params['flavour']\n")
    finished(store, prepared(scene, store, vary=["flavour=lemon"], draft=True)[1])
    seen = plan.records(store, "can", {"can.py"})
    _, shots = prepared(scene, store, vary=["flavour=lemon,lmie"])
    assert [make.info_from(seen, shot) is not None for shot in shots] == [True, False]
    [other] = prepared(scene, store, vary=["flavour=lemon"], camera="Side")[1]
    assert make.info_from(seen, other) is None
    assert plan.work_of(shots[1], seen).measured  # the price still comes from the draft


def test_a_blend_opened_once_says_its_size_and_cameras(scene, store):
    blend = scene.with_suffix(".blend")
    blend.write_bytes(b"BLENDER")
    own = {"engine": "eevee", "width": 1000, "height": 500, "samples": 16, "noise_threshold": 0}
    said = {"cameras": ["Front"], "current": 7, "own": own}
    info = {"picture": said, "frames": [1, 250], "camera": "Front", "warnings": [], "fps": 24}
    request = Request([blend])
    [shot] = inspect_shots(RenderJob(project="can", shots=[lookup(blend, request)]), store)
    store.add(f"{shot.folder}/shot.json", {**shot.remote, "info": info})
    known = make.open_scenes(request, "can", store, pytest.fail)
    assert known[blend]["cameras"] == ["Front"]
    _, [shot] = prepared(blend, store, known)
    assert (shot.info["width"], shot.info["engine"], shot.info["samples"]) == (1000, "BLENDER_EEVEE", 16)
    assert shot.remote["only"] == [7]


def test_the_record_next_to_the_pictures(tmp_path):
    path = tmp_path / "images.json"
    assert make.keep_record(path, [{"file": "a.png", "params": {}}, {"file": "b.png", "params": {}}], "r1") == []
    [said] = make.keep_record(path, [{"file": "a.png", "params": {"cap": "red"}}], "r2")
    assert said.startswith("a.png replaced what was made with {}") and "--vary" in said
    kept = {one["file"]: one["run"] for one in json.loads(path.read_text())["images"]}
    assert kept == {"a.png": "r2", "b.png": "r1"}


# ---- words


def test_words_or_a_poster(tmp_path):
    data, fonts = poster.read("Night market|Every Friday")
    assert data["text"] == [{"style": "title", "text": "Night market", "detail": "Every Friday"}] and not fonts
    (tmp_path / "mine.ttf").write_bytes(b"")
    path = tmp_path / "poster.toml"
    path.write_text('[fonts]\ndisplay = "mine.ttf"\n[[text]]\ntext = "Hi"\nsize = 90\n')
    data, fonts = poster.read(str(path))
    assert data["text"][0]["size"] == 90 and list(fonts) == ["mine.ttf"]
    path.write_text('[[text]]\ntext = "Hi"\nat = 3\n')
    with pytest.raises(UserError, match="a picture has no time"):
        poster.read(str(path))
    path.write_text('[[text]]\ntext = "Hi"\nonly = ["huge"]\n')
    with pytest.raises(UserError, match="only = .'huge'"):
        poster.read(str(path))
    for wrong, said in ((str(tmp_path / "no.toml"), "no such file"), ("word " * 60, "poster.toml")):
        with pytest.raises(UserError, match=said):
            poster.read(wrong)


def test_a_text_for_some_sizes_only():
    data = {"text": [{"text": "a", "only": ["16:9", "a3"]}, {"text": "b"}], "palette": "paper"}

    def shown(size):
        return [one["text"] for one in poster.texts_of(data, size)[0]["text"]]

    assert shown("16x9") == ["a", "b"] == shown(None) and shown("story") == ["b"] == shown("")


def test_a_poster_is_drawn_on_the_picture(tmp_path):
    np, image = pytest.importorskip("numpy"), pytest.importorskip("PIL.Image")
    pytest.importorskip("cv2")
    data, _ = poster.read("Night market|Every Friday")

    def drawn(background: str):
        image.new("RGB", (540, 760), background).save(tmp_path / "master.png")
        found = np.asarray(poster.draw(tmp_path / "master.png", data, {"size": "a3"}, tmp_path)).astype(int)
        assert (abs(found[600:] - found[-1, -1]) <= 1).all()  # the words are at the top, and nothing else moved
        return found[:380].mean(axis=2)

    light, dark = drawn("#b8c4cc"), drawn("#202833")
    assert light.min() < 40 and light.max() < 210  # dark words, without a shadow
    assert dark.max() > 230 and (dark < 30).sum() == 0


# ---- the command


def options(*typed) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers()

    def command(name, function, help):
        added = commands.add_parser(name, help=help)
        added.set_defaults(run=function)
        return added

    cli.add_image_command(command)
    args = parser.parse_args(["image", *typed])
    args.typed = " ".join(["hf scene image", *typed])
    return args


def test_what_is_typed_reaches_the_api(monkeypatch):
    asked = {}

    def render_images(scenes, **given):
        asked.update(given, scenes=scenes)
        raise UserError("enough")

    monkeypatch.setattr(cli, "render_images", render_images)
    for typed in (["--transparent", "can.py"], ["can.py", "--transparent"]):
        with pytest.raises(UserError, match="enough"):
            cli.cmd_image(options(*typed, "--vary", "a=1", "--params", '{"b": 2}'))
        assert asked["scenes"] == ["can.py"] and asked["transparent"] == "shadow"
        assert asked["vary"] == ["a=1"] and asked["params"] == {"b": 2}
    known = make.render_images.__kwdefaults__
    assert set(asked) - {"scenes"} <= set(known)
    for typed in (["can.py", "--params", "{"], ["can.py", "--params", "[1]"], ["can.py", "--transparent", "yes"]):
        with pytest.raises(UserError, match="--params|--transparent yes"):
            cli.cmd_image(options(*typed))


def test_no_gpu_is_not_a_number_of_gpus(scene, store):
    with pytest.raises(UserError, match="--workers 0"):
        make.render_images(scene, workers=0, store=store)


def test_what_is_said_after(scene, store):
    images = [{**row(), "path": "out/images/can.png", "bytes": 2_500_000, "dpi": 300, "reused": False}]
    images[0]["cutout"] = {"mode": "shadow", "removed": ["Floor"]}
    run = SimpleNamespace(meta={"actual": {"cost_usd": 0.0461, "time_s": 34}}, url="hf://b/x", project="can", id="r")
    before = price(scene, store)
    result = make.Result(images, run, price=before, finished=before, link="https://link")
    said = cli.text_of(result, options("can.py", "--draft"))
    assert "out/images/can.png  1280x720 (300 dpi), 2.5 MB\n" in said and "only the shadow stays: Floor" in said
    assert "34s, $0.046 (said before: about $" in said and said.endswith("\n  hf scene image can.py")
    result.wait_s = 51.2
    assert "51s, $0.046" in cli.text_of(result, options("can.py"))
    detached = cli.text_of(result, options("can.py", "--draft", "--detach"))
    assert "hf buckets sync hf://b/x/out out/images/draft" in detached
    assert result.to_dict()["images"] == images and result.files == [Path("out/images/can.png")]


def test_the_command_of_the_finished_pictures_has_a_cap_that_they_fit_in(scene, store):
    option = price(scene, store).option
    typed = "hf scene image can.py --vary a=1,2 --draft --max-usd 0.2 --project can"
    option.cost_p90 = 0.39
    assert cli.finished_command(typed, 0.2, option) == "hf scene image can.py --vary a=1,2 --project can --max-usd 0.47"
    assert cli.finished_command(typed.replace("usd 0.2", "usd=0.2"), 0.2, option).count("--max-usd") == 1
    cap = float(cli.finished_command(typed, 0.2, option).split()[-1])
    plan.check(plan.Price(option, 1, ""), cap, [], [])  # not refused
    option.cost_p90 = 1.3
    assert cli.finished_command("hf scene image can.py --draft", 1, option) == "hf scene image can.py --max-usd 2"  # above the usual cap
    option.cost_p90 = 0.1
    assert cli.finished_command(typed, 0.2, option) == typed.replace(" --draft", "")
    assert cli.finished_command(typed, 0.2, None) == typed.replace(" --draft", "")


MANY = "square,story,4k,800x600,900x600,1000x600,1100x600,1200x600,1300x600"


@pytest.mark.parametrize("sizes, seconds", [("square", 3), ("square,story,4k", 3), (MANY, 3), (MANY, 12), (MANY, 40)])
def test_the_cap_after_a_draft_fits_whenever_the_finished_pictures_are_launched(scene, store, monkeypatch, sizes, seconds):
    """A clock minute is paid whole: launched at second 40, the same nine pictures cost up to twice what they cost at second 5."""
    seen = [row(seconds=seconds, sampling_seconds=seconds * 0.8, flavor="rtx-pro-6000")]
    job, shots = prepared(scene, store, size=sizes)
    later = plan.price(job, shots, store, seen, None, None, later=True)
    cap = plan.enough(later.option)
    for second in range(0, 60, 5):
        monkeypatch.setattr(plan.time, "time", lambda second=second: 1.8e9 + second)
        found = plan.price(job, shots, store, seen, None, None, max_usd=cap)
        assert found.option.cost_p90 <= cap, second
        plan.check(found, cap, shots, seen)  # not refused
        assert found.option.price <= later.option.cost_p90 * 1.2


def test_a_picture_of_a_film_belongs_to_its_project(tmp_path):
    from hf_scene.images.make import project_of

    (tmp_path / "Toy Film" / "shots").mkdir(parents=True)
    assert project_of(tmp_path / "Toy Film" / "poster.py") == "poster"
    (tmp_path / "Toy Film" / "film.toml").touch()
    assert {project_of(tmp_path / "Toy Film" / name) for name in ("poster.py", "shots/a.py")} == {"toy-film"}


def test_a_script_with_an_orthographic_camera_keeps_its_scale(tmp_path):
    from hf_scene.images.pictures import to_shots

    plan, view = tmp_path / "plan.py", tmp_path / "view.py"
    plan.write_text("def build(ctx):\n    camera.type = 'ORTHO'\n")
    view.write_text("def build(ctx):\n    camera.lens = 50  # not 'ORTHO'\n")
    request = Request([plan, view], size="square")
    assert [shot.picture["keep"] for shot in to_shots(expand(request), request)] == ["perspective", True]
    assert all("keep" not in shot.picture for shot in to_shots(expand(Request([plan])), Request([plan])))


def test_small_pictures_share_gpus():
    from hf_scene.images.plan import MOST_GPUS, most_gpus
    from hf_scene.planner import ShotWork

    def work(load, seconds):
        return ShotWork("a", 1, "CYCLES", 0.4, {"l4x1": seconds, "rtx-pro-6000": seconds / 3}, load, 1.0, 0.1)

    assert most_gpus([work(6, 1.5)] * 75) == 19  # 75 maps: 7.5 s each
    assert most_gpus([work(6, 1.5)] * 6) == 4 and most_gpus([work(6, 1.5)]) == 1
    assert most_gpus([work(20, 180)] * 12) == 12 and most_gpus([work(20, 180)] * 90) == MOST_GPUS


def test_stills_of_the_same_project_are_no_records(monkeypatch):
    from hf_scene.images import plan

    row = {"source": "can.py", "seconds": 3}
    runs = [{"actual": {"result": {"images": images}}} for images in ([row, {"source": "other.py", "seconds": 1}], ["can-0001.jpg"], None)]
    monkeypatch.setattr(plan, "list_runs", lambda *rest: [*runs, {"actual": None}])
    assert plan.records(None, "can", {"can.py"}) == [row]
