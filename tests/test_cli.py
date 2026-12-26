"""What the commands do with their arguments before any job starts."""

import json
from types import SimpleNamespace

import pytest

from hf_scene import cli
from hf_scene.assets import recall_assets
from hf_scene.render import Run, describe, seconds_left
from hf_scene.spec import Shot, UserError, parse_params


class Memory:
    """The two methods of Store that remember, in a dict."""

    def __init__(self):
        self.files = {}

    def read_json(self, path):
        return json.loads(self.files[path]) if path in self.files else None

    def write_json(self, path, data):
        self.files[path] = json.dumps(data)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "scene.py").write_text("def build(ctx):\n    pass\n")
    (tmp_path / "helper.py").write_text("")
    (tmp_path / "bakes").mkdir()
    (tmp_path / "bakes" / "cloth.pc2").write_bytes(b"x")
    return tmp_path


def test_assets_are_given_once(folder, monkeypatch):
    store = Memory()

    def shot(*given: str, project: str = "p", scene: str = "scene.py"):
        result = Shot(folder / scene)
        return result, recall_assets(result, list(given), project, store)

    assert shot()[1] is None
    first, said = shot(str(folder / "bakes"), str(folder / "helper.py"))
    assert said is None
    again, said = shot()
    assert "bakes helper.py" in said and again.files() == first.files()
    assert shot(project="other")[0].assets == shot(scene="helper.py")[0].assets == []
    monkeypatch.chdir(folder)  # another folder, the same files
    assert shot("bakes", "helper.py")[0].files() == first.files()
    (folder / "helper.py").rename(folder / "moved.py")
    with pytest.raises(UserError, match="helper.py is not there"):
        shot()
    with pytest.raises(UserError, match="does not exist"):
        shot("nothing")
    assert shot("none")[0].assets == [] and shot()[1] is None


def test_a_helper_that_was_forgotten_costs_no_job(folder):
    (folder / "scene.py").write_text("import math\nfrom helper import SIZE\n\ndef build(ctx):\n    import looks.neon\n")
    (folder / "looks").mkdir()
    (folder / "looks" / "neon.py").write_text("import deeper\n")
    (folder / "deeper.py").write_text("")

    def give(*assets):
        return recall_assets(Shot(folder / "scene.py"), [str(folder / name) for name in assets], "p", Memory())

    with pytest.raises(
        UserError, match="imports deeper.py, helper.py, looks, .*: use --assets /.*/deeper.py /.*/helper.py /.*/looks$"
    ):
        give()
    with pytest.raises(UserError, match="imports deeper.py, .*: use --assets /.*/helper.py /.*/looks /.*/deeper.py$"):
        give("helper.py", "looks")  # the whole option: it replaces what was given before
    assert give("helper.py", "looks", "deeper.py") is None
    assert recall_assets(Shot(folder / "scene.py"), ["none"], "p", Memory()) is None


def test_what_a_script_can_do_without_is_no_forgotten_helper(folder):
    (folder / "random.py").write_text("")  # Blender has its own
    (folder / "extra.py").write_text("")
    (folder / "numpy").mkdir()
    (folder / "numpy" / "points.npy").write_bytes(b"")  # a folder, not a module
    code = "import random, numpy\ntry:\n    import extra\nexcept ImportError:\n    extra = None\n"
    (folder / "scene.py").write_text(code)
    assert recall_assets(Shot(folder / "scene.py"), [], "p", Memory()) is None
    (folder / "scene.py").write_text(code.replace("ImportError", "KeyError"))
    with pytest.raises(UserError, match="imports extra.py,"):
        recall_assets(Shot(folder / "scene.py"), [], "p", Memory())


def test_finish_takes_your_own_file(folder):
    (folder / "my_step.py").write_text("def ending(context):\n    return {}\n")
    finish, files = cli.make_finish(f"{folder}/my_step.py:ending")
    assert finish.function == "own_finish.my_step:ending"
    assert files == {"code/own_finish/my_step.py": folder / "my_step.py"}
    assert cli.make_finish("loop")[0].function.endswith("loop:loop")
    assert cli.make_finish("package.module:function") == (cli.Finish("package.module:function"), {})
    for wrong in (f"{folder}/my_step.py:other", f"{folder}/absent.py:ending", "looop"):
        with pytest.raises(UserError):
            cli.make_finish(wrong)


