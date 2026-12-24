import http.server
import threading

import pytest
from huggingface_hub import HfApi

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
