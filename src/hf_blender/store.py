"""The bucket: list, upload, download. A thin layer over huggingface_hub so that nothing else knows about its API."""

import json
import logging
import os
import re
import time
from functools import cached_property
from pathlib import Path
from urllib.parse import quote

from huggingface_hub import HfApi
from huggingface_hub.errors import EntryNotFoundError, HfHubHTTPError
from huggingface_hub.utils import disable_progress_bars, hf_raise_for_status, http_backoff

from .layout import DEFAULT_BUCKET_NAME, parse_frame_name, run_dir, shot_dir
from .spec import UserError

disable_progress_bars()


def _in_words(record: logging.LogRecord) -> bool:
    """huggingface_hub announces each new attempt of a request in technical words, and several requests run at once: say
    once a minute what happens. The last failure still raises."""
    text = record.getMessage()
    limited = re.match(r"Rate limited. Waiting (\d+)", text)
    if not limited and not text.startswith("Retrying in"):
        return "thrown while requesting" not in text
    if time.monotonic() < _in_words.quiet_until:
        return False
    _in_words.quiet_until = time.monotonic() + 60
    why = f"asks us to slow down (too many requests), {limited[1]} s to wait" if limited else "does not answer well"
    record.msg, record.args = f"The Hub {why}: trying again by itself.", ()
    return True


_in_words.quiet_until = 0.0
logging.getLogger("huggingface_hub.utils._http").addFilter(_in_words)


class Store:
    """One bucket. `HF_BLENDER_BUCKET=owner/name` overrides the default `<you>/blender-projects`."""

    def __init__(self, api: HfApi | None = None, bucket: str | None = None):
        self.api = api or HfApi(library_name="hf-blender")
        self._bucket = bucket or os.environ.get("HF_BLENDER_BUCKET")

    @cached_property
    def user(self) -> str:
        try:
            return self.api.whoami()["name"]
        except Exception as error:
            raise UserError(f"Not logged in to Hugging Face ({error}). Run: hf auth login") from None

    @cached_property
    def bucket(self) -> str:
        return self._bucket or f"{self.user}/{DEFAULT_BUCKET_NAME}"

    def url(self, path: str = "") -> str:
        return f"hf://buckets/{self.bucket}/{path}"

    def create(self) -> None:
        """Private, unless it exists already: then it stays as it is, see `private`."""
        self.api.create_bucket(self.bucket, private=True, exist_ok=True, description="hf-blender projects")

    @property
    def private(self) -> bool:
        return bool(self.api.bucket_info(self.bucket).private)

    @property
    def public_warning(self) -> str:
        return (
            f"WARNING: bucket {self.bucket} is PUBLIC: anybody can read your scenes, assets and videos. Make it private "
            "in its settings, or use another one with HF_BLENDER_BUCKET=owner/name."
        )

    def files(self, prefix: str = "") -> dict[str, int]:
        """`{path: size}` of every file under a folder. Empty when the folder does not exist."""
        try:
            tree = self.api.list_bucket_tree(self.bucket, prefix or None, recursive=True)
            return {item.path: item.size for item in tree if hasattr(item, "size")}
        except HfHubHTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                if prefix and "bucket" not in str(error).lower():
                    return {}
                self._check_bucket()
                return {}
            raise

    def folders(self, prefix: str = "") -> list[str]:
        """Names of the direct subfolders."""
        base = f"{prefix.rstrip('/')}/" if prefix else ""
        try:
            tree = list(self.api.list_bucket_tree(self.bucket, base or None, recursive=False))
        except HfHubHTTPError as error:
            if error.response is not None and error.response.status_code == 404:
                self._check_bucket()
                return []
            raise
        return sorted(item.path.rstrip("/").rsplit("/", 1)[-1] for item in tree if not hasattr(item, "size"))

    def _check_bucket(self) -> None:
        try:
            self.api.bucket_info(self.bucket)
        except HfHubHTTPError:
            raise UserError(f"Bucket {self.bucket} does not exist or is not yours. Run: hf blender init") from None

    def upload(self, files: dict[str, str | Path | bytes]) -> None:
        """`{path in the bucket: local file or bytes}`."""
        if files:
            self.api.batch_bucket_files(self.bucket, add=[(source, target) for target, source in files.items()])

    def write_json(self, path: str, data: dict) -> None:
        self.upload({path: json.dumps(data, indent=1).encode()})

    def read(self, path: str) -> bytes | None:
        """A small file. One plain request: 5 times faster than download_bucket_files, which matters when polling.

        A dropped connection or a busy server is tried again: it must not end the client of a run that goes on.
        """
        url = f"{self.api.endpoint}/buckets/{self.bucket}/resolve/{quote(path)}"
        response = http_backoff("GET", url, headers=self.api._build_hf_headers(), follow_redirects=True, timeout=30)
        if response.status_code == 404:
            return None
        hf_raise_for_status(response)
        return response.content

    def read_json(self, path: str) -> dict | None:
        """None when the file does not exist (or is being rewritten)."""
        content = self.read(path)
        try:
            return json.loads(content) if content else None
        except ValueError:
            return None

    def download(self, folder: str, target: Path) -> list[Path]:
        """Everything under a bucket folder, into a local folder."""
        prefix = f"{folder.rstrip('/')}/" if folder else ""
        root = target.resolve()
        files = {}
        for path in self.files(prefix):
            if not path.startswith(prefix):
                continue
            relative = Path(path[len(prefix) :])
            local = target / relative
            if relative.anchor or ".." in relative.parts or not local.resolve().is_relative_to(root):
                raise UserError(f"Refusing to download {path!r} outside {target}.")
            files[path] = local
        return self.fetch(files)

    def fetch(self, files: dict[str, Path]) -> list[Path]:
        """`{path in the bucket: local file}`."""
        for local in files.values():
            local.parent.mkdir(parents=True, exist_ok=True)
        if files:
            try:
                self.api.download_bucket_files(self.bucket, list(files.items()), raise_on_missing_files=True)
            except EntryNotFoundError as error:
                raise UserError(f"Download incomplete: {error}") from error
        return sorted(files.values())

    # ---- project-aware shortcuts

    def frames(self, project: str, key: str, files: dict[str, int] | None = None) -> set[int]:
        """Frames already rendered for a shot key."""
        prefix = f"{shot_dir(project, key)}/frames/"
        paths = files if files is not None else self.files(prefix)
        numbers = (parse_frame_name(path) for path, size in paths.items() if path.startswith(prefix) and size)
        return {number for number in numbers if number is not None}

    def runs(self, project: str) -> list[str]:
        return self.folders(f"{project}/runs")

    def projects(self) -> list[str]:
        return [name for name in self.folders() if not name.startswith(("_", "."))]

    def run_file(self, project: str, run: str, name: str) -> dict | None:
        return self.read_json(f"{run_dir(project, run)}/{name}")
