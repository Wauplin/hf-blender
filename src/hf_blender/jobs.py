"""The Jobs API: launch the jobs of a run, find them, stop them, and read what they really cost."""

import os
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from huggingface_hub import HfApi, JobInfo, Volume
from huggingface_hub.utils import get_session, hf_raise_for_status

from .billing import STATUS_LAG_SECONDS, billed_minutes
from .layout import PROJECT_MOUNT, RUN_MOUNT, run_dir

DEFAULT_IMAGE = "hf.co/spaces/Wauplin/hf-blender-runtime"
IMAGE = os.environ.get("HF_BLENDER_IMAGE") or DEFAULT_IMAGE
COORDINATOR_FLAVOR = "cpu-upgrade"
LABEL = {"hf-blender": "1"}  # every job we start has it, and we never touch a job without it
ACTIVE = ("RUNNING", "SCHEDULING")


def extra_labels() -> dict[str, str]:
    """`HF_BLENDER_LABELS="agent=core,team=x"` adds labels to every job."""
    pairs = os.environ.get("HF_BLENDER_LABELS", "").split(",")
    return dict(pair.split("=", 1) for pair in pairs if "=" in pair)


class Launcher:
    """Starts the jobs of one run."""

    def __init__(self, api: HfApi, bucket: str, project: str, run: str, timeout: float, queue_timeout: float):
        self.api, self.bucket, self.project, self.run = api, bucket, project, run
        self.timeout, self.queue_timeout = round(timeout), round(queue_timeout)  # seconds
        self.started: list[JobInfo] = []

    def solo(self, flavor: str) -> JobInfo:
        """Coordinator and worker in a single job: no network, one bill."""
        command = ["python3", "-m", "hf_blender.remote.coordinator", PROJECT_MOUNT, self.run, RUN_MOUNT, "--solo"]
        return self._start("solo", flavor, command, writes=True)

    def coordinator(self, flavor: str = COORDINATOR_FLAVOR) -> JobInfo:
        command = ["python3", "-m", "hf_blender.remote.coordinator", PROJECT_MOUNT, self.run, RUN_MOUNT]
        network = {"network_group": self.group, "network_aliases": ["coordinator"]}
        return self._start("coordinator", flavor, command, writes=True, **network)

    def wait_until_running(self, job: JobInfo) -> None:
        """Workers must not start before the coordinator: a name that does not resolve yet is cached for 30 s."""
        while (now := self.api.inspect_job(job_id=job.id)).status.stage == "SCHEDULING":
            time.sleep(0.5)
        if now.status.stage != "RUNNING":
            raise RuntimeError(f"the coordinator job ended as {now.status.stage}: {now.status.message or now.url}")

    def workers(self, fleet: Iterable[tuple[str, int]]) -> list[JobInfo]:
        """GPU workers, in the private network of the coordinator. They only read the bucket."""
        command = ["python3", "-m", "hf_blender.remote.worker", "http://coordinator:8765", PROJECT_MOUNT, self.run]
        flavors = [flavor for flavor, count in fleet for _ in range(count)]
        with ThreadPoolExecutor(10) as pool:
            return list(
                pool.map(lambda f: self._start("worker", f, command, writes=False, network_group=self.group), flavors)
            )

    @property
    def group(self) -> str:
        return f"hfb-{self.run[-40:]}".strip("-")

    def _start(self, role: str, flavor: str, command: list[str], writes: bool, **network) -> JobInfo:
        code = f"{PROJECT_MOUNT}/runs/{self.run}/code"
        project = {"type": "bucket", "source": self.bucket, "path": self.project, "mount_path": PROJECT_MOUNT}
        volumes = [Volume(**project, read_only=not writes)]
        if writes:
            # A mount uploads its files after 2 quiet seconds, or every 30 s while files keep coming. With its own mount,
            # state.json does not wait behind the frames.
            run_folder = run_dir(self.project, self.run)
            volumes.append(Volume(type="bucket", source=self.bucket, path=run_folder, mount_path=RUN_MOUNT))
        job = self.api.run_job(
            image=IMAGE,
            command=command,
            env={"PYTHONPATH": code, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"},
            flavor=flavor,
            timeout=self.timeout,
            scheduling_timeout=self.queue_timeout,
            labels={**LABEL, "project": self.project, "run": self.run, "role": role, **extra_labels()},
            volumes=volumes,
            **network,
        )
        self.started.append(job)
        return job

    def cancel(self) -> None:
        """Everything that was started, also what the list of jobs does not show yet."""
        for job in self.started:
            try:
                self.api.cancel_job(job_id=job.id)
            except Exception:  # it ended by itself, or the next one can still be cancelled
                continue


def list_jobs(api: HfApi, active: bool = False, **labels: str) -> list[JobInfo]:
    """Our jobs, newest first, for example `list_jobs(api, run="...")`."""
    return list(api.list_jobs(labels={**LABEL, **labels}, status=list(ACTIVE) if active else None))


def cancel(api: HfApi, jobs: list[JobInfo]) -> list[JobInfo]:
    """Cancel those that are still active. Returns them."""
    active = [job for job in jobs if is_active(job) and (job.labels or {}).get("hf-blender") == "1"]

    def one(job: JobInfo) -> None:
        try:
            api.cancel_job(job_id=job.id)
        except Exception:  # it may have ended in between
            if is_active(api.inspect_job(job_id=job.id)):
                raise

    with ThreadPoolExecutor(10) as pool:
        list(pool.map(one, active))
    return active


def is_active(job: JobInfo) -> bool:
    return job.status.stage in ACTIVE


def seconds(job: JobInfo) -> float:
    """Running time so far."""
    if not job.started_at:
        return 0.0
    return ((job.finished_at or datetime.now(timezone.utc)) - job.started_at).total_seconds()


def cost(job: JobInfo, prices: dict[str, float], ended: float | None = None) -> float:
    """Dollars, from start and end times and the billing rule: equal to the Hub's own figures (`billed`, which come a
    minute later) for 74 of the 75 jobs we compared. `ended`: when a job that still looks active stopped working."""
    if not job.started_at:
        return 0.0
    start = job.started_at.timestamp()
    end = job.finished_at.timestamp() - STATUS_LAG_SECONDS if job.finished_at else ended or time.time()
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