def test_prints_and_warnings_are_told_once():
    run, told = Run(None, "p", "r", {}), []
    known = {"a": {"info": {"warnings": ["cloth without a bake: skirt"]}}, "b": {"info": None}}
    run.tell(known, told.append)
    opened = {"a": {**known["a"], "printed": ["12 petals"]}, "b": {"info": {}, "printed": []}}
    run.tell(opened, told.append)
    run.tell(opened, told.append)
    assert len(told) == 2 and "a has cloth without a bake: skirt" in told[0] and "hf scene bake" in told[0]
    assert told[1] == "a | 12 petals"


def test_time_left_counts_the_processes_that_are_there():
    frames = {"known": True, "total": 60, "done": 10}
    shots = {"a": {"timings": {"1": {"seconds": 11.0}, "2": {"seconds": 13.0}}}, "b": {"timings": {}}}
    state = {"stage": "rendering", "frames": frames, "shots": shots, "workers": [{"alive": True}, {"alive": False}]}
    assert seconds_left(state) == 600
    assert seconds_left({**state, "workers": []}) is None


def test_what_is_rendered_is_said_with_what_looks_wrong():
    info = {"frames": [1, 300], "own_range": [1, 120], "engine": "CYCLES", "width": 960, "height": 540}
    info |= {"samples": 64, "percentage": 50, "camera": "Close"}
    asked = {"frames": [1, 300], "only": None, "settings": {}}
    line, small, outside = describe({"hero": (asked, info)})
    assert line == "hero: frames 1-300, 960x540, Cycles, 64 samples, camera Close"
    assert (
        "50%" in small and "--size 1920x1080" in small and "300 are outside of the range of the scene, 1-120" in outside
    )
    asked = {"frames": None, "only": [7], "settings": {"scale": 50}}
    assert describe({"hero": (asked, info)}) == ["hero: frame 7, 960x540, Cycles, 64 samples, camera Close"]
    old = {
        key: info[key] for key in ("frames", "engine", "width", "height", "samples")
    }  # an earlier version of the info
    film = {f"s{n}": ({**asked, "only": None}, old) for n in range(9)}
    assert describe(film) == ["9 shots: 960x540, Cycles, 64 samples"]


def test_only_the_frames_of_the_run_are_downloaded():
    paths = {f"p/shots/a-1/frames/{n:04d}.png": 9 for n in range(1, 9)}
    job = {"shots": [{"name": "a", "frames": [2, 4], "only": None}]}
    fetched = {}
    store = SimpleNamespace(
        files=lambda prefix: paths, run_file=lambda *_: job, read_json=lambda _: None, url=lambda path: f"hf://{path}"
    )
    store.fetch = lambda files: fetched.update(files) or sorted(files.values())
    run = Run(store, "p", "r", {"shots": {"a": "a-1"}})
    assert [path.as_posix() for path in run.download_frames("here")] == [f"here/000{n}.png" for n in (2, 3, 4)]
    assert run.frame_folders() == {"a": "hf://p/shots/a-1/frames"}


@pytest.mark.parametrize("text", ["{", "[1]", "3"])
def test_params_are_a_json_object_for_every_command(text):
    with pytest.raises(UserError, match="--params"):
        parse_params(text)
    assert parse_params('{"cap": "red"}') == {"cap": "red"}


def test_versions_of_a_video_side_by_side(tmp_path, monkeypatch):
    from hf_scene import cli
    from hf_scene.spec import Finish, UserError

    scene = tmp_path / "wall.py"
    scene.write_text("def build(ctx):\n    ctx.params['height']\n")
    monkeypatch.setattr(cli, "Store", lambda: None)
    monkeypatch.setattr(cli, "recall_assets", lambda *rest: "the same assets")
    said = []
    monkeypatch.setattr(cli, "say", said.append)

    def parse(*words):
        return cli.build_parser().parse_args(["render", *words])

    args = parse(str(scene), "--vary", "height=1,2.5", "--params", '{"day": 3}')
    job = cli.make_job(args)
    assert [(shot.name, shot.params) for shot in job.shots] == [("wall-height-1", {"day": 3, "height": 1}), ("wall-height-2-5", {"day": 3, "height": 2.5})]
    assert job.project == "wall" and said == ["the same assets"]
    assert cli.side_by_side(Finish(), args).function == "hf_scene.remote.sheet:film"
    assert cli.side_by_side(Finish("own:step"), args).function == "own:step"
    assert cli.side_by_side(Finish(), parse(str(scene))).function == Finish.function
    with pytest.raises(UserError, match="never reads"):
        cli.make_job(parse(str(scene), "--vary", "width=1,2"))
    with pytest.raises(UserError, match="one scene"):
        cli.make_job(parse(str(scene), str(scene), "--vary", "height=1,2"))
