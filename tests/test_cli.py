"""What the commands do with their arguments before any job starts."""

import json

import pytest

from hf_blender import cli
from hf_blender.assets import recall_assets
from hf_blender.render import Run, seconds_left
from hf_blender.spec import Shot, UserError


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
    assert len(told) == 2 and "a has cloth without a bake: skirt" in told[0] and "hf blender bake" in told[0]
    assert told[1] == "a | 12 petals"


def test_time_left_counts_the_processes_that_are_there():
    frames = {"known": True, "total": 60, "done": 10}
    shots = {"a": {"timings": {"1": {"seconds": 11.0}, "2": {"seconds": 13.0}}}, "b": {"timings": {}}}
    state = {"stage": "rendering", "frames": frames, "shots": shots, "workers": [{"alive": True}, {"alive": False}]}
    assert seconds_left(state) == 600
    assert seconds_left({**state, "workers": []}) is None
