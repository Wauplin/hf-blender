"""What we say, and what we still know, after an edit of a scene that was already rendered."""

import json

from hf_blender.estimate import BORROWED_ERROR, _probed_work, measurements
from hf_blender.render import explain_changes, inspect_shots
from hf_blender.spec import RenderJob, Settings, Shot

INFO = {"frames": [1, 10], "engine": "CYCLES", "width": 1920, "height": 1080}
MEASURED = {"mean_seconds": 2.0, "load": 3.0, "first_overhead": 1.0, "error": 0.05, "vram_mb": 2048}
MEASURED |= {"half_size_ratio": 0.4, "frames": {"1": 2.0}}


class Bucket:
    def __init__(self):
        self.stored = {}

    def read_json(self, path):
        return json.loads(self.stored[path]) if path in self.stored else None

    def files(self, prefix):
        return {path: len(text) for path, text in self.stored.items() if path.startswith(prefix)}

    def frames(self, project, key, files=None):
        return {int(p[-8:-4]) for p in files or self.files(f"{project}/shots/{key}/frames/") if p.endswith(".png")}


def test_an_edit_is_explained_and_keeps_the_measurements(tmp_path):
    scene, store = tmp_path / "scene.py", Bucket()

    def look(code: str, **settings):
        scene.write_text(code)
        shot = Shot(scene, frames=(1, 10), params={"size": 1})
        [found] = inspect_shots(RenderJob("p", [shot], settings=Settings(**settings)), store)
        return found

    first = look("A = 1")
    assert first.before is None and explain_changes([first]) == [] and measurements(first) is None
    # what a probe and a render leave behind
    store.stored[f"{first.folder}/probe.json"] = json.dumps({"flavors": {"t4-small": MEASURED}})
    store.stored[f"{first.folder}/shot.json"] = json.dumps({"info": INFO})
    store.stored |= {f"{first.folder}/frames/{n:04d}.png": "x" for n in range(1, 11)}
    latest = {"key": first.remote["key"], "probe_key": first.remote["key"], "identity": first.identity}
    store.stored["p/latest/scene.json"] = json.dumps(latest)

    same = look("A = 1  # a comment")
    assert same.missing == [] and explain_changes([same]) == [] and _probed_work(same).error == 0.05
    edited = look("A = 2")
    [line] = explain_changes([edited])
    assert "scene.py" in line and "10 older frame(s)" in line
    work = _probed_work(edited)
    assert (work.frames, work.seconds, work.error) == (10, {"t4-small": 2.0}, BORROWED_ERROR)
    assert edited.probe_key == first.remote["key"]  # a second edit still finds them
    heavier = look("A = 2", samples=512)  # other settings: the times say nothing
    assert "samples" in explain_changes([heavier])[0] and measurements(heavier) is None
