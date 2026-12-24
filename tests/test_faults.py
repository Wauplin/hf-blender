"""What breaks between machines: lost replies, failed uploads, cancelled coordinators, launches that fail halfway. And what
several processes in a job cost."""

import itertools
import json
import os
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf_blender import cli, estimate, measure, spec, store
from hf_blender import jobs as jobs_api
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


@pytest.mark.parametrize("cap", [0, -1])
def test_a_cap_of_nothing_is_refused(cap):
    with pytest.raises(spec.UserError, match="max-usd"):
        estimate.check_cap(cap, None)


def test_an_unmeasured_fleet_above_the_cap_is_refused():
    prices = {"gpu": 0.05, "cpu-upgrade": 0.0005}
    with pytest.raises(spec.UserError, match="only to start"):
        estimate.check_start([("gpu", 30)], prices, max_usd=2.0)
    estimate.check_start([("gpu", 30)], prices, max_usd=5.0)


# ---- launching and stopping


def test_a_launch_that_fails_halfway_leaves_nothing(monkeypatch):
    started, cancelled = [], []

    class Api:
        def run_job(self, flavor, **_):
            if len(started) == 3:
                raise RuntimeError("503")
            started.append(SimpleNamespace(id=f"job-{len(started)}", flavor=flavor))
            return started[-1]

        def cancel_job(self, job_id):
            cancelled.append(job_id)

        def list_jobs(self, **_):
            return []  # the list is late

    launcher = jobs_api.Launcher(Api(), "me/bucket", "p", "r", 600, 300)
    with pytest.raises(RuntimeError):
        launcher.workers([("gpu", 8)])
    launcher.cancel()
    assert sorted(cancelled) == ["job-0", "job-1", "job-2"]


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
    launcher = jobs_api.Launcher(api, "me/b", "p", "r", job.timeout, job.queue_timeout)
    launcher.solo("gpu")
    assert sent["timeout"] == 90 and sent["scheduling_timeout"] == 600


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
