"""What breaks between machines: lost replies, failed uploads, cancelled coordinators, launches that fail halfway. And what
several processes in a job cost."""

import itertools
import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from huggingface_hub.errors import HfHubHTTPError

from hf_blender import bake, cli, estimate, measure, render, spec, store
from hf_blender import jobs as jobs_api
from hf_blender.film import narrate
from hf_blender.remote import coordinator as lead
from hf_blender.remote import worker as work
from hf_blender.remote.dispatch import Dispatcher

IMAGE = b"\x89PNG....IEND\xaeB`\x82"
MINUTE = 60.0


@pytest.fixture
def coordinator(tmp_path, monkeypatch):
    """A coordinator without its server: the tests call `handle` like the workers do."""
    monkeypatch.setattr(lead, "WORK", tmp_path / "work")
    monkeypatch.setenv("JOB_ID", "lead")

    def make(frames=(1, 6), **options):
        shot = {"name": "a", "key": "a-00000000", "source": "a.py", "frames": list(frames), "only": None, "params": {}}
        shot |= {"settings": {}, "defaults": {}, "camera": None, "scene": None, "context": None}
        options = {
            "workers": 1,
            "max_attempts": 3,
            "on_request": False,
            "check_scenes": False,
            "max_usd": None,
        } | options
        options = {"start_timeout": 300, "coordinator_flavor": "cpu", "prices": {"gpu": 0.05, "cpu": 0.0}} | options
        folder = tmp_path / "project" / "runs" / "r"
        folder.mkdir(parents=True, exist_ok=True)
        finish = {"function": "hf_blender.remote.finish:none", "params": {}}
        (folder / "job.json").write_text(
            json.dumps({"run": "r", "shots": [shot], "options": options, "finish": finish})
        )
        return lead.Coordinator(tmp_path / "project", "r", folder)

    return make


def call(coordinator, path, worker="w", body=b"", number=None, **query):
    query |= {"call": str(number)} if number is not None else {}
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    return coordinator.handle(path, {"worker": worker, **{k: str(v) for k, v in query.items()}}, data)


TIMING = {"seconds": 1.0, "vram_mb": 1}


# ---- lost replies and failed uploads


def test_a_lost_reply_is_given_again(coordinator):
    run = coordinator()
    call(run, "register", number=1, flavor="gpu", job="j")
    order = call(run, "next", number=2)
    assert call(run, "next", number=2) == order  # the same call, tried again by the client
    call(run, "rendered", number=3, body=TIMING, shot="a", frame=order["frame"])
    call(run, "rendered", number=3, body=TIMING, shot="a", frame=order["frame"])
    assert run.dispatcher.workers["w"].frames == 1
    failed = {"kind": "render", "error": "x", "log": ""}
    second = call(run, "next", number=4)["frame"]
    for _ in range(3):
        call(run, "frame_failed", number=5, body=failed, shot="a", frame=second)
    assert run.dispatcher.attempts[("a", second)] == 1


