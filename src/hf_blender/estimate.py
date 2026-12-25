"""Know the price and the duration before paying: probe a few frames, then plan every fleet.

A probe is a one-GPU run at the final settings, so its frames are kept and reused by the render. Its measurements are
stored with the shot (`probe.json`): they are found again as long as the scene and settings do not change.
"""

import math
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace

from . import hardware
from . import jobs as jobs_api
from .measure import measure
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
from .remote.budget import least_cost
from .render import Run, ShotFiles, describe, inspect_shots, scene_warnings
from .spec import RenderJob, UserError, check_dollars
from .store import Store
from .versions import Outdated, borrowed, explain, outdated
from .versions import find as find_versions

EVERY_FRAME = "Every frame is already rendered: hf blender render only has to make the video, almost free."
WORTH_ASKING = 0.1  # share of the frames to render from which obsolete ones stop a render
STILL_SECONDS = 30  # of work for each GPU, at least, to share stills out
USUAL_WORKERS, MAX_ROUGH_WORKERS = 8, 24  # without an estimate
QUALITY_SAMPLES = {"draft": 16, "social": 64, "standard": 128, "high": 512}  # kit.render.QUALITY
DEFAULT_FLAVORS = ("t4-small", "a10g-small", "l4x1")  # the first one available; T4: low price, good supply


class AllRendered(UserError):
    """Nothing is left to estimate. `shots`: the finished ones."""

    def __init__(self, shots: list[ShotFiles]):
        super().__init__(EVERY_FRAME)
        self.shots = shots


@dataclass
class Goal:
    deadline: float | None = None  # seconds, met at p90
    budget: float | None = None  # dollars, met at p90
    time_value: float | None = None  # dollars per minute of waiting
    max_workers: int = 50
    procs: int | None = None  # Blender processes on each GPU. None: the planner chooses

    def __post_init__(self):
        check_dollars(self.budget, "--budget")


@dataclass
class Estimate:
    plan: Plan
    work: list[ShotWork]
    source: str  # where the numbers come from, in words
    probes: list[Run] = field(default_factory=list)
    details: dict = field(default_factory=dict)  # probe.json of each shot
    shots: list[ShotFiles] = field(default_factory=list)  # all of them, for the price at other sizes (sizes.py)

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
    keep_frames: bool = False,
    store: Store | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> Estimate:
    """Probe what was not measured yet, then plan. `flavors`: where to probe. `keep_frames`: see `prepare`."""
    job.validate()
    if unknown := [name for name in flavors or () if name not in hardware.data()["flavors"]]:  # before paying for it
        hint = "A render on CPUs costs about as much as on one GPU, or more (docs/hardware.md). "
        raise UserError(
            f"No speed data for {', '.join(unknown)}: the planner cannot use a probe there. "
            f"{hint if any(name.startswith('cpu') for name in unknown) else ''}"
            f"Without an estimate: hf blender render --flavor {unknown[0]} --workers N. Known: hf blender hardware"
        )
    store, goal = store or Store(), goal or Goal()
    shots = inspect_shots(job, store)
    if quick:
        return replace(plan_from(shots, job, goal, store, quick=True), shots=shots)
    finished = [shot for shot in shots if shot.missing == []]
    if len(finished) == len(shots):
        raise AllRendered(shots)
    known = {shot.remote["name"]: (shot.remote, shot.info) for shot in shots if shot.info}
    if len(known) == len(shots) and all((shot.probe or {}).get("flavors") for shot in shots):  # else its probe says it
        for line in describe(known):
            on_progress(line)
    shots = [shot for shot in shots if shot.missing != []]
    versions = find_versions(shots, job.project, store)
    old = outdated(shots, versions)
    for line in explain(shots, versions):
        on_progress(line)
    if old and keep_frames:
        kept = {found.shot.remote["name"]: found.kept() for found in old}
        shots = [kept.get(shot.remote["name"], shot) for shot in shots]
        on_progress(f"Keeping frames made before an update of hf-blender. {_listed(old)}")
    if not flavors:  # only this package changed: the times of the frames that it made obsolete are still true
        framework = {found.shot.remote["name"] for found in old}
        shots = [
            borrowed(shot, versions[name]) or shot
            if (name := shot.remote["name"]) in framework and not shot.probe
            else shot
            for shot in shots
        ]
    flavors = flavors or [_known_flavor(shots) or default_flavor(store)]
    probes = _measure(job, shots, flavors, samples, store, on_progress)
    shots = _refreshed(job, shots, probes, store)
    every = shots + [shot for shot in finished if shot not in shots]
    if not any(shot.missing for shot in shots):
        raise AllRendered(every)
    result = plan_from([shot for shot in shots if shot.missing != []], job, goal, store)
    if old and not keep_frames:
        result.plan.notes.append(_outdated_text(old, job, store, goal))
    result.probes, result.shots = probes, every
    for run in probes:
        run.meta["estimate_result"] = result.to_dict()
        run.save()
    return result


