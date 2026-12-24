"""Launch a run and follow it. This is the API that the CLI and the film layer use.

    run = render(RenderJob(...))          # blocks until the video exists, raises RenderError when it cannot
    run = render(RenderJob(...), detach=True); ...; run.wait()
    Run.open(store, "my-project")         # the latest run, from any machine

The launcher uploads the scene, starts the jobs and may then disappear: the jobs only need the bucket.
"""

import json
import math
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import median

from . import jobs as jobs_api
from .hardware import check_flavors
from .layout import latest_path, new_run_id, run_dir, shot_dir
from .planner import MAX_PROCS, Option, duration, procs_note
from .projects import update_project_page
from .spec import RenderJob, UserError, changes, parse_duration
from .store import Store

PROGRESS_SECONDS = 15  # one line of progress that often, and at each change of stage
ENDED = ("done", "failed", "stopped")


class RenderError(Exception):
    """The run failed. The message holds the reason and what to do."""

    def __init__(self, message: str, run: "Run"):
        super().__init__(message)
        self.run = run


@dataclass
class Before:
    """The version of a shot that was rendered or measured last."""

    changes: list[str]  # since then
    frames: int  # that it has
    probe_key: str | None
    probe: dict | None
    info: dict | None
    same_settings: bool


@dataclass
class ShotFiles:
    """A shot of the job, and what the bucket already has for it."""

    remote: dict  # Shot.remote()
    folder: str
    files: dict[str, Path]  # {path in src/: local file}
    stored: dict[str, int]  # {bucket path: size}
    frames: set[int]  # already rendered
    info: dict | None  # what Blender said of the scene, when it was opened before
    probe: dict | None
    identity: dict = field(default_factory=dict)  # Shot.identity()
    before: "Before | None" = None  # the version that was rendered last, when this one is new

    @property
    def probe_key(self) -> str | None:
        """The version of this shot whose measurements are the best ones we have."""
        return self.remote["key"] if self.probe else self.before.probe_key if self.before else None

    @property
    def missing(self) -> list[int] | None:
        """Frames left to render. None while the range is unknown."""
        span = self.remote["frames"] or (self.info or {}).get("frames")
        if self.remote["only"]:
            wanted = self.remote["only"]
        elif span:
            wanted = range(span[0], span[1] + 1)
        else:
            return None
        return [frame for frame in wanted if frame not in self.frames]


def inspect_shots(job: RenderJob, store: Store) -> list[ShotFiles]:
    """Hash the shots and look them up in the bucket."""

    def one(shot) -> ShotFiles:
        remote = shot.remote(job.settings_of(shot))
        folder = shot_dir(job.project, remote["key"])
        stored = store.files(f"{folder}/")
        # read, whatever the listing says: right after an estimate it can miss the files that were just written
        description = store.read_json(f"{folder}/shot.json")
        info, probe = (description or {}).get("info"), store.read_json(f"{folder}/probe.json")
        identity = shot.identity(job.settings_of(shot))
        return ShotFiles(
            remote=remote,
            folder=folder,
            files=shot.files(),
            stored=stored,
            frames=store.frames(job.project, remote["key"], stored),
            info=info,
            probe=probe,
            identity=identity,
            before=None if info or probe else _before(job.project, shot.name, identity, store),
        )

    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(one, job.shots))


def _before(project: str, name: str, identity: dict, store: Store) -> Before | None:
    latest = store.read_json(latest_path(project, name))
    if not latest:
        return None
    probed = latest["probe_key"] and shot_dir(project, latest["probe_key"])
    return Before(
        changes=changes(latest["identity"], identity),
        frames=len(store.frames(project, latest["key"])),
        probe_key=latest["probe_key"],
        probe=store.read_json(f"{probed}/probe.json") if probed else None,
        info=(store.read_json(f"{probed}/shot.json") or {}).get("info") if probed else None,
        same_settings=all(latest["identity"][part] == identity[part] for part in ("settings", "camera", "scene")),
    )


def explain_changes(shots: list[ShotFiles]) -> list[str]:
    """Why frames that exist are rendered again. Shots with the same reasons share a line."""
    groups: dict[tuple, list[ShotFiles]] = {}
    for shot in shots:
        if shot.before and shot.before.frames and shot.before.changes:
            groups.setdefault(tuple(shot.before.changes), []).append(shot)
    return [
        f"{listed([shot.remote['name'] for shot in group])}: new frames, since this changed after the last render: "
        f"{listed(list(reasons), 6)}. {sum(shot.before.frames for shot in group)} older frame(s) are not used."
        for reasons, group in groups.items()
    ]


