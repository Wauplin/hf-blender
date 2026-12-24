import http.server
import logging
import threading

import pytest
from huggingface_hub import HfApi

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


def test_new_attempts_are_announced_once_in_plain_words(monkeypatch):
    monkeypatch.setattr(store._in_words, "quiet_until", 0)
    logger, seen = logging.getLogger("huggingface_hub.utils._http"), []
    handler = logging.Handler()
    handler.emit = lambda record: seen.append(record.getMessage())
    logger.addHandler(handler)
    for _ in range(3):
        logger.warning("'boom' thrown while requesting GET https://huggingface.co/x")
        logger.warning("Rate limited. Waiting 12.0s before retry [Retry 1/5].")
    logger.removeHandler(handler)
    assert seen == ["The Hub asks us to slow down (too many requests), 12 s to wait: trying again by itself."]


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
