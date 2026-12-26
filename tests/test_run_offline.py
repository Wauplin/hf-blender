"""A whole run on this machine: the real coordinator and worker over HTTP, a fake Blender, a folder as bucket."""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
OPTIONS = {
    "workers": 1,
    "max_attempts": 3,
    "allow_cpu": True,
    "on_request": False,
    "check_scenes": False,
    "start_timeout": 30,
    "coordinator_flavor": "local",
    "prices": {},
    "max_usd": None,
}


@pytest.fixture
def run(tmp_path):
    binaries = tmp_path / "bin"
    binaries.mkdir()
    shutil.copy(ROOT / "tests" / "fake_blender.py", binaries / "blender")
    project = tmp_path / "project"

    def go(
        run_id="r1",
        finish="hf_scene.remote.finish:none",
        finish_params=None,
        frames=None,
        options=None,
        only=None,
        publish="",
        stop_after=None,
        shots=True,
        picture=None,
        **params,
    ):
        shot = {"name": "a", "key": "a-00000000", "source": "a.py", "frames": frames, "only": only, "params": params}
        shot |= {"settings": {}, "defaults": {}, "camera": None, "scene": None, "context": None, "picture": picture}
        source = project / "shots" / shot["key"] / "src" / "a.py"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("")
        folder = project / "runs" / run_id
        folder.mkdir(parents=True, exist_ok=True)
        job = {
            "run": run_id,
            "project": "p",
            "shots": [shot] if shots else [],
            "options": {**OPTIONS, **(options or {})},
        }
        job["publish"] = publish
        job["finish"] = {"function": finish, "params": finish_params or {}}
        (folder / "job.json").write_text(json.dumps(job))
        env = {**os.environ, "PATH": f"{binaries}:{os.environ['PATH']}", "PYTHONPATH": str(ROOT / "src")}
        env |= {"HFS_PORT": "0", "HFS_WORK": str(tmp_path / f"work-{run_id}"), "CPU_CORES": "8"}
        command = [sys.executable, "-m", "hf_scene.remote.coordinator", str(project), run_id, str(folder), "--solo"]
        with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
            frames_of = project / "shots" / shot["key"] / "frames"
            while stop_after and process.poll() is None and len([*frames_of.glob("*.png")]) < stop_after:
                time.sleep(0.05)
            if stop_after:
                process.terminate()
            output, errors = process.communicate(timeout=180)  # a busy machine
        done = subprocess.CompletedProcess(command, process.returncode, output, errors)
        assert (folder / "state.json").exists(), done.stdout + done.stderr
        state = json.loads((folder / "state.json").read_text())
        print(done.stdout, done.stderr)  # shown when a test fails
        assert done.returncode == {"done": 0, "stopped": 143}.get(state["status"], 1), done.stdout + done.stderr
        return state, project

    return go


def test_frames_land_in_the_bucket_and_are_reused(run):
    state, project = run(frames=[1, 12])
    assert state["status"] == "done" and state["frames"]["done"] == 12
    frames = project / "shots" / "a-00000000" / "frames"
    assert sorted(p.name for p in frames.iterdir()) == [f"{n:04d}.png" for n in range(1, 13)]
    (frames / "0005.png").write_bytes((frames / "0005.png").read_bytes()[:50])  # a damaged file is not trusted
    state, _ = run("r2", frames=[1, 14])
    assert state["frames"] == {"done": 14, "total": 14, "known": True, "reused": 11, "reissued": 0}


def test_a_render_leaves_its_times_for_the_next_price(run):
    pytest.importorskip("PIL")
    _, project = run("few", frames=[1, 4])
    path = project / "shots" / "a-00000000" / "probe.json"
    assert not path.exists()
    run("more", frames=[1, 30])
    measured = json.loads(path.read_text())["flavors"]["local"]
    assert measured["mean_seconds"] == 0.01 and measured["range"] == [1, 30] and 5 <= len(measured["frames"]) <= 12
    assert {"load", "device", "vram_mb", "cpu_seconds", "error"} <= set(measured)


def test_what_the_scene_says(run):
    state, project = run(frames=[1, 2], printed=["12 petals"], warnings=["cloth without a bake: skirt"])
    shot = state["shots"]["a"]
    assert shot["printed"] == ["12 petals"] and shot["info"]["warnings"] == ["cloth without a bake: skirt"]
    kept = json.loads((project / "shots" / "a-00000000" / "shot.json").read_text())["info"]
    assert "warnings" in kept and "printed" not in kept


def test_range_from_the_scene(run):
    state, project = run(range=[3, 6])
    assert state["frames"]["done"] == 4
    assert json.loads((project / "shots" / "a-00000000" / "shot.json").read_text())["info"]["frames"] == [3, 6]


