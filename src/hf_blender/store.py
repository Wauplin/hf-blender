"""The bucket: list, upload, download. A thin layer over huggingface_hub so that nothing else knows about its API."""

import json
import logging
import os
import re
import tempfile
import time
import warnings
from functools import cached_property
from pathlib import Path
from urllib.parse import quote

from huggingface_hub import HfApi
from huggingface_hub.errors import EntryNotFoundError, HfHubHTTPError
from huggingface_hub.utils import disable_progress_bars, hf_raise_for_status, http_backoff

from .layout import DEFAULT_BUCKET_NAME, parse_frame_name, run_dir, shot_dir
from .spec import UserError

disable_progress_bars()
SENT_ONCE = 5_000_000  # bytes
LASTS = 20  # seconds of trouble with the Hub before a word is said about it


def _in_words(record: logging.LogRecord) -> bool:
    """huggingface_hub announces each new attempt of a request in technical words, and several requests run at once: say
    what happens when it lasts, once a minute. A second attempt that works is nobody's business. The last failure still raises."""
    text = record.getMessage()
    limited = re.match(r"Rate limited. Waiting (\d+)", text)
    if not limited and not text.startswith("Retrying in"):
        return "thrown while requesting" not in text
    now, waits = time.monotonic(), float(limited[1]) if limited else 0
    if now - _in_words.last > LASTS:
        _in_words.since = now
    _in_words.last = now + waits
    if now < _in_words.quiet_until or now + waits - _in_words.since < LASTS:
        return False
    _in_words.quiet_until = now + 60
    why = f"asks us to slow down (too many requests), {limited[1]} s to wait" if limited else "does not answer well"
    record.msg, record.args = f"The Hub {why}: trying again by itself.", ()
    return True


_in_words.quiet_until = _in_words.since = 0.0
_in_words.last = -LASTS - 1
logging.getLogger("huggingface_hub.utils._http").addFilter(_in_words)


class Store:
    """One bucket. `HF_BLENDER_BUCKET=owner/name` overrides the default `<you>/blender-projects`."""

    def __init__(self, api: HfApi | None = None, bucket: str | None = None):
        self.api = api or HfApi(library_name="hf-blender")
        self._detour = False  # see read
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

    def link(self, path: str, folder: bool = False) -> str:
        """Opens or plays in a browser where somebody who may read the bucket is logged in."""
        return f"{self.api.endpoint}/buckets/{self.bucket}/{'tree' if folder else 'resolve'}/{quote(path)}"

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
        except HfHubHTTPError as error:
            if self._bucket or error.response is None or error.response.status_code != 404:
                raise UserError(f"Bucket {self.bucket} does not exist or is not yours. Run: hf blender init") from None
            self.create()  # the first command of somebody new. One that was named may be a typing mistake

    def upload(self, files: dict[str, str | Path | bytes], last: str = "") -> None:
        """`{path in the bucket: local file or bytes}`. A large file that goes to several places is sent once.
        `last`: the file that says that all the others are there."""
        try:
            self._upload(files, last)
        except (HfHubHTTPError, ConnectionError) as error:  # the second one comes from the part that sends the content
            if "404" not in str(error):
                raise
            self._check_bucket()
            self._upload(files, last)

    def _upload(self, files: dict[str, str | Path | bytes], last: str) -> None:
        first: dict[Path, str] = {}
        copies = {}
        for target, source in files.items():
            if (
                isinstance(source, Path)
                and source.stat().st_size > SENT_ONCE
                and first.setdefault(source, target) != target
            ):
                copies[target] = first[source]
        if add := [(source, target) for target, source in files.items() if target not in copies]:
            late = [pair for pair in add if copies and pair[1] == last]
            self.api.batch_bucket_files(self.bucket, add=[pair for pair in add if pair not in late])
        if copies:
            found = self.api.get_bucket_paths_info(self.bucket, sorted(set(copies.values())))
            hashes = {info.path: info.xet_hash for info in found}
            same = [("bucket", self.bucket, hashes[source], target) for target, source in copies.items()]
            self.api.batch_bucket_files(self.bucket, copy=same)
            if late:
                self.api.batch_bucket_files(self.bucket, add=late)

    def write_json(self, path: str, data: dict) -> None:
        self.upload({path: json.dumps(data, indent=1).encode()})

    def read(self, path: str) -> bytes | None:
        """A small file. One plain request: 5 times faster than download_bucket_files, which matters when polling.

        A dropped connection or a busy server is tried again: it must not end the client of a run that goes on. Small files
        come from another server than large ones; where nobody can reach it (25 Dec 2026, for hours), the slower way works.
        """
        for attempt in () if self._detour else (1, 2):  # with the waits of http_backoff, each command lost 24 s there
            try:
                return self._read(path)
            except HfHubHTTPError:
                raise
            except Exception:  # of the network: the client of huggingface_hub has its own classes for it
                self._detour = attempt == 2
                warnings.filterwarnings("ignore", message="File .* not found in bucket")  # here that is an answer
        with tempfile.TemporaryDirectory() as folder:
            local = Path(folder) / "file"
            self.api.download_bucket_files(self.bucket, [(path, local)])
            return local.read_bytes() if local.is_file() else None

    def _read(self, path: str) -> bytes | None:
        url = f"{self.api.endpoint}/buckets/{self.bucket}/resolve/{quote(path)}"
        response = http_backoff("GET", url, headers=self.api._build_hf_headers(), follow_redirects=True, timeout=30, retry_on_exceptions=())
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

    def download(self, folder: str, target: Path, skip: str | None = None) -> list[Path]:
        """Everything under a bucket folder, into a local folder. `skip`: but what starts with that."""
        prefix = f"{folder.rstrip('/')}/" if folder else ""
        root = target.resolve()
        files = {}
        for path in self.files(prefix):
            if not path.startswith(prefix) or (skip and path.startswith(prefix + skip)):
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
