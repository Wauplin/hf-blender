"""The price of the same video at other sizes, from the measurements of one: before a render, and after a small one that
was made to decide (a proof in 720p, then the final in 4K). No job.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace

from .estimate import Goal, plan_from
from .planner import Option, duration, resize_times
from .render import ShotFiles, inspect_shots
from .spec import Finish, RenderJob
from .store import Store

SIZES = {"720p": 720, "1080p": 1080, "4K": 2160}  # short sides


@dataclass
class SizePrice:
    name: str
    width: int  # of the first shot
    height: int
    option: Option
    current: bool  # the size that was measured

    @property
    def words(self) -> str:
        most = f"${self.option.cost_p90:.2f}"
        return f"about ${self.option.price:.2f}, at most {most}, in about {duration(self.option.time_p50)}"

    def to_dict(self) -> dict:
        return {**asdict(self), "extrapolated": not self.current}


def by_size(
    shots: list[ShotFiles],
    job: RenderJob,
    goal: Goal,
    store: Store,
    finish: Callable[[str], Finish] | None = None,
    larger: bool = False,
    quick: bool = False,
) -> list[SizePrice]:
    """The whole video at each of SIZES and at its own size, with the best fleet for each. `finish(name)`: the finish step at
    that size, when it does not simply follow the pixels. `larger`: only the sizes above this one. `quick`: from
    rules of thumb. Empty when some shot was never measured."""
    if not quick and not all(shot.probe and shot.info for shot in shots):
        return []
    here = max(min(shot.size) for shot in shots)
    wanted = dict(SIZES) if here in SIZES.values() else {**SIZES, f"{here}p": here}
    prices = []
    for name, short in sorted(wanted.items(), key=lambda item: item[1]):
        if larger and short <= here:
            continue
        grown = (short / here) ** 2
        resized = [_resized(shot, short / here) for shot in shots]
        step = (
            finish(name)
            if finish and short != here
            else replace(job.finish, cpu_seconds=job.finish.cpu_seconds * grown)
        )
        calm = Goal(time_value=goal.time_value, max_workers=goal.max_workers, procs=goal.procs)
        option = plan_from(resized, replace(job, finish=step), calm, store, quick=quick).plan.choice
        prices.append(SizePrice(name, *resized[0].size, option, current=short == here))
    return prices


def _resized(shot: ShotFiles, factor: float) -> ShotFiles:
    """The shot, `factor` times wider and with no frame rendered."""
    if factor == 1:
        return replace(shot, frames=set())
    old, new = shot.size, [round(side * factor / 2) * 2 for side in shot.size]
    size = {"width": new[0], "height": new[1]}
    remote = {**shot.remote, "settings": {**shot.remote["settings"], **size}}
    if not shot.probe or not shot.info:
        return replace(shot, remote=remote, frames=set(), info=shot.info and {**shot.info, **size})
    engine = "cycles" if shot.info["engine"] == "CYCLES" else "eevee"
    flavors = resize_times(shot.probe["flavors"], engine, new[0] * new[1] / (old[0] * old[1]))
    return replace(
        shot, remote=remote, frames=set(), info={**shot.info, **size}, probe={**shot.probe, "flavors": flavors}
    )


def table(prices: list[SizePrice]) -> str:
    """Side by side, for `estimate`."""
    lines = ["The whole video by size, from the same measurements:"]
    for price in prices:
        how = "its size now" if price.current else "extrapolated"
        lines.append(f"{'->' if price.current else '  '}{price.name:7}{price.words:52} {how:13} {price.option.text}")
    return "\n".join(lines)


def after_render(
    job: RenderJob, goal: Goal, store: Store, finish: Callable[[str], Finish] | None = None
) -> list[SizePrice]:
    """What the same video would cost at the larger sizes, from what this run left in the bucket. A convenience: it never
    fails a finished run."""
    try:
        return by_size(inspect_shots(job, store), job, goal, store, finish, larger=True)
    except Exception:
        return []


def next_step(prices: list[SizePrice], command: Callable[[SizePrice], str]) -> list[str]:
    """`4K would cost about $3.40, at most $4.10, in about 8m (...): hf blender ...`."""
    return [
        f"{price.name} would cost {price.words} (extrapolated from this render): {command(price)}" for price in prices
    ]