def test_a_process_that_lost_its_gpu_renders_nothing_more(run):
    """It would return black pictures at once and say that all is well."""
    state, project = run(frames=[1, 6], loses_gpu_at=2)
    assert state["status"] == "done"
    images = {path.read_bytes() for path in project.glob("shots/*/frames/**/*.png")}
    assert len(images) == 6


def test_blender_crash_is_survived(run):
    state, project = run(frames=[1, 6], crash_at=4)
    assert state["status"] == "done"
    [log] = (project / "runs" / "r1" / "logs").iterdir()
    assert "Segmentation fault" in log.read_text()


def test_a_blender_killed_while_it_opens_a_scene_is_survived(run):
    state, _ = run(frames=[1, 12], delay=0.05, options={"procs": {"local": 3}}, dies_loading=2)
    assert state["status"] == "done" and state["frames"]["done"] == 12
    state, project = run("r2", frames=[1, 14], options={"procs": {"local": 3}}, dies_loading=99)
    assert state["status"] == "failed" and "nobody could open it" in state["error"] and "code -9" in state["error"]
    assert state["frames"]["done"] == 12 and state["missing"] == {"a": [13, 14]}


def test_several_processes_share_a_gpu(run):
    state, _ = run(frames=[1, 40], delay=0.05, options={"procs": {"local": 3}}, crash_at=7)
    assert state["status"] == "done" and state["frames"]["done"] == 40
    assert len(state["workers"]) == 3 and all(worker["frames"] > 5 for worker in state["workers"])


def test_processes_are_added_while_they_help(run):
    """Two give 1.6 times the frames per second, a third one nothing more: it leaves, and no frame is lost."""
    paces = [0.4, 0.5, 0.78, 0.78]
    state, project = run(frames=[1, 90], delay=0.05, options={"ramp": 4}, paces=paces)
    assert state["status"] == "done" and state["frames"]["done"] == 90
    assert len(state["workers"]) == 3 and state["workers"][2]["note"] == "one process less is faster"
    kept = json.loads((project / "shots" / "a-00000000" / "probe.json").read_text())["flavors"]["local"]
    assert kept["mean_seconds"] == pytest.approx(0.4, abs=0.02) and kept["trial"] == {"procs": 2, "gain": 1.6}
    state, _ = run("r2", frames=[100, 130], delay=0.02, options={"ramp": 4}, paces=[2.5] * 4)
    assert len(state["workers"]) == 1  # heavy frames keep the GPU busy


def test_too_many_processes_for_the_memory(run):
    state, _ = run(frames=[1, 20], delay=0.05, options={"procs": {"local": 4}}, crowded=3)
    assert state["status"] == "done", state["error"]
    assert sum(worker["frames"] == 0 and "memory" in worker["note"] for worker in state["workers"]) == 3


def test_not_enough_memory_for_a_single_process(run):
    state, _ = run(frames=[1, 20], crowded=9)
    assert state["status"] == "failed" and "Out of memory" in state["error"]


def test_failing_frame_ends_with_the_reason(run):
    state, _ = run(frames=[1, 6], fail_at=2)
    assert state["status"] == "failed"
    assert "Frame 2 of a failed 3 times" in state["error"] and "out of memory" in state["error"]


@pytest.mark.parametrize("check", [False, True])
def test_broken_scene_fails_at_once(run, check):
    state, _ = run(frames=[1, 6], broken=True, options={"check_scenes": check})
    assert state["status"] == "failed" and "NameError: broken" in state["error"]
    assert bool(state["workers"]) != check  # the check comes before any worker


def test_no_silent_cpu(run):
    state, _ = run(frames=[1, 6], no_gpu=True)
    assert state["status"] == "failed" and "no OPTIX or CUDA device" in state["error"]


def test_spending_cap_stops_the_run(run):
    state, _ = run(frames=[1, 600], delay=0.1, options={"max_usd": 0.5, "prices": {"local": 1.0}})
    assert state["status"] == "failed" and "cap of $0.50" in state["error"]


def test_finish_error_is_reported(run):
    state, _ = run(frames=[1, 3], finish="hf_scene.remote.finish:nope")
    assert "rendered frames are safe" in state["error"] and "nope" in state["error"]


def test_probe_stays_inside_the_frames_that_will_be_rendered(run):
    pytest.importorskip("PIL")
    # The range of a film shot has room for long handles on both sides: they must not be paid, nor bias the estimate.
    state, _ = run(
        finish="hf_scene.remote.probe:measure",
        finish_params={"samples": 3},
        options={"on_request": True},
        range=[1, 431],
        only=list(range(101, 112)),
    )
    shot = state["finish"]["shots"]["a"]
    assert shot["range"] == [101, 111]
    assert all(101 <= int(frame) <= 111 for frame in shot["frames"])


