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
from .layout import new_run_id, parse_frame_name, run_dir, shot_dir
from .planner import MAX_PROCS, Option, duration, procs_note
from .projects import update_project_page
from .remote.finish import ranges
from .spec import RenderJob, UserError, check_dollars
from .store import Store

RAMP_FRAMES = 8  # for each Blender process that a GPU may get without an estimate
ENGINES = {"CYCLES": "Cycles", "BLENDER_EEVEE": "EEVEE", "BLENDER_WORKBENCH": "Workbench"}
CHECK_SECONDS = 1800  # opening new scenes on CPU: a machine that says nothing for longer is lost
PROGRESS_SECONDS = 15  # one line of progress that often, and at each change of stage
OWN_COMMANDS = ("run", "asset", "motion", "song")  # kinds without a coordinator: the Jobs API says how they are
ENDED = ("done", "failed", "stopped")
MAX_LINKS = 4  # more: the address of their folder
LEADS = ("coordinator", "run", "solo")  # roles of the job that says how a run goes. solo: before 24 December 2026


class RenderError(Exception):
    """The run failed. The message holds the reason and what to do."""

    def __init__(self, message: str, run: "Run"):
        super().__init__(message)
        self.run = run


class NoGpu(RenderError):
    """No GPU came in the time that the caller gave: everything was stopped, nothing was rendered."""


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

    @property
    def size(self) -> tuple[int, int]:
        """Width and height: what Blender said, else what was asked."""
        if self.info:
            return self.info["width"], self.info["height"]
        settings = {"width": 1920, "height": 1080, **self.remote["defaults"], **self.remote["settings"]}
        return settings["width"], settings["height"]

    @property
    def missing(self) -> list[int] | None:
        """Frames left to render. None while the range is unknown."""
        span = self.remote["frames"] or (self.info or {}).get("frames")
        if self.remote["only"]:
            wanted = self.remote["only"]
        elif span:
            wanted = range(span[0], span[1] + 1, self.remote.get("step", 1))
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
        return ShotFiles(
            remote=remote,
            folder=folder,
            files=shot.files(),
            stored=stored,
            frames=store.frames(job.project, remote["key"], stored),
            info=(description or {}).get("info"),
            probe=store.read_json(f"{folder}/probe.json"),
        )

    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(one, job.shots))


def new_sources(shot: ShotFiles) -> dict[str, Path]:
    """The files of a shot that the bucket has not. Another size is another text with the same hash: other comments, or names from before 26 December 2026."""
    files = {f"{shot.folder}/src/{path}": file for path, file in shot.files.items()}
    return {path: file for path, file in files.items() if shot.stored.get(path) != file.stat().st_size}


