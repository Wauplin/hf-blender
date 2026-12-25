import http.server
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from hf_blender import space_client
from hf_blender.space_client import Space, SpaceError

GLB = b"glTF" + bytes(3000)
FILE = {"path": "/tmp/gradio/ab/model.glb", "orig_name": "model.glb", "size": len(GLB), "url": "https://evil.example/x"}
FILE["meta"] = {"_type": "gradio.FileData"}
ANSWER = [[FILE], {"seed": 1}]


def said(kind, **fields):
    return {"msg": kind, **fields}


def failure(title, error):
    return [said("process_starts"), said("process_completed", success=False, title=title, output={"error": error})]


GOOD = [
    said("estimation", rank=2, queue_size=3),
    said("process_starts"),
    said("log", log="Successfully acquired a GPU", level="success", title="ZeroGPU queue"),
    said("heartbeat"),
    said("progress", progress_data=[{"progress": 0.5, "desc": "painting"}]),
    said("process_generating", success=True, output={"data": [None, None]}),
    said("process_completed", success=True, output={"data": ANSWER}),
    said("close_stream"),
]


class FakeSpace:
    """Gradio's three routes, and what the Hub says of the Space."""

    def __init__(self):
        self.messages, self.stages, self.requests, self.status = GOOD, ["RUNNING"], [], {}
        self.pause, self.quota, self.left = 0.0, SimpleNamespace(remaining=2400, resets_at=None), threading.Event()
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def answer(self, body, kind="application/json"):
                fake.requests.append((self.command, self.path.split("?")[0], self.headers.get("authorization")))
                route = self.path.split("/")[2].split("=")[0].split("?")[0] if self.path.count("/") > 1 else ""
                codes = fake.status.get(route, [])
                code = codes.pop(0) if codes else 200
                body = body if code == 200 else b'{"detail": "sorry"}'
                self.send_response(code)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                content = self.rfile.read(int(self.headers["content-length"]))
                if self.path.endswith("/upload"):
                    fake.uploaded = content
                    return self.answer(b'["/tmp/gradio/cd/photo.jpg"]')
                fake.body = json.loads(content)
                self.answer(b'{"event_id": "e1"}')

            def do_GET(self):
                if "/file=" in self.path:
                    return self.answer(GLB, "model/gltf-binary")
                if "/queue/data" not in self.path:
                    return self.answer(b"awake", "text/html")
                fake.requests.append(("GET", self.path, self.headers.get("authorization")))
                self.send_response(200)
                self.send_header("content-type", "text/event-stream")
                self.end_headers()
                try:
                    for message in fake.messages:
                        self.wfile.write(f"data: {json.dumps(message)}\n\n".encode())
                        self.wfile.flush()
                        time.sleep(fake.pause)
                except OSError:
                    fake.left.set()

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.host = f"http://127.0.0.1:{self.server.server_port}"

    # the part of HfApi that the client uses
    endpoint = "https://huggingface.co"

    def space_info(self, name):
        stage = self.stages.pop(0) if len(self.stages) > 1 else self.stages[0]
        return SimpleNamespace(host=self.host, runtime=SimpleNamespace(stage=stage))

    def get_zero_gpu_quota(self):
        return self.quota

    def _build_hf_headers(self):
        return {"authorization": "Bearer hf_mine"}


@pytest.fixture
def fake(monkeypatch):
    clock = SimpleNamespace(monotonic=time.monotonic, sleep=lambda seconds: time.sleep(min(seconds, 0.01)))
    monkeypatch.setattr(space_client, "time", clock)
    fake = FakeSpace()
    yield fake
    fake.server.shutdown()


@pytest.fixture
def space(fake):
    fake.events = []
    return Space("me/assets", api=fake, follow=fake.events.append)


def failed(space, **options) -> SpaceError:
    with pytest.raises(SpaceError) as caught:
        space.call("make", {}, **options)
    return caught.value


def test_a_call_sends_the_photo_and_brings_the_files_home(space, fake, tmp_path):
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"pixels")
    done = space.call("make", {"image": photo, "settings": {"seed": 1}}, tmp_path / "robot", need=120)
    assert done.files["model.glb"].read_bytes() == GLB
    assert done.data == [[str(tmp_path / "robot/model.glb")], {"seed": 1}]
    assert set(done.seconds) == {"ready", "upload", "queue", "run", "download", "total"}
    assert b"pixels" in fake.uploaded
    assert fake.body["image"]["path"] == "/tmp/gradio/cd/photo.jpg" and fake.body["settings"] == {"seed": 1}
    assert [str(event) for event in fake.events] == [
        "uploading: photo.jpg",
        "queued: 2 before you",
        "gpu: asking for a GPU",
        "running: Successfully acquired a GPU",
        "running: 50% painting",
        "downloading: model.glb",
    ]
    assert all(token == "Bearer hf_mine" for *_, token in fake.requests)


def test_a_file_name_cannot_leave_the_folder(space, fake, tmp_path):
    file = {**FILE, "orig_name": "../../outside.glb"}
    fake.messages = [said("process_completed", success=True, output={"data": [file]})]
    space.call("make", {}, tmp_path / "in")
    assert [path.name for path in tmp_path.rglob("*.glb")] == ["outside.glb"]
    assert (tmp_path / "in/outside.glb").is_file()


def test_a_file_cut_short_is_not_kept(space, fake, tmp_path):
    fake.messages = [said("process_completed", success=True, output={"data": [{**FILE, "size": 9}]})]
    assert failed(space, out=tmp_path).kind == "lost"
    assert not list(tmp_path.iterdir())