def _measure(job, shots, flavors, samples, store, on_progress, max_usd: float | None = None) -> list[Run]:
    """Measure what was not, on each flavor. Returns the runs."""
    missing = {f: [s for s in shots if f not in (s.probe or {}).get("flavors", {})] for f in flavors}
    todo = [(flavor, left) for flavor, left in missing.items() if left]

    def one(item) -> list[Run]:
        return measure(job, shots, item[1], item[0], samples, store, on_progress, _rough_seconds, max_usd)

    with ThreadPoolExecutor(max(1, len(todo))) as pool:
        return [run for runs in pool.map(one, todo) for run in runs]


def _refreshed(job: RenderJob, shots: list[ShotFiles], runs: list[Run], store: Store) -> list[ShotFiles]:
    """The shots, with what these probes wrote in the bucket."""
    names = {name for run in runs for name in run.meta["shots"]}
    if not names:
        return shots
    part = replace(job, shots=[shot for shot in job.shots if shot.name in names])
    fresh = {shot.remote["name"]: shot for shot in inspect_shots(part, store)}
    result = []
    for shot in shots:
        new = fresh.get(shot.remote["name"], shot)
        if new.folder != shot.folder:  # it goes on with the frames of an earlier version
            new = replace(shot, probe=new.probe, info=shot.info or new.info)
        result.append(new)
    return result


def _known_flavor(shots: list[ShotFiles]) -> str | None:
    """The flavor on which most shots were already measured: only the others are left to do."""
    counts = Counter(flavor for shot in shots for flavor in (shot.probe or {}).get("flavors", {}))
    return max(sorted(counts), key=counts.get) if counts else None


def _rough_seconds(shot: ShotFiles) -> float:
    if shot.missing is None:
        return 3.0
    return min(60.0, *_quick_work(shot).seconds.values())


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
        raise AllRendered(shots)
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
    probed = sorted({flavor for shot in shots for flavor in shot.probe["flavors"]})
    count = sum(len(next(iter(shot.probe["flavors"].values()))["frames"]) for shot in shots)
    old = [shot.remote["name"] for shot in shots if "borrowed" in shot.probe]
    details = {shot.remote["name"]: shot.probe["flavors"] for shot in shots}
    source = f"from {count} frames measured on {', '.join(probed)}"
    if old:
        source += f", {len(old)} of {len(shots)} shots with the times of an earlier version of them"
    return Estimate(plan, work, source, details=details)


def _probed_work(shot: ShotFiles) -> ShotWork:
    if not shot.probe:
        raise UserError(f"{shot.remote['name']} was never measured with these settings. Run: hf blender estimate ...")
    flavors, info = shot.probe["flavors"], shot.info
    main = flavors[next(iter(flavors))]
    return ShotWork(
        name=shot.remote["name"],
        frames=len(shot.missing),
        engine="cycles" if info["engine"] == "CYCLES" else "eevee",
        megapixels=info["width"] * info["height"] / 1e6,
        seconds={flavor: data["mean_seconds"] for flavor, data in flavors.items()},
        load=main["load"],
        first=main["first_overhead"],
        error=main["error"],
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
    if quality := shot.remote["params"].get("film", {}).get("quality"):  # a film sets its samples in the scene
        settings["samples"] = QUALITY_SAMPLES[quality]
        shot = replace(shot, remote={**shot.remote, "defaults": {}})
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
    job: RenderJob,
    shots: list[ShotFiles],
    store: Store,
    goal: Goal,
    flavor: str | None = None,
    max_usd: float | None = None,
) -> tuple[list[tuple[str, int]], Option | None, str]:
    """The fleet of a render without explicit one, or the expected result of an explicit one.

    Returns (fleet, estimate or None, sentence for humans). Also chooses `job.coordinator`,
    unless it is set, and sets `job.procs` when the goal has it.
    """
    time_value = DEFAULT_TIME_VALUE if goal.time_value is None else goal.time_value
    job.procs = job.procs or goal.procs
    if any(shot.missing == [] for shot in shots) and not any(shot.missing for shot in shots):
        if job.finish.cpu_seconds and not job.coordinator:
            machines = hardware.coordinators(store.api)
            job.coordinator = finish_alone(job.finish, machines, goal.time_value, goal.deadline).name
        return job.fleet or [(flavor or default_flavor(store), 1)], None, "Every frame is already rendered."
    shots = [shot for shot in shots if shot.missing != []]
    probed = all(shot.probe and shot.info for shot in shots)
    if job.fleet:
        if not probed:
            ramp = "" if job.procs else " Each GPU starts with one Blender and adds others while they help."
            return job.fleet, None, f"No estimate for this scene and settings.{ramp}"
        known = hardware.flavors(store.api)
        if any(name not in known for name, _ in job.fleet):
            return job.fleet, None, "No speed data for this GPU type: no estimate."
        work = [work for shot in shots if (work := _probed_work(shot)).frames]
        fleet = [(known[name], count) for name, count in job.fleet]
        options = evaluate_all(work, fleet, job.finish, hardware.coordinators(store.api), job.procs, time.time() % 60)
        option = min(options, key=lambda o: burden(o, time_value))
        job.coordinator = job.coordinator or option.coordinator
        return job.fleet, option, _expected(option)
    if probed:
        result = plan_from(shots, job, goal, store, only=flavor, second=time.time() % 60)
        choice = result.plan.choice
        if goal.budget is not None and choice.cost_p90 > goal.budget:
            raise UserError(f"Not launched. {result.plan.why} It is {choice.text}, up to ${choice.cost_p90:.3f}.")
        job.coordinator = job.coordinator or choice.coordinator
        return choice.fleet, choice, f"{_expected(choice)} {result.plan.why}"
    if goal.deadline is not None or goal.budget is not None:
        raise UserError("--deadline and --budget need measurements. Run first: hf blender estimate (same arguments)")
    fleet, why = rough_fleet(job, shots, store, flavor or default_flavor(store), max_usd)
    return (
        fleet,
        None,
        f"No estimate for this scene and settings: {why} hf blender estimate measures, and chooses better.",
    )


