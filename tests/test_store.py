import http.server
import logging
import threading
from types import SimpleNamespace

import pytest
from huggingface_hub import HfApi
from huggingface_hub.errors import HfHubHTTPError

from hf_blender import store
from hf_blender.store import Store


@pytest.fixture
def flaky_hub():
    """A server that drops the first connection, is busy for the second, then answers."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if len(seen) == 1:
                self.connection.close()
                return
            body = b'{"status": "done"}'
            self.send_response(503 if len(seen) == 2 else 404 if "missing" in self.path else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen
    server.shutdown()


def test_reading_survives_a_dropped_connection_and_a_busy_server(flaky_hub):
    endpoint, seen = flaky_hub
    store = Store(HfApi(endpoint=endpoint, token=False), bucket="me/projects")
    assert store.read_json("film/runs/1/state.json") == {"status": "done"}
    assert len(seen) == 3
    assert store.read("missing.json") is None
    assert len(seen) == 4


def test_small_files_have_a_second_way(monkeypatch):
    asked, files = [], {"a.json": b"{}"}

    def no_way(self, path):
        asked.append(path)
        raise ConnectionResetError

    def download(bucket, wanted):
        for path, local in wanted:
            if path in files:
                local.write_bytes(files[path])

    monkeypatch.setattr(Store, "_read", no_way)
    store = Store(SimpleNamespace(download_bucket_files=download), bucket="me/projects")
    assert store.read_json("a.json") == {} and store.read("missing.json") is None
    assert asked == ["a.json"] * 2  # and never again the way that does not work


def test_new_attempts_are_announced_once_and_only_when_it_lasts(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(store.time, "monotonic", lambda: clock[0])
    for name in ("quiet_until", "since", "last"):
        monkeypatch.setattr(store._in_words, name, 0.0)
    logger, seen = logging.getLogger("huggingface_hub.utils._http"), []
    handler = logging.Handler()
    handler.emit = lambda record: seen.append(record.getMessage())
    logger.addHandler(handler)
    for _ in range(3):  # a minute apart: small troubles
        logger.warning("'boom' thrown while requesting GET https://huggingface.co/x")
        logger.warning("Retrying in 1s [Retry 1/5].")
        clock[0] += 60
    assert seen == []
    for _ in range(4):  # one that lasts
        logger.warning("Retrying in 8s [Retry 1/5].")
        clock[0] += 8
    assert seen == ["The Hub does not answer well: trying again by itself."]
    clock[0] += 300
    logger.warning("Rate limited. Waiting 45.0s before retry [Retry 1/5].")
    logger.removeHandler(handler)
    assert seen[1:] == ["The Hub asks us to slow down (too many requests), 45 s to wait: trying again by itself."]


def test_download_only_takes_files_inside_the_requested_folder(tmp_path, monkeypatch):
    bucket = Store(bucket="me/projects")
    listed = {"p/out/sub/film.mp4": 42, "p/out-old/film.mp4": 10}
    monkeypatch.setattr(bucket, "files", lambda prefix: listed)
    monkeypatch.setattr(bucket, "fetch", lambda files: list(files.values()))
    assert bucket.download("p/out", tmp_path) == [tmp_path / "sub/film.mp4"]
    assert bucket.download("p/out/", tmp_path) == [tmp_path / "sub/film.mp4"]


@pytest.mark.parametrize("name", ["../film.mp4", "/film.mp4", "link/film.mp4"])
def test_download_rejects_paths_outside_the_target_before_fetching(tmp_path, monkeypatch, name):
    bucket = Store(bucket="me/projects")
    target = tmp_path / "out"
    target.mkdir()
    (target / "link").symlink_to(tmp_path, target_is_directory=True)
    monkeypatch.setattr(bucket, "files", lambda prefix: {"p/out/ok.jpg": 10, f"p/out/{name}": 42})
    monkeypatch.setattr(bucket, "fetch", lambda files: pytest.fail("download started"))
    with pytest.raises(store.UserError, match="outside"):
        bucket.download("p/out", target)


def test_fetch_does_not_report_an_old_local_file_as_a_new_download(tmp_path, monkeypatch):
    api = HfApi(token=False)
    monkeypatch.setattr(api, "get_bucket_paths_info", lambda *args, **kwargs: [])
    local = tmp_path / "film.mp4"
    local.write_bytes(b"previous version")
    with pytest.raises(store.UserError, match="film.mp4"):
        Store(api, bucket="me/projects").fetch({"p/out/film.mp4": local})
    assert local.read_bytes() == b"previous version"


class NewUser:
    """The bucket API of somebody who has no bucket."""

    endpoint = "https://hub"

    def __init__(self, status=404):
        self.status, self.files, self.batches = status, None, []

    def whoami(self):
        return {"name": "me"}

    def create_bucket(self, name, **options):
        assert name == "me/blender-projects" and options["private"] is True
        self.files = {}

    def _open(self):
        if self.files is None:
            response = SimpleNamespace(status_code=self.status, headers={}, request=None)
            raise HfHubHTTPError(f"{self.status}: Bucket Not Found", response=response)

    def bucket_info(self, name):
        self._open()

    def list_bucket_tree(self, *_, **__):
        self._open()
        return []

    def batch_bucket_files(self, name, add):
        if self.files is None:
            raise ConnectionError("Network error: HTTP status client error (404 Not Found), domain: xet-write-token")
        self.batches.append([target for _, target in add])


def test_the_first_command_of_somebody_new_creates_the_bucket():
    for use in (lambda s: s.files("film/"), lambda s: s.folders(), lambda s: s.upload({"a": b"x"})):
        api = NewUser()
        use(Store(api))
        assert api.files == {}
    assert api.batches == [["a"]]


def test_a_bucket_that_was_named_or_is_refused_is_not_created():
    for api, name in ((NewUser(), "me/typo"), (NewUser(403), None)):
        with pytest.raises((store.UserError, HfHubHTTPError)):
            Store(api, name).files("film/")
        assert api.files is None


def test_the_file_that_says_all_is_there_comes_last(tmp_path):
    """A coordinator that is there already starts when it sees job.json."""
    large, calls = tmp_path / "large.blend", []
    large.write_bytes(b"x" * (store.SENT_ONCE + 1))
    api = SimpleNamespace(
        batch_bucket_files=lambda _, add=(), copy=(): calls.append([pair[-1] for pair in [*add, *copy]]),
        get_bucket_paths_info=lambda _, paths: [SimpleNamespace(path=path, xet_hash="h") for path in paths],
    )
    Store(api, "me/b").upload({"job.json": b"{}", "a/large.blend": large, "b/large.blend": large}, last="job.json")
    assert calls == [["a/large.blend"], ["b/large.blend"], ["job.json"]]
