"""Call a Gradio Space and get its files: upload, wait in the queue, follow, download. The user's own token pays with their
own ZeroGPU time. Knows nothing of what the Space makes.

    space = Space("Wauplin/hf-blender-assets", follow=print)
    done = space.call("make", {"image": Path("robot.jpg"), "seed": 1}, Path("assets/robot"), need=60)
    done.files["robot.glb"], done.data

Two requests make a call: `POST /gradio_api/call/v2/<endpoint>` (named arguments, those left out keep their default) and
`GET /gradio_api/queue/data`, a stream with the position in the queue, the progress and the result. No gradio_client.
"""

import json
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from huggingface_hub import HfApi
from huggingface_hub.errors import HfHubHTTPError, RepositoryNotFoundError
from huggingface_hub.utils import get_session

from .spec import UserError

# What any request of huggingface_hub's session may raise: httpx.HTTPError or httpx2.HTTPError, by version.
NetworkError = next(kind for kind in HfHubHTTPError.__mro__[1:] if kind.__name__ == "HTTPError")
API = 1  # the form of the endpoints of our own Spaces: see recipes/shared/host.py
SILENCE = 60  # seconds without a word before the stream counts as lost. Gradio says something every 15 s
STARTING = ("BUILDING", "RUNNING_BUILDING", "APP_STARTING", "RUNNING_APP_STARTING", "SLEEPING")
ANSWERS = (
    "RUNNING",
    "RUNNING_BUILDING",
    "RUNNING_APP_STARTING",
)  # the last two: the old version while a new one starts


class SpaceError(UserError):
    """`kind` says what happened:

    - `quota`: not enough ZeroGPU time left. `wait`: seconds until there is, when known
    - `login`: the few calls of somebody who is not logged in are used up. ZeroGPU does not say until when
    - `busy`: queue full, or no GPU came in time
    - `asleep`, `starting`: not ready in the time we had. `paused`, `broken`, `missing`: only its owner can help
    - `aborted`: ZeroGPU stopped the task, usually because it was longer than announced
    - `memory`: too much for its GPU. `large`: a file larger than it takes
    - `version`: the Space and this client do not know each other
    - `failed`: the Space's own error. `refused`: it did not accept the inputs
    - `lost`: the connection was cut, we do not know the end

    `spent`: some GPU time may be gone.
    """

    def __init__(self, message: str, kind: str, wait: float | None = None, spent: bool = False):
        super().__init__(message)
        self.kind, self.wait, self.spent = kind, wait, spent

    @property
    def elsewhere(self) -> bool:
        """The same work may succeed on a Job."""
        return self.kind not in ("refused", "failed")


@dataclass
class Event:
    """`stage`: waking, uploading, queued, gpu (waits for one), running or downloading."""

    stage: str
    text: str = ""
    position: int | None = None  # in the queue of the Space, 0 is next
    fraction: float | None = None

    def __str__(self) -> str:
        place = f"{self.position} before you" if self.position else ""
        percent = f"{self.fraction:.0%}" if self.fraction is not None else ""
        return " ".join(filter(None, (f"{self.stage}:", place, percent, self.text))).rstrip(":")


@dataclass
class Done:
    data: list  # what the endpoint returned, with local paths in place of its files
    files: dict[str, Path]
    seconds: dict[str, float] = field(default_factory=dict)  # upload, queue, run, download, total