def test_only_the_free_steps_are_tried_again(space, fake, tmp_path):
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"pixels")
    fake.status = {"upload": [502, 503], "file": [500]}
    assert space.call("make", {"image": photo}, tmp_path).files
    fake.status, fake.requests = {"call": [500]}, []
    assert failed(space).kind == "lost"
    assert len(fake.requests) == 1


@pytest.mark.parametrize(
    "title, text, kind, wait, words",
    [
        (
            "ZeroGPU quota exceeded",
            "You have exceeded your Pro ZeroGPU quota (120s requested vs. 31s left). Try again in 5:30:00. Add credits",
            "quota",
            19800,
            "this needs 120 s of GPU time, you have 31 s left today. It comes back in 5 h 30.",
        ),
        (
            "ZeroGPU quota exceeded",
            "You have exceeded your quota. Try again in 1 day, 0:00:10",
            "quota",
            86410,
            "exceeded",
        ),
        (
            "ZeroGPU quota exceeded",
            "You have exceeded your ZeroGPU runs limit. Authenticate with a Hugging Face token for more quota - https://x",
            "login",
            None,
            "hf auth login",
        ),
        ("ZeroGPU illegal duration", "The requested GPU duration (900s) is larger", "quota", None, "too long"),
        (
            "ZeroGPU queue timeout",
            "No GPU was available after 60s. Retry later",
            "busy",
            300,
            "No ZeroGPU GPU was free",
        ),
        ("ZeroGPU worker error", "GPU task aborted", "aborted", None, "longer than announced"),
        ("OutOfMemoryError", "CUDA out of memory. Tried to allocate 2 GiB", "memory", None, "too much for the memory"),
        ("Refused", "seed: 'x' is not a int.", "refused", None, "seed"),
        ("Error", None, "lost", None, "did not say why"),
    ],
)
def test_what_zerogpu_says_becomes_what_to_do(space, fake, title, text, kind, wait, words):
    fake.messages = failure(title, text)
    error = failed(space)
    assert (error.kind, error.wait) == (kind, wait)
    assert words in str(error)


def test_no_call_that_the_quota_would_refuse(space, fake):
    fake.quota = SimpleNamespace(remaining=50, resets_at=datetime.now(timezone.utc) + timedelta(hours=2, seconds=20))
    error = failed(space, need=120)
    assert error.kind == "quota" and 7100 < error.wait < 7300 and "2 h 00" in str(error)
    assert not fake.requests


def test_a_sleeping_space_is_woken(space, fake, tmp_path):
    fake.stages = ["SLEEPING", "APP_STARTING", "RUNNING"]
    assert space.call("make", {}, tmp_path).files
    assert fake.requests[0][:2] == ("GET", "/")
    assert [str(event) for event in fake.events[:2]] == ["waking: sleeping", "waking: app starting"]


@pytest.mark.parametrize("stage, kind", [("PAUSED", "paused"), ("BUILD_ERROR", "broken"), ("BUILDING", "starting")])
def test_a_space_that_cannot_answer(space, fake, stage, kind):
    fake.stages = [stage]
    with pytest.raises(SpaceError) as caught:
        space.ready(timeout=0)
    assert caught.value.kind == kind


def test_a_full_queue_and_a_queue_too_long(space, fake):
    fake.status = {"call": [503]}
    assert failed(space).kind == "busy"
    fake.messages, fake.pause = [said("estimation", rank=9, queue_size=9)] * 50, 0.02
    error = failed(space, queue_timeout=0.1)
    assert error.kind == "busy" and not error.spent
    assert fake.left.wait(5)  # the place in the queue is given back


def test_a_cut_connection_says_that_the_work_may_be_done(space, fake):
    fake.messages = GOOD[:5]
    error = failed(space)
    assert error.kind == "lost" and error.spent


def test_ctrl_c_leaves_the_queue(space, fake):
    fake.messages, fake.pause = [said("estimation", rank=3, queue_size=4)] * 200, 0.02

    def stop(event):
        raise KeyboardInterrupt

    space.follow = stop
    with pytest.raises(KeyboardInterrupt):
        space.call("make", {})
    assert fake.left.wait(5)


def test_what_a_job_may_do_instead(space, fake):
    fake.messages = failure("ZeroGPU quota exceeded", "You have exceeded your ZeroGPU runs limit. Authenticate with a Hugging Face token")
    assert failed(space).elsewhere
    fake.messages = failure("Refused", "seed: between 0 and 9.")  # a Job would refuse it too, for money
    assert not failed(space).elsewhere
    fake.messages, fake.status = GOOD, {"upload": [413]}
    with pytest.raises(SpaceError, match="too large") as caught:
        space.call("make", {"image": Path(__file__)})
    assert caught.value.elsewhere


def test_no_network_is_an_answer_too(space, fake):
    def cut(*_):
        raise space_client.NetworkError("no route")

    fake.get_zero_gpu_quota = cut
    assert space.check_quota(60) == float("inf")
    fake.space_info = cut
    assert failed(space).kind == "lost"


def test_something_that_is_no_recipe_of_ours(space, fake):
    for data in ([], ["hello"], [{"api": 1}]):
        fake.messages = [said("process_completed", success=True, output={"data": data})]
        with pytest.raises(SpaceError, match="not made from a recipe") as caught:
            space.plan({})
        assert caught.value.elsewhere


def test_a_space_of_another_version_is_not_called(space, fake):
    fake.messages = [said("process_completed", success=True, output={"data": [{"api": 1, "quota_seconds": 43.5}]})]
    assert space.plan({"takes": 1})["quota_seconds"] == 43.5
    fake.messages = [said("process_completed", success=True, output={"data": [{"api": 2}]})]
    with pytest.raises(SpaceError, match="hf extensions update blender") as caught:
        space.plan({})
    assert caught.value.kind == "version" and caught.value.elsewhere
