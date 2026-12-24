"""Know the price and the duration before paying: probe a few frames, then plan every fleet.

A probe is a one-GPU run at the final settings, so its frames are kept and reused by the render. Its measurements are
stored with the shot (`probe.json`): they are found again as long as the scene and settings do not change.
"""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace

from . import hardware
from .layout import shot_dir
from .planner import (
    DEFAULT_TIME_VALUE,
    Option,
    Plan,
    ShotWork,
    burden,
    duration,
    evaluate_all,
    finish_alone,
    fixed_share,
    make_plan,
)
from .render import Run, ShotFiles, explain_changes, inspect_shots, listed, render, scene_warnings
from .spec import Finish, RenderJob, UserError
from .store import Store

BORROWED_ERROR = 0.3  # relative error on the time of a frame when the scene was edited since: a guess
DEFAULT_FLAVORS = ("t4-small", "a10g-small", "l4x1")  # the first one available; T4: low price, good supply


@dataclass
class Goal:
    deadline: float | None = None  # seconds, met at p90
    budget: float | None = None  # dollars, met at p90
    time_value: float | None = None  # dollars per minute of waiting
    max_workers: int = 50
    procs: int | None = None  # Blender processes on each GPU. None: the planner chooses


@dataclass
class Estimate:
    plan: Plan
    work: list[ShotWork]
    source: str  # where the numbers come from, in words
    probes: list[Run] = field(default_factory=list)
    details: dict = field(default_factory=dict)  # probe.json of each shot

    @property
    def quote(self) -> str:
        """One sentence that can be repeated as is."""
        choice, frames = self.plan.choice, sum(shot.frames for shot in self.work)
        tag = "measured on this GPU type, extrapolated to all frames" if choice.measured else "extrapolated"
        return (
            f"Rendering {frames} frames should cost {price_range(choice)} and take about {duration(choice.time_p50)} "
            f"(up to {duration(choice.time_p90)}) on {choice.text}{starting(choice)} ({tag}; {self.source}). "
            "The upper figures hold in 9 runs out of 10."
        )

    def to_dict(self) -> dict:
        return {
            "quote": self.quote,
            "measured": self.plan.choice.measured,
            "source": self.source,
            "probe_cost_usd": round(sum((run.meta["actual"] or {}).get("cost_usd", 0) for run in self.probes), 4),
            "probe_runs": [run.id for run in self.probes],
            **self.plan.to_dict(),
            "work": [asdict(shot) for shot in self.work],
            "probes": self.details,
        }