def test_a_run_survives_a_network_that_loses_replies(coordinator, tmp_path, monkeypatch):
    """The real worker over HTTP: every fourth reply is lost after the coordinator did what was asked."""
    count = itertools.count(1)

    class Losing(lead.Handler):
        def send_response(self, *_):
            if next(count) % 4 == 0:
                raise ConnectionResetError
            super().send_response(*_)

    blender = tmp_path / "bin" / "blender"
    blender.parent.mkdir()
    shutil.copy(Path(__file__).with_name("fake_blender.py"), blender)
    monkeypatch.setenv("PATH", f"{blender.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("HFB_WORK", str(tmp_path / "worker"))
    run = coordinator(frames=(1, 8), allow_cpu=True)
    source = tmp_path / "project" / "shots" / "a-00000000" / "src" / "a.py"
    source.parent.mkdir(parents=True)
    source.write_text("")
    server = lead.Server(("127.0.0.1", 0), Losing)
    server.coordinator = run
    server.handle_error = lambda *_: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    worker = work.Worker(f"http://127.0.0.1:{server.server_port}", tmp_path / "project", "r", "w", work.Gpu())
    try:
        worker.run()
    finally:
        server.shutdown()
    assert run.dispatcher.finished and run.dispatcher.done["a"] == set(range(1, 9)) and not run.dispatcher.error
    assert run.dispatcher.workers["w"].frames == 8


def test_an_order_that_never_arrived_is_given_to_somebody():
    now = [0.0]
    dispatcher = Dispatcher({"a": [1]}, clock=lambda: now[0])
    dispatcher.register("w", "gpu")
    assert dispatcher.next("w")["frame"] == 1
    assert dispatcher.next("w")["frame"] == 1  # it asks again: it does not have it
    assert not sum(dispatcher.attempts.values())


def test_an_image_that_never_arrives_is_rendered_again():
    now = [0.0]
    dispatcher = Dispatcher({"a": [1]}, clock=lambda: now[0])
    dispatcher.register("w", "gpu")
    dispatcher.next("w")
    dispatcher.rendered("w", "a", 1, 1.0)
    assert dispatcher.next("w")["do"] == "wait"
    for second in range(400):
        now[0] = second
        dispatcher.heartbeat("w")
        dispatcher.tick()
    assert dispatcher.next("w") == {"do": "render", "shot": "a", "frame": 1}


def test_a_failed_upload_is_reported(tmp_path):
    said = []

    class Refusing:
        def call(self, path, body=None, **query):
            raise work.CoordinatorGone("frame: 500")

        def post(self, path, data, **query):
            said.append((path, query["frame"], data["kind"]))

    uploader = work.Uploader(Refusing())
    image = tmp_path / "a-7.png"
    image.write_bytes(IMAGE)
    uploader.send(image, shot="a", frame=7)
    uploader.queue.join()
    assert said == [("frame_failed", 7, "render")] and not uploader.error and not image.exists()


def test_a_worker_whose_coordinator_was_stopped_leaves(tmp_path):
    state = tmp_path / "state.json"
    client = work.Coordinator("http://127.0.0.1:9", "w", state)
    assert not client.run_ended()  # not started yet: wait for it
    state.write_text(json.dumps({"status": "running", "times": {"updated": time.time()}}))
    assert not client.run_ended()
    state.write_text(json.dumps({"status": "running", "times": {"updated": time.time() - 600}}))
    assert client.run_ended()  # killed: it could not say so
    state.write_text(json.dumps({"status": "stopped", "times": {"updated": time.time()}}))
    started = time.monotonic()
    with pytest.raises(work.CoordinatorGone):
        client.call("register", patience=600)
    assert time.monotonic() - started < 5


def test_only_the_frame_that_is_late_is_stopped(tmp_path, monkeypatch):
    """The order to restart may arrive when the worker already opens the next shot: that one must not be killed."""
    monkeypatch.setenv("HFB_WORK", str(tmp_path))
    monkeypatch.setattr(work, "HEARTBEAT_SECONDS", 0)
    worker = work.Worker("http://127.0.0.1:9", tmp_path, "r", "w", work.Gpu())
    orders = iter(
        [
            {"do": "restart", "shot": "a", "frame": 7, "why": "is late"},
            {"do": "restart", "shot": "b", "frame": 1, "why": ""},
        ]
    )
    killed = []

    def answer(path):
        killed.append(worker.restarted)
        return next(orders, {"do": "exit"})

    monkeypatch.setattr(worker.coordinator, "call", answer)
    worker.doing = ("b", 1)
    worker._heartbeat()
    assert killed == [False, False, True]


def test_a_failure_says_how_to_finish():
    state = {"frames": {"done": 2588, "total": 2592}, "missing": {"a": [4, 5, 6], "b": [9]}}
    text = render.how_to_finish(state, "hf blender film render x")
    assert "2588 of 2592 frames are finished and saved. Missing: a 4-6, b 9 (4)." in text
    assert text.endswith("run this again:\n  hf blender film render x")
    assert render.how_to_finish({"frames": {"done": 0, "total": 9}}, "x") == ""


# ---- money


def at(coordinator, monkeypatch, seconds):
    """Sets the clock of the coordinator, in seconds after a full minute."""
    monkeypatch.setattr(lead.time, "time", lambda: 1_000_020 * MINUTE + seconds)


def test_a_job_costs_until_its_last_process_ends(coordinator, monkeypatch):
    at(None, monkeypatch, 5)
    run = coordinator(frames=(1, 100))
    for name in ("j-a", "j-b"):
        call(run, "register", name, flavor="gpu", job="j")
    call(run, "leaving", "j-a", note="one process less is faster")
    at(run, monkeypatch, 5 + 9 * MINUTE)
    assert run.spend() == pytest.approx(10 * 0.05)
    call(run, "leaving", "j-b")
    at(run, monkeypatch, 5 + 30 * MINUTE)
    assert run.spend() == pytest.approx(10 * 0.05)


def test_the_cap_holds_before_the_next_minute(coordinator, monkeypatch):
    """30 GPUs at $0.05 per minute: the fourth minute would cross $5."""
    at(None, monkeypatch, 5)
    run = coordinator(frames=(1, 9000), max_usd=5.0, workers=30, fleet=[["gpu", 30]])
    for number in range(30):
        call(run, "register", f"w{number}", flavor="gpu", job=f"j{number}")
    second = 5
    while not run.dispatcher.error and second < 600:
        second += 0.5
        at(run, monkeypatch, second)
        run._check_spend()
    assert "cap of $5.00" in run.dispatcher.error
    assert 165 <= second < 175  # room for the workers to hear it and leave before the minute ends
    assert run.spend() == pytest.approx(4.5)


def test_the_cap_counts_the_gpus_that_may_still_come(coordinator, monkeypatch):
    at(None, monkeypatch, 5)
    run = coordinator(frames=(1, 9000), max_usd=0.30, workers=4, fleet=[["gpu", 4]])
    call(run, "register", "w0", flavor="gpu", job="j0")
    at(run, monkeypatch, 50)
    run._check_spend()
    assert not run.dispatcher.error  # 1 + 1 minutes, and one for each of the 3 others: $0.25
    at(run, monkeypatch, 50 + MINUTE)
    run._check_spend()
    assert not run.dispatcher.error
    at(run, monkeypatch, 50 + 2 * MINUTE)
    run._check_spend()
    assert "cap" in run.dispatcher.error


def test_the_cap_covers_the_finish_step(coordinator, monkeypatch):
    at(None, monkeypatch, 5)
    run = coordinator(max_usd=0.2, coordinator_flavor="cpu", prices={"gpu": 0.05, "cpu": 0.05})
    for frame in range(1, 7):
        run.dispatcher.mark_done("a", frame)
    assert run.dispatcher.finished
    at(run, monkeypatch, 50 + 2 * MINUTE)
    run._check_spend()
    assert not run.dispatcher.error
    at(run, monkeypatch, 50 + 3 * MINUTE)
    run._check_spend()
    assert "cap" in run.dispatcher.error
    with pytest.raises(lead.RunFailed):  # a finish step that waits, or that is asked to go on
        run.wait(lambda: False)


def test_probes_are_paid_from_the_cap(monkeypatch):
    caps = []

    def fake_render(job, store, max_usd=None, on_progress=None):
        caps.append(max_usd)
        return SimpleNamespace(meta={"shots": {}, "actual": {"cost_usd": 0.01}})

    remote = {"files": {}, "settings": {}, "scene": None, "source": "x.py", "params": {}}
    shots = [
        SimpleNamespace(
            remote={**remote, "name": n, "source": f"{n}.py", "files": {f"{n}.py": n}}, missing=[1, 2], probe=None
        )
        for n in "ab"
    ]
    monkeypatch.setattr(measure, "render", fake_render)
    monkeypatch.setattr(measure, "save", lambda *_: None)
    monkeypatch.setattr(measure.jobs_api, "prices", lambda api: {"gpu": 0.01})
    job = spec.RenderJob(project="p", shots=[SimpleNamespace(name="a"), SimpleNamespace(name="b")])
    hub = SimpleNamespace(api=None)
    measure.measure(job, shots, shots, "gpu", 5, hub, lambda _: None, lambda _: 60.0, max_usd=0.4)
    assert len(caps) == 2 and sum(caps) == pytest.approx(0.4)


def test_probes_that_the_cap_cannot_start_are_refused(monkeypatch):
    monkeypatch.setattr(measure, "render", lambda *_, **__: pytest.fail("launched"))
    monkeypatch.setattr(measure.jobs_api, "prices", lambda api: {"gpu": 0.01, "cpu-upgrade": 0.0005})
    remote = {"files": {}, "settings": {}, "scene": None, "source": "a.py", "params": {}, "name": "a"}
    shots = [SimpleNamespace(remote=remote, missing=[1, 2], probe=None)]
    job = spec.RenderJob(project="p", shots=[SimpleNamespace(name="a")])
    with pytest.raises(spec.UserError, match="only to start"):
        measure.measure(job, shots, shots, "gpu", 5, SimpleNamespace(api=None), print, lambda _: 60.0, max_usd=0.02)


@pytest.mark.parametrize("cap", [0, -1, float("nan"), float("inf")])
def test_a_cap_of_nothing_is_refused(cap):
    with pytest.raises(spec.UserError, match="max-usd"):
        estimate.check_cap(cap, None)
    job = spec.RenderJob(project="p", shots=[], fleet=[("t4-small", 1)])
    job.validate = lambda: None
    with pytest.raises(spec.UserError, match="max-usd"):
        render.render(job, max_usd=cap)


def test_an_unmeasured_fleet_above_the_cap_is_refused():
    prices = {"gpu": 0.05, "cpu-upgrade": 0.0005}
    with pytest.raises(spec.UserError, match="only to start"):
        estimate.check_start([("gpu", 30)], prices, max_usd=2.0)
    estimate.check_start([("gpu", 30)], prices, max_usd=5.0)


# ---- launching and stopping


def refusal() -> HfHubHTTPError:
    """What a request raises when the Hub said no."""
    error = HfHubHTTPError.__new__(HfHubHTTPError, "402")
    error.response = SimpleNamespace(status_code=402)
    return error


class Hub:
    """The Jobs API on a bad day. `timeouts`: creations whose reply is lost. `late`: how many lists miss these jobs.
    `stubborn`: jobs that cannot be cancelled."""

    endpoint = "https://hub"

    def __init__(self, timeouts=(), late=0, stubborn=(), refused=()):
        self.timeouts, self.late, self.stubborn, self.refused = timeouts, late, stubborn, refused
        self.jobs, self.calls, self.lock = {}, itertools.count(), threading.Lock()

    def run_job(self, *_, labels, flavor="cpu", **__):
        with self.lock:
            number = next(self.calls)
            if number in self.refused:
                raise refusal()
            status = SimpleNamespace(stage="RUNNING", message=None)
            job = SimpleNamespace(id=f"job-{number}", labels=labels, status=status, flavor=flavor, url="")
            self.jobs[job.id] = job
        if number in self.timeouts:
            raise TimeoutError("the reply was lost")
        return job

    run_uv_job = run_job

    def list_jobs(self, labels, status=None):
        self.late -= 1
        lost = {f"job-{number}" for number in self.timeouts} if self.late >= 0 else set()
        same = [j for j in self.jobs.values() if labels.items() <= j.labels.items() and j.id not in lost]
        return [j for j in same if not status or j.status.stage in status]

    def inspect_job(self, job_id):
        return self.jobs[job_id]

    def cancel_job(self, job_id):
        if job_id in self.stubborn:
            raise RuntimeError("500")
        self.jobs[job_id].status.stage = "CANCELED"

    @property
    def running(self):
        return sorted(job.id for job in self.jobs.values() if job.status.stage == "RUNNING")


@pytest.fixture
def no_waiting(monkeypatch):
    clock = itertools.count()
    fake = SimpleNamespace(time=time.time, monotonic=lambda: float(next(clock)), sleep=lambda _: None)
    monkeypatch.setattr(jobs_api, "time", fake)


def start_workers(hub):
    with jobs_api.Launch(hub) as launch:
        jobs_api.Launcher(launch, "me/bucket", "p", "r", 600, 300).workers([("gpu", 8)])


def test_a_job_whose_creation_got_no_reply_is_cancelled(no_waiting):
    hub = Hub(timeouts=(3,), late=2)
    other = hub.run_job(labels={"hf-blender": "1", "project": "p", "run": "r", "launch": "somebody else"})
    with pytest.raises(TimeoutError):
        start_workers(hub)
    assert "job-3" in hub.jobs and hub.running == [other.id]


def test_a_launch_that_is_refused_leaves_nothing(no_waiting):
    hub = Hub(refused=(3,))
    with pytest.raises(HfHubHTTPError):
        start_workers(hub)
    assert len(hub.jobs) >= 3 and not hub.running


def test_what_cannot_be_cancelled_is_listed(no_waiting):
    hub = Hub(timeouts=(3,), stubborn=("job-1", "job-3"))
    with pytest.raises(spec.UserError) as error:
        start_workers(hub)
    assert hub.running == ["job-1", "job-3"]
    assert "hf jobs cancel job-1\n" in f"{error.value}\n" and "hf jobs cancel job-3\n" in f"{error.value}\n"
    assert "the reply was lost" in str(error.value)
    with pytest.raises(spec.UserError, match="hf jobs cancel job-1"):
        jobs_api.cancel(hub, [hub.jobs["job-1"]])


def test_when_nobody_can_say_what_runs_it_is_told(no_waiting, monkeypatch):
    hub = Hub(timeouts=(0,))

    def down(**_):
        raise RuntimeError("503")

    monkeypatch.setattr(hub, "list_jobs", down)
    with pytest.raises(spec.UserError, match="hf jobs ps --label launch="):
        with jobs_api.Launch(hub) as launch:
            launch.start(hub.run_job, labels={"hf-blender": "1"})


@pytest.fixture
def bucket(monkeypatch):
    """A store whose hub loses the reply of the job that is created."""

    def make(**options):
        hub = Hub(**options)
        fake = SimpleNamespace(api=hub, bucket="me/b", upload=lambda _: None, read_json=lambda _: None, url=str)
        return hub, fake

    return make


@pytest.mark.parametrize("stubborn", [(), ("job-0",)])
@pytest.mark.parametrize("command", ["render", "bake", "narrate", "doctor"])
def test_every_command_that_creates_jobs_cleans_up(command, stubborn, bucket, no_waiting, tmp_path, monkeypatch):
    hub, fake = bucket(timeouts=(0,), late=1, stubborn=stubborn)
    scene = tmp_path / "scene.py"
    scene.write_text("def build(ctx):\n    pass\n\n\ndef bake(ctx):\n    pass\n")

    def go():
        if command == "render":  # still, estimate and films go through it too
            monkeypatch.setattr(render.jobs_api, "prices", lambda _: {"t4-small": 0.01})
            shot = spec.Shot(scene, frames=(1, 2))
            remote = shot.remote(spec.Settings())
            shots = [render.ShotFiles(remote, "f", {}, {}, set(), None, None)]
            monkeypatch.setattr(render, "check_flavors", lambda *_: None)
            render.render(spec.RenderJob("p", [shot], fleet=[("t4-small", 1)]), store=fake, shots=shots)
        elif command == "bake":
            bake.bake(spec.Shot(scene), "p", store=fake)
        elif command == "narrate":
            film = SimpleNamespace(narration=SimpleNamespace(voice="v", speed=1.0))
            monkeypatch.setattr(narrate, "placed_lines", lambda *_: ["0: hello"])
            narrate.narrate(film, SimpleNamespace(seconds=2.0), "p", fake, lambda _: None)
        else:
            monkeypatch.setattr(cli, "Store", lambda: fake)
            monkeypatch.setattr(cli, "doctor_checks", lambda _: [])
            assert cli.main(["doctor", "--run-job"]) == 1
            raise TimeoutError

    if stubborn and command != "doctor":
        with pytest.raises(spec.UserError, match="hf jobs cancel job-0"):
            go()
    else:
        with pytest.raises((TimeoutError, spec.UserError)):
            go()
    assert list(hub.jobs) == ["job-0"] and hub.running == list(stubborn)


def test_stop_needs_one_run(monkeypatch, capsys):
    def job(run):
        labels = {"hf-blender": "1", "run": run, "project": "p"}
        status = SimpleNamespace(stage="RUNNING")
        moment = datetime.now(timezone.utc)
        return SimpleNamespace(
            id=run, labels=labels, status=status, flavor="gpu", started_at=moment, finished_at=None, url=""
        )

    active, cancelled = [job("2026-a"), job("2026-a"), job("2026-ab"), job("2026-b")], []
    monkeypatch.setattr(cli, "Store", lambda: SimpleNamespace(api=None))
    monkeypatch.setattr(cli.jobs_api, "list_jobs", lambda api, active_=None, **_: list(active))
    monkeypatch.setattr(cli.jobs_api, "cancel", lambda api, jobs: cancelled.extend(jobs) or jobs)
    assert cli.main(["stop", "2026"]) == 1 and not cancelled
    assert "2026-ab" in capsys.readouterr().err
    assert cli.main(["stop", "nothing-like-it"]) == 1 and not cancelled
    assert cli.main(["stop", "2026-a"]) == 0 and [j.id for j in cancelled] == [
        "2026-a",
        "2026-a",
    ]  # the exact name wins
    cancelled.clear()
    assert cli.main(["stop", "6-b"]) == 0 and [j.id for j in cancelled] == ["2026-b"]


def test_durations_are_seconds_everywhere(monkeypatch):
    sent = {}
    api = SimpleNamespace(run_job=lambda **options: sent.update(options) or SimpleNamespace(id="x"))
    job = spec.RenderJob(project="p", shots=[], slug="x", timeout="1m30s", queue_timeout="10")
    launcher = jobs_api.Launcher(jobs_api.Launch(api), "me/b", "p", "r", job.timeout, job.queue_timeout)
    launcher.coordinator("gpu")
    assert sent["timeout"] == 90 and sent["scheduling_timeout"] == 600


@pytest.mark.parametrize("text", ["0s", "0", "0m", "0h0m0s", 0, -5, float("nan"), "", ".", "1.2.3m", "nan"])
def test_a_duration_of_nothing_is_refused(text):
    with pytest.raises(spec.UserError):
        spec.parse_duration(text)


@pytest.mark.parametrize("text, seconds", [("90s", 90), ("5m", 300), ("5", 300), ("1.5m", 90), ("1h", 3600), ("1h5", 3900),
                                           ("1m30s", 90), ("1h2m3s", 3723), (45, 45)])  # fmt: skip
def test_durations(text, seconds):
    assert spec.parse_duration(text) == seconds


def test_the_check_of_the_scenes_has_an_end(no_waiting, monkeypatch):
    """The launcher used to wait forever when the coordinator died after its first report."""
    hub = Hub()
    lead = hub.run_job(labels={"hf-blender": "1", "run": "r", "role": "coordinator"})
    state = {"checked": False, "error": None, "status": "running", "shots": {}}
    fake = SimpleNamespace(api=hub, read_json=lambda _: state, url=str)
    hub.fetch_job_logs = lambda **_: ["out of memory"]
    run = render.Run(fake, "p", "r", {"kind": "render", "shots": {}})
    monkeypatch.setattr(render, "time", jobs_api.time)
    with pytest.raises(spec.UserError, match="not checked after 30m"):
        run._wait_for_check(print)
    lead.status.stage = "ERROR"
    with pytest.raises(render.RenderError, match="job-0 ended as ERROR"):
        run._wait_for_check(print)


def test_an_existing_public_bucket_is_not_called_private(monkeypatch, capsys):
    info = SimpleNamespace(private=False)
    api = SimpleNamespace(create_bucket=lambda *_, **__: None, bucket_info=lambda _: info)
    monkeypatch.setattr(cli, "Store", lambda: store.Store(api, "me/projects"))
    assert cli.main(["init"]) == 0
    out = capsys.readouterr()
    assert "(private)" not in out.out and "PUBLIC" in out.out + out.err
    info.private = True
    cli.main(["init"])
    assert "(private)" in capsys.readouterr().out


def test_notes_written_during_the_update_of_a_page_are_kept(monkeypatch):
    from hf_blender import projects

    pages = {"p/PROJECT.md": b"# p\n\nintro\n\n## Notes\nold\n"}

    def slow(*_, **__):
        pages["p/PROJECT.md"] += b"new note\n"  # somebody writes while the runs are listed
        return []

    monkeypatch.setattr(projects, "list_runs", slow)
    fake = SimpleNamespace(read=pages.get, upload=pages.update)
    projects.update_project_page(fake, "p")
    assert b"new note" in pages["p/PROJECT.md"]


def test_a_run_without_any_gpu_is_given_up(no_waiting, monkeypatch):
    hub = Hub()
    for role in ("coordinator", "worker"):
        hub.run_job(labels={"hf-blender": "1", "run": "r", "role": role})
    state = {
        "status": "running",
        "stage": "waiting for workers",
        "shots": {},
        "workers": [],
        "times": {},
        "spend_usd": 0,
    }
    state |= {"frames": {"done": 0, "total": 9, "known": True, "reused": 0, "reissued": 0}}
    fake = SimpleNamespace(api=hub, read_json=lambda _: state, url=str)
    run = render.Run(fake, "p", "r", {"kind": "draft", "fleet": [], "shots": {}, "launched": 0, "actual": {}})
    monkeypatch.setattr(render, "time", jobs_api.time)
    monkeypatch.setattr(render.Run, "finalize", lambda *_: None)
    with pytest.raises(render.NoGpu, match="No GPU came"):
        run.wait(patience=60)
    assert not hub.running


@pytest.mark.parametrize("seen_before", [True, False])
def test_the_last_report_of_a_run_may_come_after_the_end_of_its_job(no_waiting, monkeypatch, seen_before):
    """The bucket shows a file some seconds after it was written: the reason of a stop was lost, or a good run called failed."""
    hub = Hub()
    hub.run_job(labels={"hf-blender": "1", "run": "r", "role": "coordinator"}).status.stage = "ERROR"
    state = {"status": "running", "stage": "rendering", "shots": {}, "workers": [], "times": {}, "spend_usd": 0}
    state |= {"frames": {"done": 0, "total": 1, "known": True, "reused": 0, "reissued": 0}}
    reads = iter([state if seen_before else None] * 14)
    done = state | {"status": "failed", "error": "Stopped at $0.05"}
    run = render.Run(
        SimpleNamespace(api=hub, read_json=lambda _: next(reads, done), url=str),
        "p",
        "r",
        {"kind": "image", "fleet": [], "launched": 0, "shots": {}, "actual": {}},
    )
    monkeypatch.setattr(render, "time", jobs_api.time)
    monkeypatch.setattr(render.Run, "finalize", lambda *_: None)
    with pytest.raises(render.RenderError, match="Stopped at"):
        run.wait()


def test_a_worker_that_is_first_waits_for_its_coordinator(tmp_path, monkeypatch):
    state, waited = tmp_path / "state.json", []

    def sleep(seconds):
        waited.append(seconds)
        if len(waited) == 5:
            state.write_text("{}")

    monkeypatch.setattr(work, "time", SimpleNamespace(monotonic=time.monotonic, sleep=sleep))
    work.wait_for_lead(state)
    assert len(waited) == 5


@pytest.mark.parametrize("late", [False, True])
def test_the_coordinator_waits_for_its_files(tmp_path, late):
    sent = {}
    api = SimpleNamespace(run_job=lambda **options: sent.update(options) or SimpleNamespace(id="x"))
    jobs_api.Launcher(jobs_api.Launch(api), "me/b", "p", "r", 600, 300).coordinator()
    command = [part.replace(jobs_api.PROJECT_MOUNT, f"{tmp_path}/project").replace(jobs_api.RUN_MOUNT, f"{tmp_path}/run")
               for part in sent["command"]]  # fmt: skip
    command[command.index("python3") :] = ["echo", "started"]
    code = tmp_path / "project/runs/r/code/hf_blender/remote/coordinator.py"
    for file in (code, tmp_path / "run/job.json"):
        file.parent.mkdir(parents=True)
    code.write_text("x")
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    if late:
        time.sleep(0.6)
        assert process.poll() is None
    (tmp_path / "run/job.json").write_text("{}")
    assert process.communicate(timeout=20)[0] == "started\n"


def test_a_cancelled_job_without_an_end_does_not_cost_until_now():
    start = datetime(2026, 12, 24, 22, 49, 10, tzinfo=timezone.utc)
    job = SimpleNamespace(started_at=start, finished_at=None, flavor="gpu", status=SimpleNamespace(stage="CANCELED"))
    assert jobs_api.seconds(job) == 0 and jobs_api.cost(job, {"gpu": 1.0}) == 1
    ended = start.timestamp() + 90
    assert jobs_api.seconds(job, ended) == 90 and jobs_api.cost(job, {"gpu": 1.0}, ended) == 2


def test_a_large_coordinator_that_does_not_come_is_replaced(no_waiting):
    """A run used to fail after 5 minutes when no large CPU machine was free."""
    hub, said = Hub(), []

    def inspect(job_id):
        job = hub.jobs[job_id]
        waits = job.flavor == "cpu-performance" and job.status.stage != "CANCELED"
        return SimpleNamespace(status=SimpleNamespace(stage="SCHEDULING" if waits else job.status.stage), url="")

    hub.inspect_job = inspect
    with jobs_api.Launch(hub) as launch:
        job = jobs_api.Launcher(launch, "me/bucket", "p", "r", 600, 300).lead("cpu-performance", said.append)
    assert job.flavor == "cpu-upgrade" and hub.running == [job.id] and "no cpu-performance" in said[0]
