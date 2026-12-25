"""The Jobs API: launch the jobs of a run, find them, stop them, and read what they really cost."""

import os
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from huggingface_hub import HfApi, JobInfo, Volume
from huggingface_hub.errors import HfHubHTTPError
from huggingface_hub.utils import get_session, hf_raise_for_status

from .billing import STATUS_LAG_SECONDS, billed_minutes
from .layout import PROJECT_MOUNT, RUN_MOUNT, run_dir
from .spec import UserError

# Pinned by digest: a new image cannot change frames unless we choose it here (then see spec.ENVIRONMENT).
DEFAULT_IMAGE = (
    "cr.hf.co/wauplin/hf-scene-runtime:5.2.6-1"
    "@sha256:80d88e0068f87ed431c2b1bb119cf2c5cd916fdbb923144e88d973a410481433"
)
IMAGE = os.environ.get("HF_SCENE_IMAGE") or DEFAULT_IMAGE
COORDINATOR_FLAVOR = "cpu-upgrade"
LABEL = {"hf-scene": "1"}  # every job we start has it, and we never touch a job without it
LABELS = (LABEL, {"hf-blender": "1"})  # old name: jobs until 26 December 2026. Read, so that they show with their costs, never written
OURS = ("hf-scene", "group", "project", "run", "role", "launch")  # labels that HF_SCENE_LABELS cannot change
ACTIVE = ("RUNNING", "SCHEDULING")
LARGE_LEAD_SECONDS = 30  # a larger coordinator than usual saves about that much
LATE_SECONDS = 15  # how long a job whose creation got no reply may take to appear in the list


def extra_labels() -> dict[str, str]:
    """`HF_SCENE_LABELS="agent=core,team=x"` adds labels to every job. It never replaces ours."""
    pairs = (pair.strip().split("=", 1) for pair in os.environ.get("HF_SCENE_LABELS", "").split(",") if "=" in pair)
    return {name: value for name, value in pairs if name not in OURS}


def job_labels(project: str = "", **own: str) -> dict[str, str]:
    """The labels of every job: `group` is the project, so that all jobs of a film are found together. Launch.start adds
    them, nothing else may create a job."""
    ours = {"project": project} if project else {}
    return {**extra_labels(), **own, **ours, **LABEL, "group": project or "hf-scene"}


class Launch:
    """Creates jobs, and cancels them all when the block ends with an error:

        with Launch(api) as launch:
            job = launch.start(api.run_job, project="my-film", labels={"role": ...}, image=...)

    A creation may fail for us and not for the Hub, when only its reply is lost. So each job has a label of this launch,
    and we look for it.
    """

    def __init__(self, api: HfApi):
        self.api, self.name = api, os.urandom(6).hex()
        self.started: set[str] = set()  # ids
        self.unsure = False  # a creation failed, and maybe not for the Hub

    def start(
        self, create: Callable[..., JobInfo], *args, project: str = "", labels: dict[str, str], **options
    ) -> JobInfo:
        """`create` is run_job or run_uv_job. The labels of `job_labels` come by themselves."""
        try:
            job = create(*args, labels=job_labels(project, **{**labels, "launch": self.name}), **options)
        except BaseException as error:
            response = getattr(error, "response", None) if isinstance(error, HfHubHTTPError) else None
            refused = response is not None and 400 <= response.status_code < 500
            self.unsure = self.unsure or not refused
            raise
        self.started.add(job.id)
        return job

    def __enter__(self) -> "Launch":
        return self

    def __exit__(self, kind, error, _) -> None:
        if error is not None:
            try:
                self.cancel()
            except JobsLeft as left:
                raise JobsLeft(f"{error}\n{left}") from error

    def cancel(self) -> None:
        """Raises JobsLeft, with the commands to type, when some job may still run."""
        cancelled, deadline = set(), time.monotonic() + (LATE_SECONDS if self.unsure else 0)
        while True:
            try:
                found, listed = {job.id for job in list_jobs(self.api, active=True, launch=self.name)}, True
            except Exception:
                found, listed = set(), False
            left = _cancel(self.api, (self.started | found) - cancelled)
            cancelled |= (self.started | found) - left
            if time.monotonic() >= deadline:
                break
            time.sleep(2)
        if left:
            raise JobsLeft(_still_running(left))
        if self.unsure and not listed:
            raise JobsLeft(
                "A job may have been created, and the list of jobs does not answer. Look for it, then cancel it by its id:\n"
                f"  hf jobs ps --label launch={self.name}"
            )