def estimate(
    job: RenderJob,
    goal: Goal | None = None,
    *,
    flavors: list[str] | None = None,
    samples: int = 5,
    quick: bool = False,
    store: Store | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> Estimate:
    """Probe what was not measured yet, then plan. `flavors`: where to probe (one job each, in parallel)."""
    job.validate()
    store, goal = store or Store(), goal or Goal()
    shots = inspect_shots(job, store)
    for line in explain_changes(shots):
        on_progress(line)
    if quick:
        return plan_from(shots, job, goal, store, quick=True)
    flavors = flavors or [_known_flavor(shots) or default_flavor(store)]
    missing = {f: [s for s in shots if f not in (s.probe or {}).get("flavors", {})] for f in flavors}
    todo = {flavor: left for flavor, left in missing.items() if left}
    with ThreadPoolExecutor(max(1, len(todo))) as pool:
        probes = list(pool.map(lambda item: probe(job, item[1], item[0], samples, store, on_progress), todo.items()))
    for flavor, run in zip(todo, probes):
        _save_probe(run, flavor, todo[flavor], store)
    result = plan_from(inspect_shots(job, store) if probes else shots, job, goal, store)
    result.probes = probes
    for run in probes:
        run.meta["estimate_result"] = result.to_dict()
        run.save()
    return result


def probe(job: RenderJob, shots: list[ShotFiles], flavor: str, samples: int, store: Store, on_progress) -> Run:
    """One run on one GPU that measures the shots."""
    names = {shot.remote["name"] for shot in shots}
    if samples < 2:
        raise UserError("--samples must be at least 2 (5 is a good default).")
    probe_job = replace(
        job,
        shots=[shot for shot in job.shots if shot.name in names],
        fleet=[(flavor, 1)],
        finish=Finish("hf_blender.remote.probe:measure", {"samples": samples}),
        kind="estimate",
        slug=f"estimate-{flavor}",
        on_request=True,
        files={},
    )
    return render(probe_job, store=store, on_progress=lambda message: on_progress(f"probe on {flavor}: {message}"))


def _save_probe(run: Run, flavor: str, shots: list[ShotFiles], store: Store) -> None:
    """Add the measurements of one flavor to the probe.json of each shot."""
    measured = run.meta["actual"]["result"]["shots"]
    state = run.state()
    worker = state["workers"][0]
    for shot in shots:
        path = f"{shot.folder}/probe.json"
        known = store.read_json(path) or {"flavors": {}}
        known["flavors"][flavor] = {
            **measured[shot.remote["name"]],
            "load": worker["load_seconds"],
            "device": worker["device"],
            "date": time.strftime("%Y-%m-%d"),
            "run": run.id,
        }
        store.write_json(path, known)


def _known_flavor(shots: list[ShotFiles]) -> str | None:
    """A flavor on which every shot was already probed."""
    common = set.intersection(*(set((shot.probe or {}).get("flavors", {})) for shot in shots))
    return min(common) if common else None


def default_flavor(store: Store) -> str:
    available = {h.name: h.availability for h in store.api.list_jobs_hardware()}
    return next((f for f in DEFAULT_FLAVORS if available.get(f) == "available"), DEFAULT_FLAVORS[0])


# ---- from measurements to a plan


def plan_from(
    shots: list[ShotFiles],
    job: RenderJob,
    goal: Goal,
    store: Store,
    quick: bool = False,
    only: str | None = None,
    second: float | None = None,
) -> Estimate:
    """Plan from the probes in the bucket (or rules of thumb with `quick`). `only`: consider a single flavor. `second`:
    see planner.evaluate."""
    work = [_quick_work(shot) if quick else _probed_work(shot) for shot in shots]
    work = [shot for shot in work if shot.frames]
    if not work:
        raise UserError("Every frame is already rendered: hf blender render only has to make the video, almost free.")
    flavors = list(hardware.flavors(store.api).values())
    if only:
        flavors = [flavor for flavor in flavors if flavor.name == only]
        if not flavors:
            raise UserError(f"No speed data for {only}: give --workers yourself. Known: hf blender hardware")
    options = {"time_value": goal.time_value} if goal.time_value is not None else {}
    options |= {"finish": job.finish, "coordinators": hardware.coordinators(store.api), "procs": goal.procs}
    options["second"] = second
    plan = make_plan(work, flavors, goal.max_workers, goal.deadline, goal.budget, **options)
    plan.notes += [text for shot in shots for text in scene_warnings(shot.remote["name"], shot.info)]
    if quick:
        plan.notes.insert(0, "ROUGH: rules of thumb, nothing was measured; can be wrong by 3 times or more.")
        return Estimate(plan, work, "a rule of thumb, nothing was measured")
    probes = {shot.remote["name"]: measurements(shot)[0]["flavors"] for shot in shots}
    probed = sorted({flavor for flavors in probes.values() for flavor in flavors})
    count = sum(len(next(iter(flavors.values()))["frames"]) for flavors in probes.values())
    return Estimate(plan, work, f"from {count} frames measured on {', '.join(probed)}", details=probes)


def measurements(shot: ShotFiles) -> tuple[dict, dict] | None:
    """(probe, info) of a shot. When only its content was edited since they were made, those of its last version."""
    if shot.probe and shot.info:
        return shot.probe, shot.info
    before = shot.before
    comparable = before and before.probe and before.info and before.same_settings
    return (before.probe, before.info) if comparable else None


def _borrowed(shots: list[ShotFiles]) -> str:
    names = [shot.remote["name"] for shot in shots if shot.missing != [] and not shot.probe]
    return f" Measured before your last changes: {listed(names)}." if names else ""


def _probed_work(shot: ShotFiles) -> ShotWork:
    if not (measured := measurements(shot)):
        raise UserError(f"{shot.remote['name']} was never measured with these settings. Run: hf blender estimate ...")
    probe, info = measured
    flavors, first_last = probe["flavors"], info["frames"]
    frames = first_last[1] - first_last[0] + 1 if shot.missing is None else len(shot.missing)
    main = flavors[next(iter(flavors))]
    return ShotWork(
        name=shot.remote["name"],
        frames=frames,
        engine="cycles" if info["engine"] == "CYCLES" else "eevee",
        megapixels=info["width"] * info["height"] / 1e6,
        seconds={flavor: data["mean_seconds"] for flavor, data in flavors.items()},
        load=main["load"],
        first=main["first_overhead"],
        error=main["error"] if shot.probe else max(main["error"], BORROWED_ERROR),
        vram_gb=main["vram_mb"] / 1024,
        fixed=fixed_share(main["half_size_ratio"]),
        cpu_seconds=main.get("cpu_seconds", 0.0),  # absent from probes made before 0.2
        ram_gb=main.get("ram_mb", 0) / 1024,
        trials={f: (d["trial"]["procs"], d["trial"]["gain"]) for f, d in flavors.items() if d.get("trial")},
    )


def _quick_work(shot: ShotFiles) -> ShotWork:
    """Seconds per frame from pixels and samples alone."""
    rule = hardware.data()["quick"]
    settings = {"engine": "cycles", "width": 1920, "height": 1080, "samples": 128}
    settings |= {**shot.remote["defaults"], **shot.remote["settings"]}
    if shot.info:
        cycles = shot.info["engine"] == "CYCLES"
        settings |= {k: shot.info[k] for k in ("width", "height", "samples")} | {
            "engine": "cycles" if cycles else "eevee"
        }
    if shot.missing is None:
        raise UserError("--quick cannot know how many frames the scene has: give --frames, for example 1-240.")
    megapixels = settings["width"] * settings["height"] / 1e6 * (settings.get("scale", 100) / 100) ** 2
    if settings["engine"] == "cycles":
        seconds = 0.3 + megapixels * settings["samples"] / rule["cycles_megasamples_per_second"]
    else:
        seconds = 0.2 + rule["eevee_seconds_per_frame_1080p"] * megapixels / 2.07
    return ShotWork(
        name=shot.remote["name"],
        frames=len(shot.missing),
        engine=settings["engine"],
        megapixels=megapixels,
        seconds={hardware.data()["reference"]: seconds},
        load=rule["load"],
        first=rule["first"],
        error=rule["spread"],
        measured=False,
    )


# ---- for `render`


def choose_fleet(
    job: RenderJob, shots: list[ShotFiles], store: Store, goal: Goal, flavor: str | None = None
) -> tuple[list[tuple[str, int]], Option | None, str]:
    """The fleet of a render without explicit one, or the expected result of an explicit one.

    Returns (fleet, estimate or None, sentence for humans). Also chooses `job.coordinator`,
    unless it is set, and sets `job.procs` when the goal has it.
    """
    time_value = DEFAULT_TIME_VALUE if goal.time_value is None else goal.time_value
    job.procs = job.procs or goal.procs
    if any(shot.missing == [] for shot in shots) and not any(shot.missing for shot in shots):
        if job.finish.cpu_seconds and not job.coordinator:
            job.coordinator = finish_alone(job.finish, hardware.coordinators(store.api), time_value).name
        return job.fleet or [(flavor or default_flavor(store), 1)], None, "Every frame is already rendered."
    probed = all(measurements(shot) for shot in shots)
    why_again = "".join(f"{line}\n" for line in explain_changes(shots))
    if job.fleet:
        if not probed:
            return job.fleet, None, f"{why_again}No estimate for this scene and settings."
        known = hardware.flavors(store.api)
        if any(name not in known for name, _ in job.fleet):
            return job.fleet, None, f"{why_again}No speed data for this GPU type: no estimate."
        work = [work for shot in shots if (work := _probed_work(shot)).frames]
        fleet = [(known[name], count) for name, count in job.fleet]
        options = evaluate_all(work, fleet, job.finish, hardware.coordinators(store.api), job.procs, time.time() % 60)
        option = min(options, key=lambda o: burden(o, time_value))
        job.coordinator = job.coordinator or option.coordinator
        return job.fleet, option, f"{why_again}{_expected(option)}{_borrowed(shots)}"
    if probed:
        result = plan_from(shots, job, goal, store, only=flavor, second=time.time() % 60)
        choice = result.plan.choice
        job.coordinator = job.coordinator or choice.coordinator
        return choice.fleet, choice, f"{why_again}{_expected(choice)}{_borrowed(shots)} {result.plan.why}"
    if goal.deadline is not None or goal.budget is not None:
        raise UserError("--deadline and --budget need measurements. Run first: hf blender estimate (same arguments)")
    fleet = [(flavor or default_flavor(store), 4)]
    unknown = "No estimate for this scene and settings: using 4 workers. hf blender estimate chooses better."
    return fleet, None, why_again + unknown


def _expected(option: Option) -> str:
    return (
        f"Expected with {option.text}: {price_range(option)}, in about {duration(option.time_p50)} "
        f"(up to {duration(option.time_p90)}){starting(option)}."
    )


def price_range(option: Option) -> str:
    about, most = f"${option.price:.3f}", f"${option.cost_p90:.3f}"
    return f"about {about}, at most {most}" if about != most else f"at most {most}"


def starting(option: Option) -> str:
    """Says when a fleet will probably not be complete from the beginning."""
    at_once = round(option.availability * option.workers)
    if at_once == option.workers:
        return ""
    return f", counting on {at_once} of {option.workers} GPUs at once and the others later or never"


def check_cap(
    job: RenderJob, shots: list[ShotFiles], store: Store, max_usd: float, option: Option | None, force: bool
) -> None:
    """Refuse a run that will probably cost more than its cap, or whose price is unknown since the scene changed."""
    if option and option.cost_p90 > max_usd:
        raise UserError(
            f"Not launched: {option.text} may cost ${option.cost_p90:.3f} (p90), above --max-usd {max_usd:.2f}. "
            "Use fewer workers, --budget, or lower settings (samples, size)."
        )
    if option or force:
        return
    folders = store.folders(f"{job.project}/shots")
    for shot in shots:
        before = [f for f in folders if f.rsplit("-", 1)[0] == shot.remote["name"] and f != shot.remote["key"]]
        if not shot.probe and any(store.read_json(f"{shot_dir(job.project, f)}/probe.json") for f in before):
            raise UserError(
                f"Not launched: {shot.remote['name']} or its settings changed since its estimate. Run hf blender "
                "estimate again (same arguments), or --force to rely on the live cap alone."
            )
