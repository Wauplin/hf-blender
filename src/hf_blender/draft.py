"""A draft: the whole video, early, small and raw, with its real timing, text and sound. To be sent to whoever asked for it while
the work goes on. Its choices (look, size, GPU) are measured ones, in data/draft.json.
"""

import json
from functools import cache
from importlib.resources import files

from . import hardware
from .estimate import check_cap, price_range, starting
from .film.formats import RESOLUTIONS
from .planner import Option, ShotWork, duration, evaluate, make_plan
from .remote.budget import least_cost
from .render import ShotFiles
from .spec import RenderJob, UserError
from .store import Store

UNKNOWN_FRAMES = 250  # of a .blend that nobody opened yet, which is also what a new one says
MAX_WORKERS = 24


@cache
def choice() -> dict:
    return json.loads(files("hf_blender").joinpath("data/draft.json").read_text())


def look(name: str | None = None, resolution: str | None = None) -> dict:
    """For Shot.look. `resolution`: when the scene, not the settings, says the shape of the picture."""
    chosen = {"name": name or choice()["look"]}
    return chosen | ({"short_side": RESOLUTIONS[resolution]} if resolution else {})


def step_of(fps: float | None, wanted: float | None = None) -> int:
    """One frame in how many. Unknown rate: 24 to 30, like most."""
    return max(1, round((fps or 30) / (wanted or choice()["fps"])))


def plan_draft(
    job: RenderJob, shots: list[ShotFiles], store: Store, flavor: str | None, workers: int | None, max_usd: float
) -> tuple[Option | None, str]:
    """Sets the fleet. Returns what to expect, and one line that says it."""
    counts = [UNKNOWN_FRAMES if shot.missing is None else len(shot.missing) for shot in shots]
    flavor = flavor or choice()["flavor"]
    if not any(counts):
        job.fleet = [(flavor, 1)]
        return None, "Draft: every frame is there already, one CPU job makes the video again."
    known = hardware.flavors(store.api)
    if flavor not in known:  # a CPU, for example
        job.fleet = [(flavor, workers or min(8, sum(counts)))]
        return (
            None,
            f"Draft: {sum(counts)} small frames on {job.workers} x {flavor}, at an unknown price: at most ${max_usd:.2f}.",
        )
    work = [_work(shot, count) for shot, count in zip(shots, counts) if count]
    machine = known[flavor]
    if workers:
        option = evaluate(work, [(machine, workers)], finish=job.finish)
    else:
        limit = MAX_WORKERS
        lead = hardware.coordinators(store.api)[0]
        while (
            limit > 1
            and least_cost([(flavor, limit)], {flavor: machine.price, lead.name: lead.price}, lead.name) > max_usd
        ):
            limit -= 1
        option = make_plan(work, [machine], limit, finish=job.finish).choice
    job.fleet = option.fleet
    try:
        check_cap(max_usd, option)
    except UserError as error:
        raise UserError(f"{error} For a draft: --resolution 360p, --fps 10, or a higher --max-usd.") from None
    return option, (
        f"Draft: {sum(counts)} small frames shared by {option.text}: {price_range(option)}, in about "
        f"{duration(option.time_p50)}{starting(option)} (from the usual time of such frames)."
    )


def _work(shot: ShotFiles, frames: int) -> ShotWork:
    usual, (width, height) = choice(), shot.size
    if short := (shot.remote["look"] or {}).get("short_side"):
        width, height = width * short / min(width, height), short
    megapixels, reference = width * height / 1e6, RESOLUTIONS[usual["resolution"]] ** 2 * 16 / 9 / 1e6
    seconds = usual["seconds"] * (0.5 + 0.5 * megapixels / reference)  # half of a light frame does not follow its size
    return ShotWork(
        name=shot.remote["name"],
        frames=frames,
        engine="cycles" if shot.remote["look"]["name"].startswith("cycles") else "eevee",
        megapixels=megapixels,
        seconds={usual["flavor"]: seconds},
        load=usual["load"],
        first=usual["first"],
        error=0.4,
        cpu_seconds=usual["cpu_seconds"],
        ram_gb=1.5,
        measured=False,
    )


def goodbye(link: str, minutes: str = "") -> str:
    """The last words of a draft, for the agent that made it."""
    when = f"in about {minutes}" if minutes else "now"
    return (
        "This is a DRAFT: true timing, cameras, text and sound; light, materials and sharpness are left out on purpose.\n"
        f"Send this link to the user {when}, and say so: {link}\n"
        "Do not wait for the answer: go on working on the look meanwhile."
    )