def opens_blend(remote: dict) -> bool:
    return bool(remote.get("base")) or remote["source"].endswith(".blend")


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
    patience: float | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> "Run":
    """Start a run. `estimate` is only recorded, to be compared with reality; `max_usd` stops the run when reached.
    `patience`: seconds after which a run that got no GPU at all is stopped, with NoGpu.

    One CPU job, the coordinator, shares out the frames, saves each one in the bucket and makes the video: never a GPU job.
    Scenes never seen before are first opened there when a fleet would wait for them: a missing texture or a script that
    raises costs a fraction of a cent, not a fleet.
    """
    launched = time.time()
    job.validate()
    check_dollars(max_usd)
    if not job.fleet:
        raise UserError("RenderJob.fleet is empty: give one, or let hf_scene.estimate.choose_fleet() decide.")
    store = store or Store()
    prices = jobs_api.prices(store.api)
    check_flavors([flavor for flavor, _ in job.fleet], prices)
    shots = shots or inspect_shots(job, store)
    known = [shot.missing for shot in shots]
    left = None if None in known or job.on_request else sum(map(len, known))
    lead = job.coordinator or jobs_api.COORDINATOR_FLAVOR
    fleet = trim_fleet(job.fleet, left, lead)
    procs = procs_per_gpu(job, fleet, estimate, left)
    # one GPU opens a script itself, sooner; but we know nothing of a new .blend: look at it first, even for one still
    several = sum(count for _, count in fleet) > 1
    # the GPUs of a draft cost less than the wait
    check = (
        left != 0
        and job.kind != "draft"
        and any(shot.info is None and (several or opens_blend(shot.remote)) for shot in shots)
    )

    run_id = new_run_id(job.slug)
    folder = run_dir(job.project, run_id)
    options = {
        "workers": sum(count for _, count in fleet),
        "procs": procs,
        "max_attempts": job.max_attempts,
        "allow_cpu": job.allow_cpu or all(flavor.startswith("cpu") for flavor, _ in job.fleet),
        "on_request": job.on_request,
        "early": not check and lead == jobs_api.COORDINATOR_FLAVOR,  # workers may start before the coordinator
        "check_scenes": check,
        "start_timeout": job.queue_timeout + 60,
        "coordinator_flavor": lead,
        "prices": prices,
        "max_usd": max_usd,
        "fleet": fleet if left != 0 else [],
        "finish_minutes": math.ceil((estimate.finish_s if estimate else 60) / 60),
        "ramp": 1 if estimate or job.procs else ramp_limit(job, fleet, left),
    }
    remote_job = {
        "run": run_id,
        "project": job.project,
        "shots": [shot.remote for shot in shots],
        "finish": asdict(job.finish),
        "options": options,
        "publish": job.publish,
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
        "command": job.command,
        "publish": job.publish,
        "pictures": any(shot.remote.get("picture") for shot in shots),
        "max_usd": max_usd,
        "estimate": asdict(estimate) if estimate else None,
        "actual": None,
    }
    uploads: dict = {f"{folder}/job.json": _encode(remote_job), f"{folder}/run.json": _encode(meta)}
    uploads |= {f"{folder}/code/{path}": file for path, file in _package_files().items()}
    uploads |= {f"{folder}/{path}": file for path, file in job.files.items()}
    uploads |= {f"{job.project}/{path}": file for path, file in job.project_files.items()}
    for shot in shots:
        for path, file in shot.files.items():
            uploads[f"{folder}/source/{shot.remote['name']}/{path}"] = file
        uploads |= new_sources(shot)
        if f"{shot.folder}/shot.json" not in shot.stored:
            uploads[f"{shot.folder}/shot.json"] = _encode(shot.remote)

    run = Run(store, job.project, run_id, meta, prices)
    run.asked = {shot.remote["name"]: shot.remote for shot in shots}
    run.tell({shot.remote["name"]: {"info": shot.info} for shot in shots}, on_progress)
    timeout = job.timeout or (max(1200, 3 * estimate.time_p90) if estimate else 3600)
    try:
        with jobs_api.Launch(store.api) as launch, ThreadPoolExecutor(1) as pool:
            launcher = jobs_api.Launcher(launch, store.bucket, job.project, run_id, timeout, job.queue_timeout)
            coming = pool.submit(
                launcher.lead, lead, on_progress
            )  # a machine takes about 10 s: send the files meanwhile
            store.upload(uploads, last=f"{folder}/job.json")  # the coordinator starts when it sees that one
            started = launcher.workers(fleet) if options["early"] and left != 0 else []
            started = [coming.result(), *started]
            if left != 0 and not options["early"]:
                if check:
                    on_progress("checking the scenes on CPU before starting GPUs")
                    left = run._wait_for_check(on_progress)
                    fleet = fleet if job.on_request else trim_fleet(fleet, left, lead)
                started += launcher.workers(fleet) if left != 0 or job.on_request else []
            meta |= {"fleet": fleet, "jobs": [started_job.id for started_job in started], "submitted": time.time()}
            run.save()
    except (RenderError, jobs_api.JobsLeft):
        raise
    except Exception as error:
        raise UserError(f"Could not start the jobs, everything was cancelled: {error}") from error
    on_progress(f"run {run_id}: {fleet_text(fleet, procs)}")
    return run if detach else run.wait(on_progress, patience=patience)