def listed(names: list[str], limit: int = 4) -> str:
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    return ", ".join(names[:limit]) + more


def render(
    job: RenderJob,
    *,
    detach: bool = False,
    store: Store | None = None,
    shots: list[ShotFiles] | None = None,
    estimate: Option | None = None,
    max_usd: float | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> "Run":
    """Start a run. `estimate` is only recorded, to be compared with reality; `max_usd` stops the run when reached.

    With several workers, scenes never seen before are first opened on the coordinator's CPU: a missing texture or a
    script that raises costs a fraction of a cent, not a fleet.
    """
    launched = time.time()
    job.validate()
    if not job.fleet:
        raise UserError("RenderJob.fleet is empty: give one, or let hf_blender.estimate.choose_fleet() decide.")
    store = store or Store()
    prices = jobs_api.prices(store.api)
    check_flavors([flavor for flavor, _ in job.fleet], prices)
    shots = shots or inspect_shots(job, store)
    known = [shot.missing for shot in shots]
    left = None if None in known or job.on_request else sum(map(len, known))
    lead = job.coordinator or jobs_api.COORDINATOR_FLAVOR
    fleet = trim_fleet(job.fleet, left, lead)
    solo = sum(count for _, count in fleet) == 1 and (left == 0 or not job.coordinator)
    procs = procs_per_gpu(job, fleet, estimate, left)
    check = not solo and any(shot.info is None for shot in shots)

    run_id = new_run_id(job.slug)
    folder = run_dir(job.project, run_id)
    options = {
        "workers": sum(count for _, count in fleet),
        "procs": procs,
        "max_attempts": job.max_attempts,
        "allow_cpu": job.allow_cpu or all(flavor.startswith("cpu") for flavor, _ in job.fleet),
        "on_request": job.on_request,
        "check_scenes": check,
        "start_timeout": parse_duration(job.queue_timeout) + 60,
        "coordinator_flavor": fleet[0][0] if solo else lead,
        "prices": prices,
        "max_usd": max_usd,
    }
    remote_job = {
        "run": run_id,
        "project": job.project,
        "shots": [shot.remote for shot in shots],
        "finish": asdict(job.finish),
        "options": options,
    }
    meta = {
        "run": run_id,
        "project": job.project,
        "kind": job.kind,
        "launched": launched,
        "fleet": fleet,
        "procs": procs,
        "shots": {shot.remote["name"]: shot.remote["key"] for shot in shots},
        "settings": job.settings.explicit(),
        "max_usd": max_usd,
        "estimate": asdict(estimate) if estimate else None,
        "actual": None,
    }
    uploads: dict = {f"{folder}/job.json": _encode(remote_job), f"{folder}/run.json": _encode(meta)}
    uploads |= {f"{folder}/code/{path}": file for path, file in _package_files().items()}
    uploads |= {f"{folder}/{path}": file for path, file in job.files.items()}
    for shot in shots:
        for path, file in shot.files.items():
            uploads[f"{folder}/source/{shot.remote['name']}/{path}"] = file
            if f"{shot.folder}/src/{path}" not in shot.stored:
                uploads[f"{shot.folder}/src/{path}"] = file
        if f"{shot.folder}/shot.json" not in shot.stored:
            uploads[f"{shot.folder}/shot.json"] = _encode(shot.remote)
        if job.kind != "still":  # stills often have other settings
            latest = {"key": shot.remote["key"], "probe_key": shot.probe_key, "identity": shot.identity}
            uploads[latest_path(job.project, shot.remote["name"])] = _encode(latest)
    store.upload(uploads)

    run = Run(store, job.project, run_id, meta, prices)
    run.tell({shot.remote["name"]: {"info": shot.info} for shot in shots}, on_progress)
    timeout = job.timeout or (f"{max(1200, round(3 * estimate.time_p90))}s" if estimate else "1h")
    launcher = jobs_api.Launcher(store.api, store.bucket, job.project, run_id, timeout, job.queue_timeout)
    try:
        if solo:
            started = [launcher.solo(fleet[0][0])]
        else:
            started = [launcher.coordinator(lead)]
            launcher.wait_until_running(started[0])
            if check:
                on_progress("checking the scenes on CPU before starting GPUs")
                left = run._wait_for_check(on_progress)
                fleet = trim_fleet(fleet, left, lead)
            started += launcher.workers(fleet)
    except BaseException as error:
        run.stop()
        if isinstance(error, (RenderError, KeyboardInterrupt)):
            raise
        raise UserError(f"Could not start the jobs, everything was cancelled: {error}") from error
    meta |= {"fleet": fleet, "jobs": [started_job.id for started_job in started], "submitted": time.time()}
    run.save()
    described = " + ".join(f"{count} x {flavor}{procs_note(procs.get(flavor, 1))}" for flavor, count in fleet)
    on_progress(f"run {run_id}: {described}")
    return run if detach else run.wait(on_progress)


def trim_fleet(
    fleet: list[tuple[str, int]], frames: int | None, coordinator: str = jobs_api.COORDINATOR_FLAVOR
) -> list[tuple[str, int]]:
    """Never more workers than frames. Nothing to render: one CPU job for the finish step."""
    if frames is None:
        return fleet
    if frames == 0:
        return [(coordinator, 1)]
    trimmed = []
    for flavor, count in fleet:
        if count := min(count, frames - sum(c for _, c in trimmed)):
            trimmed.append((flavor, count))
    return trimmed


def procs_per_gpu(job: RenderJob, fleet: list, estimate: Option | None, frames: int | None) -> dict[str, int]:
    """{flavor: Blender processes on each GPU}: what the user or the estimate says, never more than frames to render."""
    if job.on_request:  # a probe measures one process, then tries several by itself
        return {}
    share = math.ceil(frames / sum(count for _, count in fleet)) if frames else MAX_PROCS
    wanted = {flavor: job.procs or (estimate.procs.get(flavor, 1) if estimate else 1) for flavor, _ in fleet}
    return {flavor: max(1, min(count, share)) for flavor, count in wanted.items()}


def _package_files() -> dict[str, Path]:
    """This package, sent with each run: the jobs execute the same code as the launcher."""
    root = Path(__file__).parent
    files = (p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    return {f"hf_blender/{path.relative_to(root).as_posix()}": path for path in files}


def _encode(data: dict) -> bytes:
    return json.dumps(data, indent=1).encode()


# ---- following a run


@dataclass
class Run:
    """A run in the bucket: its description (`meta`, run.json), its live state (state.json) and its jobs."""

    store: Store
    project: str
    id: str
    meta: dict
    _prices: dict[str, float] = field(default_factory=dict, repr=False)
    _told: set[str] = field(default_factory=set, repr=False)

    @classmethod
    def open(cls, store: Store, project: str, run: str | None = None) -> "Run":
        """A run by id (or a part of it), else the latest of the project."""
        runs = store.runs(project)
        found = [name for name in runs if run in name] if run else runs
        if not found:
            hint = f"It has: {', '.join(runs[-5:])}." if runs else "See: hf blender projects"
            raise UserError(f"No run {run or ''} in project {project!r}. {hint}")
        meta = store.run_file(project, found[-1], "run.json")
        if meta is None:
            raise UserError(f"Run {found[-1]} has no run.json: it did not start.")
        return cls(store, project, found[-1], meta)

    @property
    def folder(self) -> str:
        return run_dir(self.project, self.id)

    @property
    def url(self) -> str:
        return self.store.url(self.folder)

    @property
    def prices(self) -> dict[str, float]:
        self._prices = self._prices or jobs_api.prices(self.store.api)
        return self._prices

    def save(self) -> None:
        self.store.write_json(f"{self.folder}/run.json", self.meta)

    def state(self) -> dict | None:
        """The coordinator's latest report, a few seconds old. None before it starts."""
        return self.store.read_json(f"{self.folder}/state.json")

    def jobs(self) -> list:
        return jobs_api.list_jobs(self.store.api, run=self.id)

    def stop(self) -> int:
        """Cancel every job of the run. Rendered frames stay: rendering again continues from them."""
        return len(jobs_api.cancel(self.store.api, self.jobs()))

    def tell(self, shots: dict, on_progress: Callable[[str], None]) -> None:
        """What the scenes printed while they were built, and what is wrong with them. Each line once."""
        for name, shot in shots.items():
            lines = [f"{name} | {line}" for line in shot.get("printed", [])]
            lines += [f"WARNING: {text}" for text in scene_warnings(name, shot["info"])]
            for line in lines:
                if line not in self._told:
                    self._told.add(line)
                    on_progress(line)

    def _wait_for_check(self, on_progress: Callable[[str], None]) -> int:
        """Wait for the scenes to be opened on CPU. Returns the number of frames to render."""
        while True:
            state = self.state()
            if state and state["checked"] and not state["error"]:
                self.tell(state["shots"], on_progress)
                return state["frames"]["total"] - state["frames"]["reused"]
            if state and state["status"] in ENDED or not state and not self._coordinator_active():
                self._raise(self.state() or {})
            time.sleep(1)

    def _coordinator_active(self) -> bool:
        lead = [job for job in self.jobs() if (job.labels or {}).get("role") in ("coordinator", "solo")]
        return not lead or jobs_api.is_active(lead[0])

    def wait(self, on_progress: Callable[[str], None] = lambda message: None, poll: float = 1.0) -> "Run":
        """Block until the run ends, clean up its jobs, record the actual cost. Raises RenderError if it failed."""
        stage, shown, polls = "", 0.0, 0
        while True:
            state, polls = self.state(), polls + 1
            if state:
                self.tell(state["shots"], on_progress)
            if state and state["status"] in ENDED:
                break
            if polls % 10 == 0 and not self._coordinator_active():
                state = self.state()  # it may have ended normally in between
                break
            now, before = time.monotonic(), stage
            stage = state["stage"] if state else "starting"
            if stage != before or now - shown > PROGRESS_SECONDS:
                on_progress(progress_line(state, self.meta))
                shown = now
            time.sleep(poll)
        if not self._is_solo(state):  # a job alone ends by itself, a second after its report: do not wait for it
            self._clean_up()
        self.finalize(state)
        if not state or state["status"] != "done":
            self._raise(state or {})
        return self

    def _is_solo(self, state: dict | None) -> bool:
        return bool(state and "ended" in state["times"]) and len(self.meta.get("jobs", [])) == 1

    def _clean_up(self, patience: float = 20) -> None:
        """Workers leave by themselves within seconds; cancel the ones that are queued or stuck."""
        deadline = time.monotonic() + patience
        while active := [job for job in self.jobs() if jobs_api.is_active(job)]:
            queued = [job for job in active if job.status.stage == "SCHEDULING"]
            jobs_api.cancel(self.store.api, active if time.monotonic() > deadline else queued)
            time.sleep(1)

    def finalize(self, state: dict | None = None) -> dict | None:
        """Once all jobs have ended, write what the run really took in run.json. Returns it, None while it runs."""
        if self.meta.get("actual"):
            return self.meta["actual"]
        state = state or self.state() or {}
        ours = self.jobs()
        if not ours or not self._is_solo(state) and any(jobs_api.is_active(job) for job in ours):
            return None
        times = state.get("times", {})
        finished = times.get("finished")
        launched = self.meta["launched"]
        gpu = [job for job in ours if not str(job.flavor).startswith("cpu")]
        status = state.get("status", "failed")
        frames = state.get("frames", {})
        self.meta["actual"] = {
            "status": "stopped" if status == "running" else status,
            "error": state.get("error"),
            "time_s": round(finished - launched, 1) if finished else None,
            "cost_usd": round(sum(jobs_api.cost(job, self.prices, times.get("ended")) for job in ours), 4),
            "gpu_minutes": round(sum(map(jobs_api.seconds, gpu)) / 60, 2),
            "frames_rendered": frames.get("done", 0) - frames.get("reused", 0),
            "frames_reused": frames.get("reused", 0),
            "first_frame_s": round(times["first_frame"] - launched, 1) if "first_frame" in times else None,
            "last_frame_s": round(times["last_frame"] - launched, 1) if "last_frame" in times else None,
            "result": state.get("finish"),
        }
        self.meta["actual"]["quote"] = quote_actual(self.meta, state)
        self.save()
        if self.meta["kind"] != "still":  # stills are meant to be quick; the next render lists them
            update_project_page(self.store, self.project)
        return self.meta["actual"]

    def _raise(self, state: dict) -> None:
        reason = state.get("error")
        if not reason and state.get("status") == "stopped":
            reason = "The run was stopped."
        if not reason:
            lead = [job for job in self.jobs() if (job.labels or {}).get("role") in ("coordinator", "solo")]
            tail = []
            if lead:
                tail = [
                    f"Its job {lead[0].id} ended as {lead[0].status.stage}: {lead[0].status.message or 'no message'}"
                ]
                tail += list(self.store.api.fetch_job_logs(job_id=lead[0].id, tail=15))
            reason = "The coordinator ended without a result.\n" + "\n".join(tail)
        done = state.get("frames", {}).get("done")
        saved = f"\n{done} finished frame(s) are saved: the same command renders only the rest." if done else ""
        raise RenderError(f"{reason}{saved}\nFiles and logs: {self.url}", self)

    def outputs(self) -> dict[str, str]:
        """`{file name: hf:// URL}` of what the finish step made."""
        prefix = f"{self.folder}/out/"
        return {path[len(prefix) :]: self.store.url(path) for path in self.store.files(prefix)}

    def download(self, target: str | Path) -> list[Path]:
        return self.store.download(f"{self.folder}/out", Path(target))


def scene_warnings(name: str, info: dict | None) -> list[str]:
    """What Blender said of a scene, with what to do about it."""
    return [
        f"{name} has {warning}. Each GPU jumps to its frames, where physics has not run: expect objects at rest or wrong. "
        "Bake it once with `hf blender bake`, see docs/simulation.md."
        if "without a bake" in warning
        else f"{name}: {warning}."
        for warning in (info or {}).get("warnings", [])
    ]


def seconds_left(state: dict) -> float | None:
    """From the frames of this run and the processes at work now: more GPUs may still arrive."""
    seconds = [timing["seconds"] for shot in state["shots"].values() for timing in shot["timings"].values()]
    alive = sum(worker["alive"] for worker in state["workers"])
    left = state["frames"]["total"] - state["frames"]["done"]
    if state["stage"] != "rendering" or len(seconds) < 2 * alive or not alive or not state["frames"]["known"]:
        return None
    return left * median(seconds) / alive  # the first frame of each process is slow


def progress_line(state: dict | None, meta: dict) -> str:
    """One line, for humans: stage, frames, workers, dollars."""
    if not state:
        flavors = " or ".join(flavor for flavor, _ in meta["fleet"])
        waited = time.time() - meta["launched"]
        hint = f": {duration(waited)} so far, free; another --flavor may come sooner" if waited > 45 else ""
        return f"waiting for a machine ({flavors if len(meta['jobs']) == 1 else 'coordinator'}){hint}"
    frames, workers = state["frames"], state["workers"]
    parts = [state["stage"]]
    if frames["known"]:
        parts.append(f"{frames['done']}/{frames['total']} frames")
    alive = sum(worker["alive"] for worker in workers)
    arrived = len({worker["job"] for worker in workers})  # a job may run several Blender processes
    processes = f" with {alive} Blenders" if len(workers) > arrived else ""
    parts.append(f"{arrived} of {sum(count for _, count in meta['fleet'])} GPU jobs arrived{processes}")
    if frames["reissued"]:
        parts.append(f"{frames['reissued']} re-issued")
    if left := seconds_left(state):
        parts.append(f"about {duration(left)} left with the GPUs that are here")
    parts.append(f"${state['spend_usd']:.3f}")
    return " | ".join(parts)


def quote_actual(meta: dict, state: dict) -> str | None:
    """One sentence that can be repeated as is."""
    actual = meta["actual"]
    if actual["status"] != "done" or not actual["time_s"]:
        return None
    info = next((shot["info"] for shot in state["shots"].values() if shot["info"]), {})
    size = f" at {info['width']}x{info['height']}" if info else ""
    worked = Counter({worker["job"]: worker["flavor"] for worker in state["workers"] if worker["frames"]}.values())
    procs = meta.get("procs", {})
    parts = [f"{count} x {flavor}{procs_note(procs.get(flavor, 1))}" for flavor, count in worked.items()]
    fleet = " + ".join(parts) or "no GPU"
    asked = sum(count for _, count in meta["fleet"])
    if worked and sum(worked.values()) < asked:
        fleet += f" ({asked} GPUs requested, the others came too late)"
    day = time.strftime("%Y-%m-%d", time.gmtime(meta["launched"]))
    reused = f" ({actual['frames_reused']} more reused)" if actual["frames_reused"] else ""
    count = actual["frames_rendered"]
    return (
        f"{count} frame{'s' * (count != 1)}{size} rendered{reused} in {duration(actual['time_s'])} "
        f"for ${actual['cost_usd']:.3f} on {fleet} (measured, {day})."
    )
