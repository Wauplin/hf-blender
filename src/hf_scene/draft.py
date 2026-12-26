"""A draft: the whole video, early, small and raw, with its real timing, text and sound. To be sent to whoever asked for it while
the work goes on. Its choices (look, size, GPU) are measured ones, in data/draft.json.
"""

import json
import math
from functools import cache
from importlib.resources import files

from . import hardware
from .estimate import check_cap, starting
from .film.formats import RESOLUTIONS
from .planner import Option, ShotWork, duration, evaluate, make_plan
from .remote.budget import least_cost
from .render import ShotFiles
from .spec import RenderJob, UserError
from .store import Store

PATIENCE = 60  # seconds without any GPU, from their launch, after which CPUs do it
CPU = "cpu-upgrade"
SEVERAL_BLENDERS = 80  # frames for each GPU from which more than one Blender on it is worth its start
UNKNOWN_FRAMES = 250  # of a .blend that nobody opened yet, which is also what a new one says


@cache
def choice() -> dict:
    return json.loads(files("hf_scene").joinpath("data/draft.json").read_text())


def look(name: str | None = None, resolution: str | None = None, flavor: str | None = None) -> dict:
    """For Shot.look. `resolution`: when the scene, not the settings, says the shape of the picture."""
    usual = choice()["cpu"] if flavor and flavor.startswith("cpu") else choice()
    chosen = {"name": name or usual["look"]}
    return chosen | ({"short_side": RESOLUTIONS[resolution]} if resolution else {})


def step_of(fps: float | None, wanted: float | None = None) -> int:
    """One frame in how many. Unknown rate: 24 to 30, like most."""
    return max(1, round((fps or 30) / (wanted or choice()["fps"])))


def plan_draft(
    job: RenderJob, shots: list[ShotFiles], store: Store, flavor: str | None, workers: int | None, max_usd: float
) -> tuple[Option | None, str]:
    """Sets the fleet. Returns what to expect, and one line that says it."""
    counts = [UNKNOWN_FRAMES if shot.missing is None else len(shot.missing) for shot in shots]
    usual = choice()
    if not any(counts):
        job.fleet = [(flavor or next(iter(usual["gpus"])), 1)]
        return None, "Draft: every frame is there already, one CPU job makes the video again."
    known = hardware.flavors(store.api)
    machines = [known[name] for name in ([flavor] if flavor else usual["gpus"]) if name in known]
    if not machines:  # a CPU, for example
        cpu = usual["cpu"]
        count = min(max(math.ceil(sum(counts) / cpu["frames_per_job"]), cpu["min_jobs"]), cpu["max_jobs"], sum(counts))
        job.fleet = [(flavor, workers or count)]
        return (
            None,
            f"Draft: {sum(counts)} small frames on {job.workers} x {flavor}, at an unknown price: --max-usd {max_usd:.2f} stops it.",
        )
    work = [_work(shot, count) for shot, count in zip(shots, counts) if count]
    if workers:
        option = evaluate(work, [(machines[0], workers)], finish=job.finish)
    else:
        lead, dearest, limit = hardware.coordinators(store.api)[0], machines[0], usual["max_jobs"]
        limit = min(limit, math.ceil(sum(counts) / usual["frames_per_job"]))  # each GPU is paid from its start
        prices = {dearest.name: dearest.price, lead.name: lead.price}
        while limit > 1 and least_cost([(dearest.name, limit)], prices, lead.name) > max_usd:
            limit -= 1
        option = make_plan(work, machines, limit, finish=job.finish).choice
    job.fleet = option.fleet
    if sum(counts) / option.workers >= SEVERAL_BLENDERS:  # not counted in the price: they gain 10 to 100%
        option.procs = {name: usual["blenders"].get(name, 1) for name, _ in option.fleet}
    try:
        check_cap(max_usd, option)
    except UserError as error:
        raise UserError(f"{error} For a draft: --resolution 360p, --fps 10, or a higher --max-usd.") from None
    return option, (
        f"Draft: {sum(counts)} small frames shared by {option.text}: {option.dollars}, in about "
        f"{duration(option.time_p50)}{starting(option)} (from the usual time of such frames)."
    )


def _work(shot: ShotFiles, frames: int) -> ShotWork:
    usual, (width, height), look = choice(), shot.size, shot.remote["look"] or {}
    engine = str(shot.remote["settings"].get("engine", "")).lower()  # without a raw look: `draft --engine`
    if short := look.get("short_side"):
        width, height = width * short / min(width, height), short
    megapixels, reference = width * height / 1e6, RESOLUTIONS[usual["resolution"]] ** 2 * 16 / 9 / 1e6
    scale = 0.5 + 0.5 * megapixels / reference  # half of a light frame does not follow its size
    return ShotWork(
        name=shot.remote["name"],
        frames=frames,
        engine="cycles" if look.get("name", engine).startswith("cycles") else "eevee",
        megapixels=megapixels,
        seconds={name: seconds * scale for name, seconds in usual["gpus"].items()},
        load=usual["load"],
        first=usual["first"],
        error=usual["error"],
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