def test_probe_measures(run):
    pytest.importorskip("PIL")
    options = {"on_request": True}
    state, _ = run(
        finish="hf_scene.remote.probe:measure", finish_params={"samples": 3}, options=options, range=[1, 9]
    )
    result = state["finish"]["shots"]["a"]
    assert list(result["frames"]) == ["1", "5", "9"] and result["mean_seconds"] == 0.01
    assert result["trial"] == {"procs": 4, "seconds": 0.01, "gain": 4.0}


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_video(run):
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    state, project = run(frames=[1, 24], finish="hf_scene.remote.finish:video")
    assert state["status"] == "done", state["error"]
    out = {path.name for path in (project / "runs" / "r1" / "out").iterdir()}
    assert out == {"video.mp4", "poster.jpg", "contact.jpg", "motion-01.jpg", "preview.gif"}
    check = state["finish"]["check"]
    assert check["frames"] == 24 and check["fps"] == 24


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_a_draft_with_sound_is_published(run, tmp_path):
    """One frame in two, at half the rate: the sound keeps its length. The copy in latest/ is replaced at each run."""
    pytest.importorskip("PIL")
    pytest.importorskip("numpy")
    sound = tmp_path / "project" / "runs" / "r1" / "source" / "tone.wav"
    latest = tmp_path / "project" / "latest" / "draft.mp4"
    latest.parent.mkdir(parents=True)
    latest.write_bytes(b"the one before")

    def make_sound():
        while not sound.parent.parent.is_dir():
            time.sleep(0.01)
        sound.parent.mkdir()
        with wave.open(str(sound), "wb") as file:
            file.setparams((1, 2, 8000, 0, "NONE", ""))
            file.writeframes(b"\0\1" * 80_000)

    threading.Thread(target=make_sound).start()
    params = {"step": 2, "audio": "source/tone.wav"}
    state, project = run(frames=[1, 48], only=[*range(1, 48, 2)], finish="hf_scene.remote.finish:video",
                         finish_params=params, publish="draft", delay=0.02)  # fmt: skip
    assert state["status"] == "done", state["error"]
    assert state["finish"]["audio"] and state["finish"]["check"]["fps"] == 12 and state["finish"]["check"]["ok"]
    assert state["finish"]["latest"] == ["latest/draft.mp4"]
    assert latest.read_bytes() == (project / "runs" / "r1" / "out" / "video.mp4").read_bytes()
    streams = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", str(latest)])
    assert b"audio" in streams and b"video" in streams


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_frames_made_elsewhere_are_assembled(run, tmp_path):
    """In the order of their numbers, folder after folder, without a worker."""
    pytest.importorskip("numpy")
    image = pytest.importorskip("PIL.Image")
    for folder, numbers in {"one": range(1, 13), "two": range(5, 11)}.items():
        (tmp_path / folder).mkdir()
        for number in numbers:
            image.new("RGB", (64, 36), (number * 20, 90, 160)).save(tmp_path / folder / f"f{number}.png")
    params = {"frames": [str(tmp_path / "one"), str(tmp_path / "two")], "source": "one, two", "fps": 25}
    state, _ = run(finish="hf_scene.remote.finish:assemble", finish_params=params, shots=False)
    assert state["status"] == "done", state["error"]
    assert state["finish"]["check"]["frames"] == 18 and state["finish"]["check"]["ok"], state["finish"]
    assert state["finish"]["motion"] == ["motion-01.jpg"] and not state["workers"]


def test_every_frame_is_kept_when_a_run_is_stopped_or_fails(run):
    state, project = run(frames=[1, 400], delay=0.03, stop_after=12)
    frames = project / "shots" / "a-00000000" / "frames"
    kept = len([*frames.iterdir()])
    assert state["status"] == "stopped" and kept >= 12 and kept >= state["frames"]["done"]
    state, _ = run("r2", frames=[1, kept + 30], fail_at=kept + 9)
    assert state["status"] == "failed" and state["frames"]["reused"] == kept
    assert len([*frames.iterdir()]) >= max(kept + 8, state["frames"]["done"])


def test_probe_measures_shots_that_resemble_another_with_a_few_frames(run):
    pytest.importorskip("PIL")
    known = {"range": [1, 100], "frames": {"1": 0.01, "50": 0.02, "100": 0.01}, "mean_seconds": 0.015, "error": 0.05}
    known |= {"first_overhead": 1.5, "half_size_ratio": 0.4, "half_samples_ratio": 0.6, "trial": None, "vram_mb": 900}
    params = {"samples": 3, "follow": {"a": {"kind": "relative", "known": known}}}
    options = {"on_request": True}
    state, project = run("r1", "hf_scene.remote.probe:measure", params, options=options, range=[1, 21])
    result = state["finish"]["shots"]["a"]
    assert list(result["frames"]) == ["9", "17"] and result["follows"] and result["first_overhead"] == 1.5
    assert result["mean_seconds"] == pytest.approx(0.015 * (0.01 / 0.0181 + 0.01 / 0.014) / 2, rel=0.02)
    saved = json.loads((project / "shots" / "a-00000000" / "probe.json").read_text())["flavors"]["local"]
    assert saved["mean_seconds"] == result["mean_seconds"] and saved["device"] == "FAKE" and saved["run"] == "r1"

    known["frames"]["1"], known["frames"]["100"] = 0.001, 0.1  # another curve: the comparison means nothing
    result = run("r2", "hf_scene.remote.probe:measure", params, options=options, range=[1, 21])[0]["finish"]["shots"][
        "a"
    ]
    assert result["mean_seconds"] == 0.01 and result["half_size_ratio"] == 0.4 and "follows" not in result


