"""Launches the probes of an estimate: which shots are measured in full, which ones follow another, on how many GPUs.

The jobs are independent runs of one GPU: `remote/probe.py` is what happens inside.
"""

import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from . import jobs as jobs_api
from .remote.budget import least_cost
from .render import RenderError, Run, ShotFiles, render
from .spec import Finish, RenderJob, UserError
from .store import Store

MAX_JOBS = 12
# Seconds of work that are worth one more GPU: each job also pays its start and the clock minutes that it only touches.
WORTH_A_JOB, WORTH_A_DEAR_JOB, DEAR = 75, 180, 0.02  # dollars per minute
OPENING = {"full": 30, "twin": 12, "relative": 14}  # seconds beyond the frames: load, warm-up, several processes
EXPLORING = 4  # more renders of the first frame, see Worker.explore


def measure(
    job: RenderJob,
    shots: list[ShotFiles],
    todo: list[ShotFiles],
    flavor: str,
    samples: int,
    store: Store,
    on_progress: Callable[[str], None],
    seconds: Callable[[ShotFiles], float],
    max_usd: float | None = None,
) -> list[Run]:
    """Measure `todo` on `flavor`, several jobs at once. `seconds`: a rough time per frame, only to share the work.
    `max_usd`: for all these jobs together."""
    if samples < 2:
        raise UserError("--samples must be at least 2 (5 is a good default).")
    follow = resemblances(shots, todo, flavor)
    prices = jobs_api.prices(store.api)
    price = prices.get(flavor, 0)
    batches = share(todo, follow, samples, seconds, WORTH_A_JOB if price < DEAR else WORTH_A_DEAR_JOB)
    least = len(batches) * least_cost([(flavor, 1)], prices, jobs_api.COORDINATOR_FLAVOR)
    if max_usd is not None and least > max_usd:
        raise UserError(
            f"Not launched: only to start, measuring {len(todo)} shots on {len(batches)} x {flavor} costs ${least:.3f}, above "
            f"--max-usd {max_usd:g}. Use a higher cap, or --force to render without measuring."
        )
    if follow or len(batches) > 1:
        text = f"measuring {len(todo)} shots on {flavor}: {len(todo) - len(follow)} in full"
        text += f", {len(follow)} with 2 or 3 frames since they resemble another" if follow else ""
        on_progress(f"{text}; {len(batches)} job{'s at once' if len(batches) > 1 else ''}")

    def one(number: int, again: bool = False) -> Run | None:
        names = {shot.remote["name"] for shot in batches[number]}
        mine = {name: how for name, how in follow.items() if name in names}
        part = replace(
            job,
            shots=[shot for shot in job.shots if shot.name in names],
            fleet=[(flavor, 1)],
            finish=Finish("hf_blender.remote.probe:measure", {"samples": samples, "follow": mine}),
            coordinator=None,
            kind="estimate",
            slug=f"estimate-{flavor}",
            on_request=True,
            files={},
        )
        label = f"probe on {flavor}" + (f" {number + 1}/{len(batches)}" if len(batches) > 1 else "")
        try:
            cap = max_usd / len(batches) if max_usd is not None else None
            run = render(part, store=store, max_usd=cap, on_progress=lambda text: on_progress(f"{label}: {text}"))
        except RenderError as error:
            if again or len(batches) == 1 or error.run.state():
                raise
            on_progress(f"{label}: no GPU came, trying again after the others")
            return None
        save(run, flavor, batches[number], store)
        return run

    with ThreadPoolExecutor(len(batches)) as pool:
        runs = list(pool.map(one, range(len(batches))))
    return [run or one(number, again=True) for number, run in enumerate(runs)]


def resemblances(shots: list[ShotFiles], todo: list[ShotFiles], flavor: str) -> dict[str, dict]:
    """{shot: whom it follows}, as `remote/probe.py` expects it. The other shots of `todo` are measured in full."""
    groups = defaultdict(list)
    for shot in todo:
        groups[_look(shot)].append(shot)
    follow = {}
    for look, members in groups.items():
        known = [
            s for s in shots if s not in todo and _look(s) == look and flavor in (s.probe or {}).get("flavors", {})
        ]
        leader = known[0] if known else max(members, key=lambda s: len(s.missing or ()))
        for shot in members:
            if shot is not leader:
                kind = "twin" if shot.remote["params"] == leader.remote["params"] else "relative"
                source = {"known": leader.probe["flavors"][flavor]} if known else {"leader": leader.remote["name"]}
                follow[shot.remote["name"]] = {"kind": kind, **source}
    return follow


def _look(shot: ShotFiles) -> tuple:
    """Equal for shots made by the same code with the same settings, whatever their format and params."""
    remote = shot.remote
    code = {
        path: digest
        for path, digest in remote["files"].items()
        if path.endswith(".py") or path in (remote["source"], remote.get("base"))
    }
    settings = {key: value for key, value in remote["settings"].items() if key not in ("width", "height")}
    return repr(sorted(code.items())), repr(sorted(settings.items())), remote["scene"]


def share(
    todo: list[ShotFiles], follow: dict[str, dict], samples: int, seconds: Callable[[ShotFiles], float], worth: float
) -> list[list[ShotFiles]]:
    """Shots per job. A shot stays with the one that it follows, unless that one was measured before."""
    batches: dict[str, list[ShotFiles]] = defaultdict(list)
    costs: dict[str, float] = defaultdict(float)
    for shot in todo:
        name = shot.remote["name"]
        how = follow.get(name)
        home = how.get("leader", name) if how else name
        frames = {"twin": 2, "relative": 3}[how["kind"]] if how else samples + EXPLORING
        batches[home].append(shot)
        costs[home] += OPENING[how["kind"] if how else "full"] + frames * seconds(shot)
    count = max(1, min(MAX_JOBS, len(batches), round(sum(costs.values()) / worth)))
    shared: list[list[ShotFiles]] = [[] for _ in range(count)]
    loads = [0.0] * count
    for home in sorted(batches, key=costs.get, reverse=True):
        lightest = loads.index(min(loads))
        shared[lightest] += batches[home]
        loads[lightest] += costs[home]
    return shared


def save(run: Run, flavor: str, shots: list[ShotFiles], store: Store) -> None:
    """Add the measurements of one flavor to the probe.json of each shot. The job wrote them too; but two jobs that
    measure a shot on two flavors at once could each miss the other."""
    measured, state = run.meta["actual"]["result"]["shots"], run.state()
    for shot in shots:
        name, path = shot.remote["name"], f"{shot.folder}/probe.json"
        place = {key: state["shots"][name]["place"][key] for key in ("load", "device")}
        known = store.read_json(path) or {"flavors": {}}
        known["flavors"][flavor] = {**measured[name], **place, "date": time.strftime("%Y-%m-%d"), "run": run.id}
        store.write_json(path, known)