def rough_fleet(
    job: RenderJob, shots: list[ShotFiles], store: Store, flavor: str, max_usd: float | None = None
) -> tuple[list[tuple[str, int]], str]:
    """(fleet, one sentence that says why) from the number of frames, their size and engine: nothing was measured."""
    shots = [shot for shot in shots if shot.missing != []]
    if not shots or any(shot.missing is None for shot in shots) or flavor not in hardware.data()["flavors"]:
        count, why = USUAL_WORKERS, "a usual number, the frames are not known yet."
        if shots and all(shot.missing for shot in shots):
            count, why = min(count, sum(len(shot.missing) for shot in shots)), "a usual number."
    else:
        goal = Goal(max_workers=MAX_ROUGH_WORKERS, procs=job.procs)
        found = plan_from(shots, replace(job, fleet=None), goal, store, quick=True, only=flavor)
        count, frames = found.plan.choice.workers, sum(shot.frames for shot in found.work)
        if job.kind == "still":  # light pictures are not worth the minute that each GPU pays to start
            seconds = sum(shot.frames * next(iter(shot.seconds.values())) for shot in found.work)
            count = min(count, math.ceil(seconds / STILL_SECONDS))
        minutes = sum(shot.frames * next(iter(shot.seconds.values())) for shot in found.work) / 60
        engines = " and ".join(sorted({{"cycles": "Cycles", "eevee": "EEVEE"}[shot.engine] for shot in found.work}))
        why = (
            f"{frames} frame{'s' * (frames != 1)} in {engines} are about {max(1, round(minutes))} min of work for one "
            f"{hardware.data()['reference']} by a rule of thumb."
        )
    if max_usd:
        prices, asked = jobs_api.prices(store.api), count
        while count > 1 and least_cost([(flavor, count)], prices, jobs_api.COORDINATOR_FLAVOR) > max_usd / 2:
            count -= 1
        why += f" --max-usd allows no more than {count}." if count < asked else ""
    return [(flavor, count)], f"{count} x {flavor}. {why}"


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


def check_cap(max_usd: float, option: Option | None) -> None:
    """Refuse a run that will probably cost more than its cap."""
    check_dollars(max_usd)
    if option and option.cost_p90 > max_usd:
        raise UserError(
            f"Not launched: {option.text} may cost ${option.cost_p90:.3f} (p90), above --max-usd {max_usd:.2f}. "
            "Use fewer workers, --budget, or lower settings (samples, size)."
        )


def check_start(fleet: list[tuple[str, int]], prices: dict[str, float], max_usd: float) -> None:
    """Without an estimate: refuse a fleet that would spend its cap on starting."""
    least = least_cost(fleet, prices, jobs_api.COORDINATOR_FLAVOR)
    if least > max_usd:
        described = " + ".join(f"{count} x {flavor}" for flavor, count in fleet)
        raise UserError(
            f"Not launched: {described} costs ${least:.3f} only to start and render a few frames, above --max-usd "
            f"{max_usd:.2f}. Use fewer workers, or a less expensive --flavor (hf blender hardware)."
        )