def fleet_text(fleet: list, procs: dict[str, int] | None = None) -> str:
    return " + ".join(f"{count} x {flavor}{procs_note((procs or {}).get(flavor, 1))}" for flavor, count in fleet)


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


def ramp_limit(job: RenderJob, fleet: list, frames: int | None) -> int:
    """Without an estimate, up to how many processes a worker may try on its GPU. Each needs enough frames to pay for
    its start."""
    if job.on_request or job.kind in ("still", "image") or all(flavor.startswith("cpu") for flavor, _ in fleet):
        return 1
    share = frames // max(1, sum(count for _, count in fleet)) if frames is not None else MAX_PROCS * RAMP_FRAMES
    return max(1, min(MAX_PROCS, share // RAMP_FRAMES))


def _package_files() -> dict[str, Path]:
    """This package, sent with each run: the jobs execute the same code as the launcher."""
    root = Path(__file__).parent
    files = (p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    return {f"hf_scene/{path.relative_to(root).as_posix()}": path for path in files}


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
    asked: dict[str, dict] = field(default_factory=dict, repr=False)  # Shot.remote() of each shot, when we launched it

    @classmethod
    def open(cls, store: Store, project: str, run: str | None = None) -> "Run":
        """A run by id (or a part of it), else the latest of the project."""
        runs = store.runs(project)
        found = [name for name in runs if run in name] if run else runs
        if not found:
            hint = f"It has: {', '.join(runs[-5:])}." if runs else "See: hf scene projects"
            raise UserError(f"Project {project!r} has no run{f' {run}' if run else ''}. {hint}")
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
        if self.meta.get("kind") in OWN_COMMANDS:
            return self._state_of_jobs()
        return self.store.read_json(f"{self.folder}/state.json")

    def _state_of_jobs(self) -> dict | None:
        """The same report for somebody's own command, which has no coordinator: from the Jobs API."""
        known = self.meta.get("jobs")  # not a Job of this run that was given up because no machine came
        if not (ours := [job for job in self.jobs() if not known or job.id in known]):
            return None
        active = [job for job in ours if jobs_api.is_active(job)]
        bad = [job for job in ours if job not in active and job.status.stage != "COMPLETED"]
        cancelled = bad and all(job.status.stage == "CANCELED" for job in bad)
        status = "running" if active else "stopped" if cancelled else "failed" if bad else "done"
        ends = [job.finished_at.timestamp() for job in ours if job.finished_at]
        lines = [f"Job {job.id} ended as {job.status.stage}: {job.status.message or 'no message'}" for job in bad[:5]]
        frames = {"done": 0, "total": 0, "known": False, "reused": 0, "reissued": 0}
        workers = [
            {"job": j.id, "flavor": str(j.flavor), "alive": j in active, "frames": 0} for j in ours if j.started_at
        ]
        return {
            "run": self.id,
            "status": status,
            "stage": f"{len(ours) - len(active)} of {len(ours)} jobs ended" if active else status,
            "error": "\n".join(lines) if status == "failed" else None,
            "checked": True,
            "frames": frames,
            "spend_usd": sum(jobs_api.cost(job, self.prices) for job in ours),
            "times": {"finished": max(ends)} if ends and not active else {},
            "workers": workers,
            "shots": {},
            "finish": {},
        }

    def jobs(self) -> list:
        return jobs_api.list_jobs(self.store.api, run=self.id)

    def stop(self) -> int:
        """Cancel every job of the run. Rendered frames stay: rendering again continues from them."""
        return len(jobs_api.cancel(self.store.api, self.jobs()))

    def tell(self, shots: dict, on_progress: Callable[[str], None]) -> None:
        """What is rendered, what the scenes printed while they were built, and what is wrong with them. Each line once."""
        if self.asked and all(shot["info"] for shot in shots.values()) and "described" not in self._told:
            self._told.add("described")
            for line in describe({name: (self.asked[name], shot["info"]) for name, shot in shots.items()}):
                on_progress(line)
        for name, shot in shots.items():
            lines = [f"{name} | {line}" for line in shot.get("printed", [])]
            lines += [f"WARNING: {text}" for text in scene_warnings(name, shot["info"])]
            for line in lines:
                if line not in self._told:
                    self._told.add(line)
                    on_progress(line)

    def _wait_for_check(self, on_progress: Callable[[str], None]) -> int:
        """Wait for the scenes to be opened on CPU. Returns the number of frames to render. An error here cancels what
        was started, or says which jobs may still run."""
        deadline, polls = time.monotonic() + CHECK_SECONDS, 0
        while True:
            polls += 1
            state = self.state()
            if state and state["checked"] and not state["error"]:
                self.tell(state["shots"], on_progress)
                return state["frames"]["total"] - state["frames"]["reused"]
            if state and state["status"] in ENDED:
                self._raise(state)
            if polls % 5 == 0 and not self._coordinator_active():
                self._raise(self.state() or {})
            if time.monotonic() > deadline:
                raise UserError(f"the scenes were not checked after {duration(CHECK_SECONDS)}. Logs: {self.url}")
            time.sleep(1)

    def _coordinator_active(self) -> bool:
        lead = [job for job in self.jobs() if (job.labels or {}).get("role") in LEADS]
        return not lead or any(map(jobs_api.is_active, lead))

    def wait(
        self,
        on_progress: Callable[[str], None] = lambda message: None,
        poll: float = 1.0,
        patience: float | None = None,
    ) -> "Run":
        """Block until the run ends, clean up its jobs, record the actual cost. Raises RenderError if it failed."""
        late = patience and time.monotonic() + patience
        stage, shown, polls = "", 0.0, 0
        while True:
            state, polls = self.state(), polls + 1
            if state:
                self.tell(state["shots"], on_progress)
            if state and state["status"] in ENDED:
                break
            if late and state and state["workers"]:
                late = None
            if late and time.monotonic() > late:
                self.stop()
                self._clean_up()
                self.finalize(state)
                raise NoGpu(f"No GPU came in {duration(patience)}.", self)
            if polls % 10 == 0 and not self._coordinator_active():
                state = self.state()  # it may have ended normally in between
                break
            now, before = time.monotonic(), stage
            stage = state["stage"] if state else "starting"
            if stage != before or now - shown > PROGRESS_SECONDS:
                on_progress(progress_line(state, self.meta))
                shown = now
            time.sleep(poll)
        if not self._is_alone(state):  # a job alone ends by itself, a second after its report: do not wait for it
            self._clean_up()
        self.finalize(state)
        if not state or state["status"] != "done":
            self._raise(state or {})
        return self

    def _is_alone(self, state: dict | None) -> bool:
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
        if not ours or not self._is_alone(state) and any(jobs_api.is_active(job) for job in ours):
            return None
        times = state.get("times", {})
        finished = times.get("finished")
        ended = times.get("ended") or times.get("updated")  # for jobs whose end the Hub does not say
        launched = self.meta["launched"]
        gpu = [job for job in ours if not str(job.flavor).startswith("cpu")]
        status = state.get("status", "failed")
        frames = state.get("frames", {})
        self.meta["actual"] = {
            "status": "stopped" if status == "running" else status,
            "error": state.get("error"),
            "time_s": round(finished - launched, 1) if finished else None,
            "cost_usd": round(sum(jobs_api.cost(job, self.prices, ended) for job in ours), 4),
            "gpu_minutes": round(sum(jobs_api.seconds(job, ended) for job in gpu) / 60, 2),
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
        if reason and self.meta["kind"] in OWN_COMMANDS:
            bad = next(job for job in self.jobs() if job.status.stage not in ("COMPLETED", "CANCELED"))
            reason += "\n" + "\n".join(self.store.api.fetch_job_logs(job_id=bad.id, tail=20))
        if not reason and state.get("status") == "stopped":
            reason = "The run was stopped."
        if not reason:
            lead = [job for job in self.jobs() if (job.labels or {}).get("role") in LEADS]
            tail = []
            if lead:
                tail = [
                    f"Its job {lead[0].id} ended as {lead[0].status.stage}: {lead[0].status.message or 'no message'}"
                ]
                tail += list(self.store.api.fetch_job_logs(job_id=lead[0].id, tail=15))
            reason = "The coordinator ended without a result.\n" + "\n".join(tail)
        saved = how_to_finish(state, self.meta.get("command"))
        raise RenderError(f"{reason}{saved}\nFiles and logs: {self.url}", self)

    def frame_folders(self) -> dict[str, str]:
        """`{shot: hf:// folder of its frames}`. A folder may also hold frames that other runs rendered."""
        folders = {name: f"{shot_dir(self.project, key)}/frames" for name, key in self.meta["shots"].items()}
        return {name: self.store.url(folder) for name, folder in folders.items()}

    def download_frames(self, target: str | Path) -> list[Path]:
        """The frames of this run, into `target`, or `target/<shot>` when there are several shots."""
        state = self.state() or {"shots": {}}
        asked = {
            s["name"]: s for s in (self.store.run_file(self.project, self.id, "job.json") or {"shots": []})["shots"]
        }
        found, target = {}, Path(target)
        for name, key in self.meta["shots"].items():
            if name not in asked:  # frames of another run, that this one only assembled
                continue
            span = asked[name]["frames"] or ((state["shots"].get(name) or {}).get("info") or {}).get("frames")
            only = asked[name]["only"] or (range(span[0], span[1] + 1, asked[name].get("step", 1)) if span else None)
            folder = target / name if len(self.meta["shots"]) > 1 else target
            prefix = f"{shot_dir(self.project, key)}/frames/"
            for path, size in self.store.files(prefix).items():
                number = parse_frame_name(path)
                if size and number is not None and (only is None or number in only):
                    found[path] = folder / path[len(prefix) :]
        return self.store.fetch(found)

    def outputs(self) -> dict[str, str]:
        """`{file name: hf:// URL}` of what the finish step made."""
        prefix = f"{self.folder}/out/"
        return {path[len(prefix) :]: self.store.url(path) for path in self.store.files(prefix)}

    def links(self) -> list[str]:
        """What this run published for people, as links that open in a browser. The next run of its kind replaces the files."""
        result = (self.meta.get("actual") or {}).get("result") or {}
        latest = result.get("latest", [])
        if len(latest) > MAX_LINKS:
            return [self.store.link(f"{self.project}/{latest[0].rpartition('/')[0]}", folder=True)]
        return [self.store.link(f"{self.project}/{path}") for path in latest]

    def download(self, target: str | Path) -> list[Path]:
        """What the finish step made. The video of each shot stays in the bucket: the film holds them."""
        return self.store.download(f"{self.folder}/out", Path(target), skip="shots/")


def how_to_finish(state: dict, command: str | None) -> str:
    """After a failure: what is saved, what is missing, and what to type."""
    frames = state.get("frames", {})
    if not frames.get("done"):
        return ""
    text = f"\n{frames['done']} of {frames['total']} frames are finished and saved."
    if missing := state.get("missing"):
        count = sum(map(len, missing.values()))
        text += f" Missing: {listed([f'{name} {ranges(numbers)}' for name, numbers in missing.items()])} ({count})."
    again = f"run this again:\n  {command}" if command else "run the same command again."
    return f"{text} To render only the rest, {again}"


def describe(shots: dict[str, tuple[dict, dict]]) -> list[str]:
    """What will be rendered, one line per scene, or per group of shots of a film. `shots`: {name: (what was asked, what
    Blender said)}. Then what looks like a mistake."""
    lines, groups = [], {}
    for name, (asked, info) in shots.items():
        engine = ENGINES.get(info["engine"], info["engine"])
        look = f"{info['width']}x{info['height']}, {engine}, {info['samples']} samples"
        look += f", raw look {info['look']}" if info.get("look") else ""
        first, last = asked["frames"] or info["frames"]
        only = asked["only"]
        frames = (
            f"frames {first}-{last}" if not only else f"frame{'s' * (len(only) > 1)} {listed(list(map(str, only)), 8)}"
        )
        camera = f", camera {info['camera']}" if info.get("camera") else ""
        groups.setdefault(look, []).append(f"{name}: {frames}, {look}{camera}")
        percentage = info.get("percentage", 100)
        if percentage != 100 and "scale" not in asked["settings"]:
            whole = f"{round(info['width'] * 100 / percentage)}x{round(info['height'] * 100 / percentage)}"
            lines.append(
                f"WARNING: {name} was saved with a resolution of {percentage}%: this renders {info['width']}x"
                f"{info['height']}, not {whole}. For the full size: --size {whole}"
            )
        if own := info.get("own_range"):
            outside = [f for f in only or (first, last) if not own[0] <= f <= own[1]]
            if outside:
                lines.append(
                    f"WARNING: {name}: frames {listed(list(map(str, outside)))} are outside of the range of the scene, "
                    f"{own[0]}-{own[1]}: nothing may move there."
                )
    several = len(shots) > 4
    described = [f"{len(group)} shots: {look}" if several else line for look, group in groups.items() for line in group]
    return list(dict.fromkeys(described)) + lines


def scene_warnings(name: str, info: dict | None) -> list[str]:
    """What Blender said of a scene, with what to do about it."""
    return [
        f"{name} has {warning}. Each GPU jumps to its frames, where physics has not run: expect objects at rest or wrong. "
        "Bake it once with `hf scene bake`, see docs/simulation.md."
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
    if meta.get("kind") == "assemble":
        return f"assembling | ${state['spend_usd']:.4f}"
    parts = [state["stage"]]
    if frames["known"]:
        what = "frames that the stills need" if meta.get("kind") == "still" else "frames"
        what = "pictures" if meta.get("pictures") else what
        parts.append(f"{frames['done']}/{frames['total']} {what}")
    if meta.get("kind") in OWN_COMMANDS:
        return " | ".join(parts + ([f"${state['spend_usd']:.3f}"] if state.get("spend_usd") else []))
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
    sizes = {(shot["info"]["width"], shot["info"]["height"]) for shot in state["shots"].values() if shot["info"]}
    size = f" at {info['width']}x{info['height']}" if info else ""
    size = f" in {len(sizes)} sizes" if meta.get("pictures") and len(sizes) > 1 else size
    worked = Counter({worker["job"]: worker["flavor"] for worker in state["workers"] if worker["frames"]}.values())
    procs = meta.get("procs", {})
    seen = Counter(worker["job"] for worker in state["workers"] if worker["frames"])
    ramped = max(seen.values(), default=1) if max(procs.values(), default=1) == 1 else 1
    parts = [f"{count} x {flavor}{procs_note(procs.get(flavor, 1))}" for flavor, count in worked.items()]
    if ramped > 1:
        parts[-1] += f" (up to {ramped} Blenders each)"
    fleet = " + ".join(parts) or "no GPU"
    asked = sum(count for _, count in meta["fleet"])
    if worked and sum(worked.values()) < asked:
        fleet += f" ({asked} GPUs requested, the others came too late)"
    day = time.strftime("%Y-%m-%d", time.gmtime(meta["launched"]))
    reused = f" ({actual['frames_reused']} more reused)" if actual["frames_reused"] else ""
    count = actual["frames_rendered"]
    if meta["kind"] in OWN_COMMANDS:
        return f"{fleet_text(meta['fleet'])} worked {duration(actual['time_s'])} for ${actual['cost_usd']:.3f} (measured, {day})."
    if meta["kind"] == "assemble":
        made = (state.get("finish") or {}).get("check", {})
        what = f"{made.get('frames')} pictures at {made.get('width')}x{made.get('height')}"
        return (
            f"{what} assembled in {duration(actual['time_s'])} for ${actual['cost_usd']:.4f} on {fleet_text(meta['fleet'])} "
            f"(measured, {day})."
        )
    return (
        f"{count} {'picture' if meta.get('pictures') else 'frame'}{'s' * (count != 1)}{size} rendered{reused} in {duration(actual['time_s'])} "
        f"for ${actual['cost_usd']:.3f} on {fleet} (measured, {day})."
    )