def in_words(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


class Space:
    """`headers` replaces the ones with the user's token (tests). `patience`: seconds to wait for a Space that sleeps or starts."""

    def __init__(
        self,
        name: str,
        api: HfApi | None = None,
        follow: Callable[[Event], Any] | None = None,
        headers: Callable[[], dict[str, str]] | None = None,
        patience: float = 600,
    ):
        self.name = name
        self.api = api or HfApi(library_name="hf-blender")
        self.follow = follow or (lambda event: None)
        # The token goes to the Space, which ZeroGPU needs to know whose time it is: only name a Space that you trust.
        self.headers = headers or self.api._build_hf_headers
        self.host, self.patience = "", patience

    # ---- before the call

    def ready(self, timeout: float | None = None) -> str:
        """Wait until the Space answers, and wake it when it sleeps. Returns the stage it was in."""
        timeout = self.patience if timeout is None else timeout
        first, end = "", time.monotonic() + timeout
        while True:
            try:
                info = self.api.space_info(self.name)
            except RepositoryNotFoundError:
                raise SpaceError(f"Space {self.name} is not open to your account, or does not exist.", "missing") from None
            except (HfHubHTTPError, NetworkError) as error:
                raise SpaceError(f"The Hub does not say how Space {self.name} is: {error}", "lost") from error
            self.host = (info.host or "").rstrip("/")
            stage = info.runtime.stage if info.runtime else "NO_APP_FILE"
            first = first or stage
            if stage in ANSWERS:
                return first
            page = f"{self.api.endpoint}/spaces/{self.name}"
            if stage in ("PAUSED", "STOPPED"):
                raise SpaceError(f"Space {self.name} is paused: only its owner can restart it, on {page}", "paused")
            if stage not in STARTING:
                raise SpaceError(f"Space {self.name} is broken ({stage}). Its logs: {page}?logs=container", "broken")
            if time.monotonic() >= end:
                asleep = first == "SLEEPING"
                raise SpaceError(
                    f"Space {self.name} is still {stage.lower().replace('_', ' ')} after {timeout:.0f} s. Try again in a few minutes.",
                    "asleep" if asleep else "starting",
                )
            if stage == "SLEEPING":  # any request wakes it
                try:
                    get_session().get(self.host, headers=self.headers(), timeout=30)
                except NetworkError:
                    pass
            self.follow(Event("waking", stage.lower().replace("_", " ")))
            time.sleep(min(3, max(0, end - time.monotonic())))

    def is_open(self) -> bool:
        """Whether this login may call it. Wakes nothing up."""
        try:
            info = self.api.space_info(self.name)
        except RepositoryNotFoundError:
            return False
        if not info.runtime or info.runtime.stage not in ANSWERS or not info.host:
            return True
        return get_session().get(info.host, headers=self.headers(), timeout=30).status_code not in (401, 403, 404)

    def check_quota(self, need: float) -> float:
        """The user's ZeroGPU seconds left. Raises when they are fewer than `need`: ZeroGPU would refuse, or take the
        difference from the user's paid credits without a question."""
        try:
            quota = self.api.get_zero_gpu_quota()
        except (HfHubHTTPError, NetworkError, AttributeError):  # the last: an older huggingface_hub. ZeroGPU itself will say
            return float("inf")
        if quota.remaining >= need:
            return quota.remaining
        wait = _until(quota.resets_at)
        raise SpaceError(_quota_message(need, quota.remaining, wait), "quota", wait)

    def plan(self, settings: dict) -> dict:
        """Of our own Spaces (recipes/shared/page.py): the settings in full, and `quota_seconds`, what a call needs."""
        follow, self.follow = self.follow, lambda event: None
        try:
            data = self.call("plan", {"settings": settings}, queue_timeout=60, timeout=60).data
        finally:
            self.follow = follow
        plan = data[0] if data and isinstance(data[0], dict) else {}
        if isinstance(plan.get("api"), int) and plan["api"] != API:
            what = "hf extensions update blender" if plan["api"] > API else "update or duplicate the Space again"
            raise SpaceError(
                f"Space {self.name} and this hf-blender are of different versions. Run or do: {what}", "version"
            )
        if "api" not in plan or not isinstance(plan.get("quota_seconds"), (int, float)):
            raise SpaceError(f"Space {self.name} is not made from a recipe of hf-blender: it has no plan.", "version")
        return plan

    # ---- the call

    def call(
        self,
        endpoint: str,
        inputs: dict[str, Any],
        out: Path | None = None,
        need: float = 0,
        queue_timeout: float = 300,
        timeout: float = 1800,
    ) -> Done:
        """Each `Path` of `inputs` is uploaded, and each file of the answer goes to `out`.

        need: ZeroGPU seconds that must be left. queue_timeout: seconds to wait before the work starts.
        The call itself is sent once: only steps that spend nothing are tried again. Ctrl-C gives up the place in the
        queue, or stops the work at its next step.
        """
        begin = time.monotonic()
        if need:
            self.check_quota(need)
        self.ready()
        marks = [time.monotonic()]
        body = {name: self._upload(value) if isinstance(value, Path) else value for name, value in inputs.items()}
        marks.append(time.monotonic())
        event = self._join(endpoint, body)
        data, started = self._listen(event, queue_timeout, timeout)
        marks += [started, time.monotonic()]
        files: dict[str, Path] = {}
        data = self._fetch(data, out, files)
        marks.append(time.monotonic())
        spans = zip(("upload", "queue", "run", "download"), zip(marks, marks[1:]))
        seconds = {name: round(b - a, 2) for name, (a, b) in spans}
        return Done(data, files, {**seconds, "ready": round(marks[0] - begin, 2), "total": round(marks[-1] - begin, 2)})

    def _upload(self, path: Path) -> dict:
        self.follow(Event("uploading", path.name))
        with path.open("rb") as file:
            content = file.read()
        reply = self._again("POST", "upload", files={"files": (path.name, content)})
        return {"path": self._answer(reply, 0), "orig_name": path.name, "meta": {"_type": "gradio.FileData"}}

    def _join(self, endpoint: str, body: dict) -> str:
        url = f"{self.host}/gradio_api/call/v2/{endpoint}"
        try:
            reply = get_session().post(url, headers=self._headers(), json=body, timeout=60)
        except NetworkError as error:
            raise SpaceError(f"Space {self.name} did not take the call: {error}", "lost", spent=True) from error
        if reply.status_code == 503:
            raise SpaceError(f"The queue of Space {self.name} is full. Try again in a minute.", "busy", 60)
        self._check(reply)
        return self._answer(reply, "event_id")

    def _listen(self, event: str, queue_timeout: float, timeout: float) -> tuple[list, float]:
        """Follows the call until its end. Closing the stream tells Gradio that nobody waits any more."""
        begin, started, running = time.monotonic(), None, False
        for message in self._messages(event):
            kind, now = message.get("msg"), time.monotonic()
            if kind == "estimation" and not started:
                self.follow(Event("queued", position=message.get("rank")))
            elif kind == "process_starts":
                started = started or now
                self.follow(Event("gpu", "asking for a GPU"))
            elif kind == "log":
                text = message.get("log", "")
                if text == "Successfully acquired a GPU":
                    running = True
                self.follow(Event("running" if running else "gpu", text))
            elif kind == "progress" and message.get("progress_data"):
                unit, running = message["progress_data"][-1], True
                share = unit.get("progress")
                if share is None and unit.get("length"):
                    share = (unit.get("index") or 0) / unit["length"]
                self.follow(Event("running", unit.get("desc") or "", fraction=share))
            elif kind == "process_completed":
                output = message.get("output") or {}
                if message.get("success") and "data" in output:
                    return output["data"], started or now
                raise self._error(output.get("error"), message.get("title") or output.get("title") or "", running)
            elif kind == "unexpected_error":
                raise SpaceError(f"Space {self.name} stopped: {message.get('message')}", "lost", spent=running)
            if not running and now - begin > queue_timeout:
                raise SpaceError(f"No GPU after {queue_timeout:.0f} s in the queue of Space {self.name}.", "busy", 300)
            if now - begin > timeout:
                raise SpaceError(f"Space {self.name} did not finish in {timeout:.0f} s.", "aborted", spent=True)
        raise SpaceError(f"Space {self.name} closed the connection before the end.", "lost", spent=True)

    def _messages(self, event: str) -> Iterator[dict]:
        url, wait = f"{self.host}/gradio_api/queue/data", (30, SILENCE, 30, 30)
        try:
            # A call that names no session is its own session
            query = {"session_hash": event}
            with get_session().stream("GET", url, headers=self._headers(), params=query, timeout=wait) as reply:
                if reply.status_code >= 400:
                    reply.read()
                    self._check(reply)
                for line in reply.iter_lines():
                    if line.startswith("data:"):
                        try:
                            message = json.loads(line[5:])
                        except ValueError:
                            raise SpaceError(f"Space {self.name} did not answer like a Space.", "lost", spent=True) from None
                        yield message
                        if message.get("msg") == "close_stream":
                            return
        except NetworkError as error:
            text = f"The connection to Space {self.name} was cut ({type(error).__name__}). The work may have been done."
            raise SpaceError(text, "lost", spent=True) from error

    def _fetch(self, value: Any, out: Path | None, files: dict[str, Path]) -> Any:
        """Downloads each file found in the answer. Its address is made here: the one in the answer could be anywhere."""
        if isinstance(value, list):
            return [self._fetch(item, out, files) for item in value]
        if not isinstance(value, dict):
            return value
        if not (isinstance(value.get("path"), str) and (value.get("meta") or {}).get("_type") == "gradio.FileData"):
            return {key: self._fetch(item, out, files) for key, item in value.items()}
        if out is None:
            return value
        name = PurePosixPath((value.get("orig_name") or value["path"]).replace("\\", "/")).name
        if name in ("", ".", ".."):
            raise SpaceError(f"Space {self.name} sent a file without a name.", "failed", spent=True)
        self.follow(Event("downloading", name))
        content = self._again("GET", f"file={quote(value['path'])}").content
        if value.get("size") not in (None, len(content)):
            raise SpaceError(f"{name} did not arrive whole.", "lost", spent=True)
        out.mkdir(parents=True, exist_ok=True)
        partial = out / f"{name}.part"
        partial.write_bytes(content)
        files[name] = partial.replace(out / name)
        return str(files[name])

    # ---- requests

    def _headers(self) -> dict[str, str]:
        return {**self.headers(), "x-gradio-user": "api"}  # ZeroGPU then words its errors for a program

    def _again(self, method: str, path: str, **options) -> Any:
        """A request that may be sent twice without harm."""
        for pause in (1, 3, None):
            try:
                url = f"{self.host}/gradio_api/{path}"
                reply = get_session().request(method, url, headers=self._headers(), timeout=300, **options)
                if reply.status_code < 500 or pause is None:
                    self._check(reply)
                    return reply
            except NetworkError as error:
                if pause is None:
                    raise SpaceError(f"Space {self.name} does not answer: {error}", "lost") from error
            time.sleep(pause)

    def _answer(self, reply: Any, key: str | int) -> Any:
        try:
            return reply.json()[key]
        except (ValueError, KeyError, IndexError, TypeError):  # a page of a proxy, for example
            raise SpaceError(f"Space {self.name} did not answer like a Space.", "lost") from None

    def _check(self, reply: Any) -> None:
        if reply.status_code < 400:
            return
        if reply.status_code in (401, 403, 404) and "text/html" in reply.headers.get("content-type", ""):
            raise SpaceError(f"Space {self.name} is not open to your account.", "missing")
        try:
            detail = reply.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = "no detail"
        if reply.status_code == 413:
            raise SpaceError(f"This file is too large for Space {self.name}.", "large")
        if reply.status_code == 429:
            raise SpaceError(f"Space {self.name} gets too many calls. Try again in a minute.", "busy", 60)
        kind = "refused" if reply.status_code < 500 else "lost"
        raise SpaceError(f"Space {self.name} answered {reply.status_code}: {detail}", kind)

    def _error(self, text: str | None, title: str, spent: bool) -> SpaceError:
        if not text:  # ZeroGPU itself failed, not the recipe: those errors have words
            return SpaceError(f"Space {self.name} failed and did not say why. Try again.", "lost", spent=spent)
        if "Authenticate with a Hugging Face token" in text and "exceeded" in text:
            return SpaceError(
                "ZeroGPU: the few free calls without a login are used up. Log in for more (hf auth login).", "login"
            )
        if title in ("ZeroGPU quota exceeded", "ZeroGPU pending credits exceeded"):
            numbers = re.search(r"\((\d+)s requested vs\. (-?\d+)s left\)", text)
            wait = _duration(text)
            if numbers:
                text = _quota_message(int(numbers[1]), int(numbers[2]), wait)
            return SpaceError(text, "quota", wait)
        if title == "Refused":  # by the recipe: see recipes/shared/host.py
            return SpaceError(text, "refused")
        if title == "ZeroGPU illegal duration":
            return SpaceError(f"This is too long for one ZeroGPU task: {text}", "quota")
        if title == "ZeroGPU queue timeout" or text.startswith("No GPU was available"):
            return SpaceError("No ZeroGPU GPU was free. Try again in a few minutes.", "busy", 300)
        if "GPU task aborted" in text:
            return SpaceError(
                "ZeroGPU stopped the work: it took longer than announced, or its GPU failed.", "aborted", spent=True
            )
        if "out of memory" in text or title == "OutOfMemoryError":
            return SpaceError("This is too much for the memory of the Space's GPU.", "memory", spent=True)
        return SpaceError(f"Space {self.name} failed: {text}", "failed", spent=spent)


def _duration(text: str) -> float | None:
    """`Try again in 1 day, 2:03:04`, as Python writes a timedelta."""
    found = re.search(r"in (?:(\d+) days?, )?(\d+):(\d\d):(\d\d)", text)
    if not found:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in found.groups())
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def _until(moment: datetime | str | None) -> float | None:
    if not moment:
        return None
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment.replace("Z", "+00:00"))
    return max(0.0, (moment - datetime.now(timezone.utc)).total_seconds())


def _quota_message(need: float, left: float, wait: float | None) -> str:
    when = f" It comes back in {in_words(wait)}." if wait else ""
    return f"ZeroGPU: this needs {need:.0f} s of GPU time, you have {max(0, left):.0f} s left today.{when}"