def prepare(
    job: RenderJob,
    store: Store,
    goal: Goal,
    *,
    flavor: str | None = None,
    max_usd: float | None = None,
    force: bool = False,
    keep_frames: bool | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> tuple[list[ShotFiles], Option | None, float | None]:
    """Everything between a job and its launch: which frames exist, the fleet (`job.fleet`), the expected price, and
    what is left of `max_usd`.

    Frames that only an update of this package made obsolete are never rendered again silently: `keep_frames` goes on with
    them (True) or replaces them (False); None refuses, with the price. Shots that changed since their estimate take the
    times of their last version. With `max_usd`, those that have none are measured first, unless `force`:
    the cap pays for that too.
    """
    if max_usd is not None:
        check_cap(max_usd, None)
    shots = inspect_shots(job, store)
    versions = find_versions(shots, job.project, store)
    for line in explain(shots, versions):
        on_progress(line)
    if old := outdated(shots, versions):
        left = sum(len(shot.missing) for shot in shots if shot.missing)
        few = sum(len(found.frames) for found in old) < WORTH_ASKING * left  # stills and probes of a film to render
        if keep_frames is None and not few:
            raise UserError(f"Not launched. {_outdated_text(old, job, store, goal)}")
        if keep_frames:
            kept = {found.shot.remote["name"]: found.kept() for found in old}
            shots = [kept.get(shot.remote["name"], shot) for shot in shots]
        on_progress(f"{'Keeping' if keep_frames else 'Rendering again'} frames of an older hf-blender. {_listed(old)}")

    def with_times(shots: list[ShotFiles]) -> list[ShotFiles]:
        return [
            shot if shot.probe or shot.missing == [] else borrowed(shot, versions[shot.remote["name"]]) or shot
            for shot in shots
        ]

    timed = with_times(shots)
    unknown = [shot for shot in timed if shot.missing != [] and not (shot.probe and shot.info)]
    seen = any(shot.probe for shot in timed) or any(v.probe for found in versions.values() for v in found)
    if max_usd and unknown and seen and not force:
        names = ", ".join(shot.remote["name"] for shot in unknown)
        on_progress(f"--max-usd: measuring what changed since the estimate: {names}")
        runs = _measure(job, timed, [_known_flavor(timed) or default_flavor(store)], 3, store, on_progress, max_usd)
        spent = sum(run.meta["actual"]["cost_usd"] for run in runs)
        if spent >= max_usd:
            raise UserError(
                f"Not launched: measuring cost ${spent:.3f} and nothing is left of --max-usd {max_usd:g}. Its frames are "
                "kept: the same command with a new cap goes on from there."
            )
        max_usd -= spent
        on_progress(f"measured for ${spent:.3f}, its frames are kept. ${max_usd:.3f} left for the render")
        shots = _refreshed(job, shots, runs, store)
        timed = with_times(shots)
    job.fleet, option, message = choose_fleet(job, timed, store, goal, flavor, max_usd)
    on_progress(message)
    guessed = {shot.remote["name"]: shot.probe["borrowed"] for shot in timed if "borrowed" in (shot.probe or {})}
    if option and guessed:
        names = "; ".join(f"{name} ({', '.join(why)})" for name, why in guessed.items())
        on_progress(f"Changed since their estimate, so this price counts on their last times: {names}")
    if max_usd:
        check_cap(max_usd, option)
        if not option and any(shot.missing != [] for shot in shots):
            check_start(job.fleet, jobs_api.prices(store.api), max_usd)
            on_progress(f"The price is unknown: the run stops before ${max_usd:.2f}, maybe before its last frame.")
    return shots, option, max_usd


def _listed(old: list[Outdated]) -> str:
    return "; ".join(found.text for found in old)


def _outdated_text(old: list[Outdated], job: RenderJob, store: Store, goal: Goal) -> str:
    """Which finished frames an update of this package made obsolete, and what they would cost."""
    count = sum(len(found.frames) for found in old)
    timed = [borrowed(_only_obsolete(found), [found.version]) for found in old]
    price = "at an unknown price: they were never measured"
    if all(timed):
        choice = plan_from(timed, replace(job, fleet=None), Goal(time_value=goal.time_value), store).plan.choice
        price = f"for {price_range(choice)}"
    return (
        f"You did not change these shots, an update of hf-blender did: {_listed(old)}. Rendering the {count} frames again,"
        f" {price}, gives them the new version. --keep-frames goes on with the finished ones (what is missing is rendered "
        "by the new version, look at such shots), --new-frames renders them again."
    )


def _only_obsolete(found: Outdated) -> ShotFiles:
    """The shot, as if only its obsolete frames were wanted."""
    return replace(found.shot, remote={**found.shot.remote, "only": sorted(found.frames)}, probe=None)