class JobsLeft(UserError):
    """Jobs that could not be cancelled go on, and are billed."""


def _still_running(ids: Iterable[str]) -> str:
    commands = "\n".join(f"  hf jobs cancel {name}" for name in sorted(ids))
    return f"WARNING: these jobs could not be cancelled, they may still run and be billed. Cancel them yourself:\n{commands}"


def _cancel(api: HfApi, ids: Iterable[str]) -> set[str]:
    """Cancel jobs, with several attempts. Returns the ones that may still run."""

    def one(name: str) -> bool:
        for pause in (0, 1, 3):
            time.sleep(pause)
            try:
                api.cancel_job(job_id=name)
                return True
            except Exception:
                try:  # it may have ended in between
                    if not is_active(api.inspect_job(job_id=name)):
                        return True
                except Exception:
                    continue
        return False

    ids = list(ids)
    with ThreadPoolExecutor(10) as pool:
        return {name for name, done in zip(ids, pool.map(one, ids)) if not done}


class Launcher:
    """Starts the jobs of one run."""

    def __init__(self, launch: Launch, bucket: str, project: str, run: str, timeout: float, queue_timeout: float):
        self.launch, self.api, self.bucket, self.project, self.run = launch, launch.api, bucket, project, run
        self.timeout, self.queue_timeout = round(timeout), round(queue_timeout)  # seconds

    def coordinator(self, flavor: str = COORDINATOR_FLAVOR, volumes: Iterable[Volume] = ()) -> JobInfo:
        """The CPU job that shares the frames out and makes the video. No GPU job ever does it. `volumes`: more folders."""
        command = ["python3", "-m", "hf_scene.remote.coordinator", PROJECT_MOUNT, self.run, RUN_MOUNT]
        # it may start while its files are still being sent: job.json comes last
        code = f"{PROJECT_MOUNT}/runs/{self.run}/code/hf_scene/remote/coordinator.py"
        waiting = f"for i in $(seq 600); do [ -s {RUN_MOUNT}/job.json ] && [ -s {code} ] && break; sleep 0.2; done"
        command = ["bash", "-c", f'{waiting}; exec "$@"', "coordinator", *command]
        network = {"network_group": self.group, "network_aliases": ["coordinator"]}
        return self._start("coordinator", flavor, command, writes=True, more=volumes, **network)

    def lead(self, flavor: str, on_progress: Callable[[str], None]) -> JobInfo:
        """A running coordinator. Large CPU machines are sometimes all taken: after a short wait, the usual one does it."""
        job = self.coordinator(flavor)
        deadline = time.monotonic() + LARGE_LEAD_SECONDS if flavor != COORDINATOR_FLAVOR else None
        while self.api.inspect_job(job_id=job.id).status.stage == "SCHEDULING":
            if deadline and time.monotonic() > deadline:
                on_progress(
                    f"no {flavor} is free: the coordinator runs on {COORDINATOR_FLAVOR}, the video takes longer"
                )
                if left := _cancel(self.api, [job.id]):
                    raise JobsLeft(_still_running(left))
                return self.lead(COORDINATOR_FLAVOR, on_progress)
            time.sleep(0.5)
        self.wait_until_running(job)
        return job

    def wait_until_running(self, job: JobInfo) -> None:
        """Workers must not start before the coordinator: a name that does not resolve yet is cached for 30 s."""
        while (now := self.api.inspect_job(job_id=job.id)).status.stage == "SCHEDULING":
            time.sleep(0.5)
        if now.status.stage != "RUNNING":
            raise RuntimeError(f"the coordinator job ended as {now.status.stage}: {now.status.message or now.url}")

    def workers(self, fleet: Iterable[tuple[str, int]]) -> list[JobInfo]:
        """GPU workers, in the private network of the coordinator. They only read the bucket."""
        command = ["python3", "-m", "hf_scene.remote.worker", "http://coordinator:8765", PROJECT_MOUNT, self.run]
        flavors = [flavor for flavor, count in fleet for _ in range(count)]
        with ThreadPoolExecutor(10) as pool:
            return list(
                pool.map(lambda f: self._start("worker", f, command, writes=False, network_group=self.group), flavors)
            )

    @property
    def group(self) -> str:
        return f"hfs-{self.run[-40:]}".strip("-")

    def _start(
        self, role: str, flavor: str, command: list[str], writes: bool, more: Iterable[Volume] = (), **network
    ) -> JobInfo:
        code = f"{PROJECT_MOUNT}/runs/{self.run}/code"
        project = {"type": "bucket", "source": self.bucket, "path": self.project, "mount_path": PROJECT_MOUNT}
        volumes = [Volume(**project, read_only=not writes), *more]
        if writes:
            # A mount uploads its files after 2 quiet seconds, or every 30 s while files keep coming. With its own mount,
            # state.json does not wait behind the frames.
            run_folder = run_dir(self.project, self.run)
            volumes.append(Volume(type="bucket", source=self.bucket, path=run_folder, mount_path=RUN_MOUNT))
        return self.launch.start(
            self.api.run_job,
            image=IMAGE,
            command=command,
            env={"PYTHONPATH": code, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"},
            flavor=flavor,
            timeout=self.timeout,
            scheduling_timeout=self.queue_timeout,
            project=self.project,
            labels={"run": self.run, "role": role},
            volumes=volumes,
            **network,
        )


def list_jobs(api: HfApi, active: bool = False, **labels: str) -> list[JobInfo]:
    """Our jobs, newest first, for example `list_jobs(api, run="...")`."""
    return [job for label in LABELS for job in api.list_jobs(labels={**label, **labels}, status=list(ACTIVE) if active else None)]


def cancel(api: HfApi, jobs: list[JobInfo]) -> list[JobInfo]:
    """Cancel those that are still active. Returns them. Raises JobsLeft when some could not be."""
    active = [job for job in jobs if is_active(job) and any(label.items() <= (job.labels or {}).items() for label in LABELS)]
    if left := _cancel(api, [job.id for job in active]):
        raise JobsLeft(_still_running(left))
    return active


def is_active(job: JobInfo) -> bool:
    return job.status.stage in ACTIVE


def seconds(job: JobInfo, ended: float | None = None) -> float:
    """Running time so far. The Hub does not say when a cancelled job ended: `ended`, else it counts for nothing."""
    if not job.started_at:
        return 0.0
    if not job.finished_at and not is_active(job):
        return max(0.0, ended - job.started_at.timestamp()) if ended else 0.0
    return ((job.finished_at or datetime.now(timezone.utc)) - job.started_at).total_seconds()


def cost(job: JobInfo, prices: dict[str, float], ended: float | None = None) -> float:
    """Dollars, from start and end times and the billing rule: equal to the Hub's own figures (`billed`, which come a
    minute later) for 74 of the 75 jobs we compared. `ended`: when a job that still looks active stopped working."""
    if not job.started_at:
        return 0.0
    start = job.started_at.timestamp()
    if job.finished_at:
        end = job.finished_at.timestamp() - STATUS_LAG_SECONDS
    else:  # cancelled, and nobody knows when: at least a minute was paid
        end = ended or (time.time() if is_active(job) else start)
    return billed_minutes(start, max(end, start + 1)) * prices.get(str(job.flavor), 0.0)


def prices(api: HfApi) -> dict[str, float]:
    """`{flavor: dollars per minute}`, live."""
    return {hardware.name: hardware.unit_cost_usd for hardware in api.list_jobs_hardware()}


def billed(api: HfApi) -> dict[str, float]:
    """`{job id: dollars}` from the billing records of the account. Empty when the token cannot read them."""
    try:
        response = get_session().get(
            f"{api.endpoint}/api/settings/billing/usage/jobs", headers=api._build_hf_headers(), timeout=30
        )
        hf_raise_for_status(response)
        return {r["jobId"]: r["totalCostMicroUsd"] / 1e6 for r in response.json()["usage"]["jobDetails"]}
    except Exception:
        return {}
