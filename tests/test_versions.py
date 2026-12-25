"""What becomes of finished frames and measurements when a scene, or this package, changes. A folder is the bucket."""

import json
from types import SimpleNamespace

import pytest

from hf_blender import estimate, measure, sizes, spec, versions
from hf_blender.estimate import AllRendered, Goal, prepare
from hf_blender.render import inspect_shots
from hf_blender.spec import RenderJob, Settings, Shot, UserError
from hf_blender.store import Store


class Folder(Store):
    def __init__(self, root):
        self.root = root
        gpu = SimpleNamespace(model="T4", vram="16 GB")
        t4 = SimpleNamespace(name="t4-small", unit_cost_usd=0.4 / 60, accelerator=gpu, availability="available")
        t4.cpu, t4.ram = "4 vCPU", "15 GB"
        cpu = SimpleNamespace(name="cpu-upgrade", unit_cost_usd=0.0005, accelerator=None, availability="available")
        cpu.cpu, cpu.ram = "8 vCPU", "32 GB"
        self.api = SimpleNamespace(list_jobs_hardware=lambda: [t4, cpu])

    def files(self, prefix=""):
        found = [p for p in self.root.rglob("*") if p.is_file()]
        paths = {p.relative_to(self.root).as_posix(): p.stat().st_size for p in found}
        return {path: size for path, size in paths.items() if path.startswith(prefix)}

    def folders(self, prefix=""):
        folder = self.root / prefix
        return sorted(p.name for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []

    def read(self, path):
        return (self.root / path).read_bytes() if (self.root / path).is_file() else None

    def upload(self, files):
        for path, content in files.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(content if isinstance(content, bytes) else content.read_bytes())


INFO = {"frames": [1, 10], "engine": "CYCLES", "width": 640, "height": 360, "samples": 32, "fps": 24}
MEASURED = {
    "range": [1, 10],
    "frames": {"1": 2.0, "10": 2.0},
    "mean_seconds": 2.0,
    "error": 0.02,
    "first_overhead": 1.0,
}
MEASURED |= {"half_size_ratio": 0.28, "half_samples_ratio": 0.6, "vram_mb": 900, "ram_mb": 900, "load": 2.0}


@pytest.fixture
def world(tmp_path, monkeypatch):
    package = tmp_path / "package"
    (package / "kit").mkdir(parents=True)
    (package / "kit" / "light.py").write_text("POWER = 1\n")
    monkeypatch.setattr(spec, "PACKAGE", package)
    scenes = tmp_path / "scenes"
    scenes.mkdir()
    store = Folder(tmp_path / "bucket")

    def job(**settings):
        settings = Settings(**({"width": 640, "height": 360, "samples": 32} | settings))
        shots = [Shot(path, frames=(1, 10)) for path in sorted(scenes.glob("*.py"))]
        return RenderJob(project="p", shots=shots, settings=settings)

    def render(probe=True, forget=()):
        """Everything is rendered: what the bucket holds then. `forget`: what older versions of shot.json lack."""
        for shot in inspect_shots(job(), store):
            remote = {key: value for key, value in shot.remote.items() if key not in forget}
            files = {f"src/{path}": file for path, file in shot.files.items()}
            files |= {f"frames/{n:04d}.png": b"x" for n in range(1, 11)}
            files |= {"shot.json": json.dumps({**remote, "info": INFO}).encode()}
            files |= {"probe.json": json.dumps({"flavors": {"t4-small": MEASURED}}).encode()} if probe else {}
            store.upload({f"{shot.folder}/{path}": content for path, content in files.items()})

    (scenes / "hero.py").write_text("from hf_blender import kit\nkit.light.studio()\n")
    (scenes / "logo.py").write_text("X = 1\n")
    said = []
    go = SimpleNamespace(
        store=store, job=job, render=render, scenes=scenes, kit=package / "kit" / "light.py", said=said
    )

    def prepared(job, **options):
        spec._file_hash.cache_clear()  # it knows a file by its time and size: a test changes one within a tick of the clock
        return prepare(job, store, Goal(), on_progress=said.append, **options)

    go.prepare = prepared
    return go


@pytest.mark.parametrize("forget", [(), ("files", "package")], ids=["recorded", "older"])
def test_an_update_never_makes_frames_obsolete_silently(world, forget):
    world.render(forget=forget)
    shots, *_ = world.prepare(world.job())
    assert [shot.missing for shot in shots] == [[], []]
    world.kit.write_text("POWER = 2\n")
    with pytest.raises(UserError) as error:
        world.prepare(world.job())
    reason = "hf-blender" if forget else "kit/light.py"
    assert f"hero: 10 frames ({reason} changed)" in str(error.value) and "logo" not in str(error.value)
    assert "about $0.0" in str(error.value) and "--keep-frames" in str(error.value)
    shots, *_ = world.prepare(world.job(), keep_frames=True)
    assert [shot.missing for shot in shots] == [[], []]
    shots, option, _ = world.prepare(world.job(), keep_frames=False)
    assert [len(shot.missing) for shot in shots] == [10, 0] and option.measured


def test_another_blender_asks_too(world, monkeypatch):
    world.render(forget=["environment"])  # made before it had a name
    assert [shot.missing for shot in world.prepare(world.job())[0]] == [[], []]
    monkeypatch.setattr(spec, "ENVIRONMENT", "blender-5.3.0")
    with pytest.raises(UserError, match=r"hero: 10 frames \(Blender or its default settings changed\)"):
        world.prepare(world.job())
    shots, *_ = world.prepare(world.job(), keep_frames=True)
    assert [shot.missing for shot in shots] == [[], []]


def test_a_few_obsolete_stills_are_told_but_stop_nothing(world):
    world.render()
    for frame in range(2, 11):
        for path in world.store.root.glob(f"p/shots/*/frames/{frame:04d}.png"):
            path.unlink()
    world.kit.write_text("POWER = 2\n")
    shots, *_ = world.prepare(world.job())
    assert len(shots[0].missing) == 10 and any("hero: 1 frames (kit/light.py changed)" in line for line in world.said)


def test_your_own_changes_need_no_question_and_keep_a_price(world):
    world.render()
    world.kit.write_text("POWER = 2\n")
    (world.scenes / "hero.py").write_text("from hf_blender import kit\nkit.light.studio(2)\n")
    shots, option, _ = world.prepare(world.job(), max_usd=1)
    assert option and [len(shot.missing) for shot in shots] == [10, 0]
    assert shots[0].info is None and not shots[0].probe  # the scene is still checked before any GPU starts
    assert "hero: new frames, since this changed: hero.py, kit/light.py. 10 older frame(s)" in world.said[0]
    assert "hero (hero.py)" in world.said[-1]
    with pytest.raises(UserError, match="above --max-usd"):
        world.prepare(world.job(), max_usd=0.001)


def test_borrowed_times_follow_the_size(world):
    world.render()
    shots = inspect_shots(world.job(width=1280, height=720), world.store)
    found = versions.find(shots, "p", world.store)
    assert found["hero"][0].changed == ["height 360 -> 720", "width 640 -> 1280"]
    larger = versions.borrowed(shots[0], found["hero"])
    assert larger.probe["flavors"]["t4-small"]["mean_seconds"] == pytest.approx(8.0)
    assert larger.info["width"] == 1280
    [shot, _] = inspect_shots(world.job(samples=64), world.store)
    assert versions.borrowed(shot, versions.find([shot], "p", world.store)["hero"]) is None


def test_one_measurement_prices_every_size(world):
    world.render()
    job = world.job()
    with pytest.raises(AllRendered) as done:
        estimate.estimate(job, store=world.store)
    prices = sizes.by_size(done.value.shots, job, Goal(), world.store)
    assert [(p.name, p.width, p.height, p.current) for p in prices] == [
        ("360p", 640, 360, True),
        ("720p", 1280, 720, False),
        ("1080p", 1920, 1080, False),
        ("4K", 3840, 2160, False),
    ]
    assert prices[0].option.price < prices[1].option.price < prices[2].option.price < prices[3].option.price
    assert "->360p" in sizes.table(prices) and "extrapolated" in sizes.table(prices)

    larger = sizes.after_render(job, Goal(), world.store)  # what a finished proof says of the final
    assert [p.name for p in larger] == ["720p", "1080p", "4K"]
    [*_, line] = sizes.next_step(larger, lambda price: f"--size {price.width}x{price.height}")
    assert line.startswith("4K would cost about $") and "usually under $" in line and line.endswith("--size 3840x2160")


def test_a_shot_without_times_has_no_price_at_other_sizes(world):
    world.render(probe=False)
    assert sizes.after_render(world.job(), Goal(), world.store) == []


def test_a_larger_size_is_no_other_scene(world):
    """The final after its proof: its error is the one of the change of size, not the one of a changed scene."""
    world.render()
    job = world.job(width=1280, height=720)
    shots = inspect_shots(job, world.store)
    found = versions.find(shots, "p", world.store)
    assert versions.borrowed(shots[0], found["hero"]).probe["flavors"]["t4-small"]["error"] < 0.15
    (world.scenes / "hero.py").write_text("from hf_blender import kit\nkit.light.studio(2)\n")
    shots = inspect_shots(job, world.store)
    found = versions.find(shots, "p", world.store)
    assert versions.borrowed(shots[0], found["hero"]).probe["flavors"]["t4-small"]["error"] > 0.3


def test_what_has_no_time_is_measured_alone(world, monkeypatch):
    world.render()
    (world.scenes / "new.py").write_text("Y = 1\n")
    asked = []

    def fake(job, shots, todo, flavor, *rest):
        asked.append(([shot.remote["name"] for shot in todo], flavor))
        for shot in todo:
            world.store.write_json(f"{shot.folder}/probe.json", {"flavors": {flavor: MEASURED}})
            world.store.write_json(f"{shot.folder}/shot.json", {**shot.remote, "info": INFO})
        meta = {"shots": {shot.remote["name"]: shot.remote["key"] for shot in todo}, "actual": {"cost_usd": 0.01}}
        return [SimpleNamespace(meta=meta)]

    monkeypatch.setattr(estimate, "measure", fake)
    _, option, left = world.prepare(world.job(), max_usd=1, force=True)
    assert option is None and not asked and left == 1
    _, option, left = world.prepare(world.job(), max_usd=1)
    assert option and asked == [(["new"], "t4-small")] and left == 0.99


def test_a_cap_that_measuring_used_up_starts_nothing(world, monkeypatch):
    world.render()
    (world.scenes / "new.py").write_text("Y = 1\n")
    spent = SimpleNamespace(meta={"shots": {}, "actual": {"cost_usd": 0.05}})
    monkeypatch.setattr(estimate, "measure", lambda *_: [spent])
    with pytest.raises(UserError, match="nothing is left of --max-usd 0.05"):
        world.prepare(world.job(), max_usd=0.05)


def film_shot(name, source="a.py", frames=10, **params):
    remote = {
        "name": name,
        "source": source,
        "files": {source: source},
        "settings": {},
        "scene": None,
        "params": params,
    }
    return SimpleNamespace(remote=remote, missing=list(range(frames)), probe=None)


def test_shots_that_resemble_each_other_are_measured_once_and_together():
    shots = [film_shot("yuzu", taste=1), film_shot("lime", frames=30, taste=2), film_shot("lime-9x16", taste=2)]
    shots += [film_shot("other", "b.py")]
    follow = measure.resemblances(shots, shots, "t4-small")
    leader = {"leader": "lime"}
    assert follow == {"yuzu": {"kind": "relative", **leader}, "lime-9x16": {"kind": "twin", **leader}}
    batches = measure.share(shots, follow, 5, lambda shot: 20, worth=180)
    assert [[shot.remote["name"] for shot in batch] for batch in batches] == [["yuzu", "lime", "lime-9x16"], ["other"]]
    assert len(measure.share(shots, follow, 5, lambda shot: 1, worth=180)) == 1

    shots[1].probe = {"flavors": {"t4-small": {"mean_seconds": 1}}}  # measured before
    follow = measure.resemblances(shots, [shots[0]], "t4-small")
    assert follow == {"yuzu": {"kind": "relative", "known": {"mean_seconds": 1}}}


def test_many_shots_never_ask_for_too_many_gpus():
    shots = [film_shot(f"s{n}", f"{n}.py") for n in range(40)]
    batches = measure.share(shots, {}, 5, lambda shot: 10, worth=180)
    assert len(batches) == measure.MAX_JOBS and sum(map(len, batches)) == 40
    assert max(map(len, batches)) - min(map(len, batches)) <= 1


def test_a_probe_that_no_plan_can_use_is_refused_before_paying(world, monkeypatch):
    monkeypatch.setattr(estimate, "measure", lambda *_: pytest.fail("a job was started"))
    with pytest.raises(UserError, match="No speed data for cpu-upgrade.*--flavor cpu-upgrade --workers N"):
        estimate.estimate(world.job(), flavors=["t4-small", "cpu-upgrade"], store=world.store)


def test_numbered_source_images_do_not_count_as_finished_frames(world):
    world.render()
    folder = next((world.store.root / "p/shots").glob("hero-*"))
    (folder / "frames/0001.png").unlink()
    world.store.upload({f"p/shots/{folder.name}/src/textures/0001.png": b"texture"})
    world.kit.write_text("POWER = 2\n")
    shots, *_ = world.prepare(world.job(), keep_frames=True)
    assert shots[0].missing == [1]