def test_nearly_black_pictures_are_told(tmp_path):
    image = pytest.importorskip("PIL.Image")
    from hf_scene.remote.finish import dark

    image.new("RGB", (320, 180), (5, 5, 9)).save(tmp_path / "1.png")
    night = image.new("RGB", (320, 180), (5, 5, 9))
    night.paste((255, 200, 90), (100, 50, 140, 90))
    night.save(tmp_path / "2.png")
    (tmp_path / "3.exr").write_bytes(b"x")
    [warning] = dark({f"a frame {n}": tmp_path / name for n, name in enumerate(("1.png", "2.png", "3.exr"), 1)})
    assert "a frame 1." in warning


def picture_params(**changed) -> dict:
    asked = [{"name": "a", "camera": None, "frame": 1, "params": {}, "source": "a.py", "size": "a6", "dpi": 300}]
    return {"pictures": asked, "format": "png", "text": None, "subjects": {"a": "s"}} | changed


def test_a_finished_picture(run):
    image = pytest.importorskip("PIL.Image")
    finish = {"finish": "hf_scene.remote.pictures:finish", "publish": "images", "picture": {"finished": True}}
    state, project = run("p1", only=[1], frames=[1, 1], finish_params=picture_params(), **finish)
    [row] = state["finish"]["images"]
    assert (row["file"], row["width"], row["samples"], row["camera"]) == ("a.png", 32, 1, "Camera")
    assert row["seconds"] == 0.01 and row["flavor"] == "local" and not row["reused"] and row["dpi"] == 300
    out = project / "runs" / "p1" / "out"
    assert {path.name for path in out.iterdir()} == {"a.png", "contact.jpg", "images.json", "previews"}
    with image.open(project / "latest" / "images" / "a.png") as published:
        assert published.size == (32, 18) and round(published.info["dpi"][0]) == 300
    # another file of the same picture: nothing is rendered, its time and its run are still known, both files stay
    state, _ = run("p2", only=[1], frames=[1, 1], finish_params=picture_params(format="webp"), **finish)
    [row] = state["finish"]["images"]
    assert row["reused"] and row["seconds"] == 0.01 and row["run"] == "p1" and state["frames"]["reused"] == 1
    kept = json.loads((project / "latest" / "images" / "images.json").read_text())["images"]
    assert {one["file"]: one["made_in"] for one in kept} == {"a.png": "p1", "a.webp": "p2"}


def test_a_draft_of_a_picture_never_touches_the_finished_ones(run):
    pytest.importorskip("PIL")
    finish = {"finish": "hf_scene.remote.pictures:finish", "publish": "draft", "picture": {"finished": True}}
    _, project = run(only=[1], frames=[1, 1], finish_params=picture_params(format="jpg"), **finish)
    assert [path.name for path in (project / "latest").iterdir()] == ["draft.jpg"]


def test_what_a_scene_is_made_of_reaches_the_file_and_the_picture(run):
    pytest.importorskip("PIL")
    from hf_scene import made_of

    given = {"name": "bath", "unit": "m", "given": 0.7, "built": 0.7, "off": 0.0, "tolerance": 0.01, "source": "plans.json"}
    record = {"question": "Can it turn?", "given": [given], "assumed": [], "answers": []}
    finish = {"finish": "hf_scene.remote.pictures:finish", "publish": "images", "picture": {"finished": True}}
    state, project = run("p1", only=[1], frames=[1, 1], made_of=record, finish_params=picture_params(), **finish)
    [found] = state["finish"]["made_of"]
    assert found["of"] == ["a.png"] and found["given"] == [given]
    for folder in (project / "runs" / "p1" / "out", project / "latest" / "images"):
        assert json.loads((folder / "made-of.json").read_text())["records"] == [found]
        assert json.loads(made_of.text_of((folder / "a.png").read_bytes()))[0]["question"] == "Can it turn?"
    # finished pictures keep theirs: nothing is opened again
    state, _ = run("p2", only=[1], frames=[1, 1], made_of=record, finish_params=picture_params(), **finish)
    assert state["frames"]["reused"] == 1 and state["finish"]["made_of"] == [found]
