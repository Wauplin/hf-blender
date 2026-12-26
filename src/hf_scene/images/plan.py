"""How long pictures take, on which GPUs, for how much. From what the same scene took before (a draft, an earlier picture), else
from its size and samples alone. The choice of the fleet is the one of videos (planner.py)."""

import hashlib
import json
import math
import time
from dataclasses import dataclass

from .. import hardware
from ..estimate import DEFAULT_FLAVORS, starting
from ..planner import DEFAULT_TIME_VALUE, Option, ShotWork, burden, duration, evaluate, make_plan
from ..projects import list_runs
from ..render import ShotFiles
from ..spec import RenderJob, UserError, as_before
from ..store import Store

MOST_GPUS = 50
SMALL = 30  # seconds of work that make a GPU worth its first minute, which is paid whole: small pictures share one...
AT_LEAST = 4  # ... but a few of them do not wait for each other
DRAFT_TIME_VALUE = 0.05  # dollars per minute of waiting: a draft costs a cent or two, and comes in half a minute anyway
LAST_RUNS = 12  # of the project, where to look for the times of a scene
SAVING = 0.25  # seconds for each megapixel, on any GPU: denoise, read back, write the file
# Samples that a typical pixel gets with a noise threshold of 0.02, and how they grow when it goes down: the median of the seven
# scenes of benchmarks/data/image_quality.json, where they differ by 6 times.
NOISE_SAMPLES, NOISE_POWER = 800, 1.2
MEASURED, ADAPTIVE, GUESSED = 0.2, 0.5, 0.9  # relative error of the seconds of one picture


@dataclass
class Look:
    """What the time of a picture depends on."""

    engine: str  # cycles or eevee
    width: int
    height: int
    samples: int
    noise: float = 0.0

    @property
    def megapixels(self) -> float:
        return self.width * self.height / 1e6

    @property
    def usual_samples(self) -> float:
        """With a noise threshold, most pixels stop before the last sample."""
        if self.engine == "eevee" or not self.noise:
            return self.samples
        return min(self.samples, NOISE_SAMPLES * (0.02 / self.noise) ** NOISE_POWER)


def subject(remote: dict) -> str:
    """What is in front of the camera, whatever the camera, the size, the samples and the variant: those pictures take similar times."""
    same = {key: remote[key] for key in ("files", "source", "scene", "base")} | {"context": as_before(remote["context"])}
    return hashlib.sha256(json.dumps(same, sort_keys=True).encode()).hexdigest()[:12]


def records(store: Store, project: str, sources: set[str]) -> list[dict]:
    """The pictures of these files in the last runs of the project, the latest first: rows of images.json that have a time."""
    found = []
    for meta in reversed(list_runs(store, project, LAST_RUNS)):
        rows = ((meta.get("actual") or {}).get("result") or {}).get("images")
        rows = [row for row in rows or [] if isinstance(row, dict)]  # the images of `hf scene still` are only names
        found += [row for row in rows if row.get("source") in sources and row.get("seconds")]
    return found


def same_scene(shot: ShotFiles, seen: list[dict]) -> list[dict]:
    """The pictures of this scene as it is now, else those of the file before its last changes."""
    mine = [row for row in seen if row["source"] == shot.remote["source"]]
    return [row for row in mine if row["subject"] == subject(shot.remote)] or mine


def look_of(shot: ShotFiles, seen: list[dict]) -> Look:
    """What will be rendered: what is asked, else what the scene says when we know it, else the defaults."""
    asked, wish = shot.remote["settings"], shot.remote["picture"]
    mine = same_scene(shot, seen)
    own = ((shot.info or {}).get("picture") or {}).get("own") or next((row["own"] for row in mine if "own" in row), {})
    usual = {"engine": "cycles", "width": 1920, "height": 1080, "samples": 128, "noise_threshold": 0}
    if asked.get("engine") and asked["engine"] != own.get(
        "engine", "cycles"
    ):  # each engine has its own number of samples
        usual |= {"samples": 64}
        own = {key: value for key, value in own.items() if key not in ("samples", "noise_threshold")}
    all_of_it = {**usual, **shot.remote["defaults"], **own, **asked}
    look = Look(*(all_of_it[key] for key in usual))
    if draft := wish.get("draft"):
        factor = min(1.0, draft["short_side"] / min(look.width, look.height))
        samples = min(look.samples, draft["samples"])
        look = Look(look.engine, round(look.width * factor), round(look.height * factor), samples)
    return look


def expected_seconds(row: dict, look: Look) -> float:
    """From one measured picture to another of the same scene: its samples follow the pixels and their number, the rest hardly."""
    before = Look(_engine(row), row["width"], row["height"], row["samples"], row.get("noise") or 0)
    if before == look:
        return row["seconds"]
    sampling = row.get("sampling_seconds") or 0.8 * row["seconds"]
    grown = look.megapixels * look.usual_samples / (before.megapixels * before.usual_samples)
    rest = max(0.0, row["seconds"] - sampling)
    return rest + sampling * grown + SAVING * max(0.0, look.megapixels - before.megapixels)


def _engine(row: dict) -> str:
    return "cycles" if row["engine"] == "CYCLES" else "eevee"


def work_of(shot: ShotFiles, seen: list[dict]) -> ShotWork:
    look, name = look_of(shot, seen), shot.remote["name"]
    alike = [row for row in same_scene(shot, seen) if _engine(row) == look.engine]
    common = {"name": name, "frames": len(shot.missing or []), "engine": look.engine, "megapixels": look.megapixels}
    if not alike:
        rule = hardware.data()["quick"]
        if look.engine == "cycles":
            seconds = 0.3 + look.megapixels * look.usual_samples / rule["cycles_megasamples_per_second"]
        else:
            seconds = 0.2 + rule["eevee_seconds_per_frame_1080p"] * look.megapixels / 2.07
        times = {hardware.data()["reference"]: seconds}
        return ShotWork(**common, seconds=times, load=rule["load"], first=rule["first"], error=GUESSED, measured=False)
    changed = alike[0]["subject"] != subject(shot.remote)
    row = min(alike, key=lambda row: (row["name"] != name, row.get("camera") != shot.remote["camera"]))
    seconds = expected_seconds(row, look)
    rest = max(0.0, row["seconds"] - (row.get("sampling_seconds") or 0.8 * row["seconds"]))
    return ShotWork(
        **common,
        seconds={row["flavor"]: seconds},
        load=row.get("load") or 5,
        first=1.5,
        error=ADAPTIVE if look.noise or changed else MEASURED,
        vram_gb=(row.get("vram_mb") or 0) / 1024
        + 0.16 * max(0.0, look.megapixels - row["width"] * row["height"] / 1e6),
        fixed=min(1.0, rest / seconds) if look.engine == "cycles" else 0.0,
    )


@dataclass
class Price:
    """What pictures will cost, before they are paid."""

    option: Option | None  # None: every picture is there already
    pictures: int  # to render
    source: str  # where the price comes from, in words

    @property
    def text(self) -> str:
        what = f"{self.pictures} picture{'s' * (self.pictures != 1)}"
        if not self.option:
            return "Every picture is there already: nothing to render, one CPU job hands them over."
        option = self.option
        return (
            f"{what} on {option.text}: {option.dollars}, in about {duration(option.time_p50)}{starting(option)} "
            f"({self.source})."
        )

    def to_dict(self) -> dict | None:
        if not self.option:
            return {"usd": 0, "max_usd": 0, "seconds": 20, "pictures": 0, "source": self.source}
        option = self.option
        return {
            "usd": option.price,
            "max_usd": option.cost_p90,
            "seconds": option.time_p50,
            "fleet": option.text,
            "pictures": self.pictures,
            "source": self.source,
        }


def price(
    job: RenderJob,
    shots: list[ShotFiles],
    store: Store,
    seen: list[dict],
    flavor: str | None,
    workers: int | None,
    later: bool = False,
    max_usd: float | None = None,
) -> Price:
    """Sets `job.fleet`. `later`: launched at an unknown moment. A clock minute is paid whole, so the same pictures can cost twice
    as much when they start late in one: then the price covers every second of the minute. `max_usd`: with
    known times, fewer GPUs rather than more than the cap."""
    work = [found for shot in shots if (found := work_of(shot, seen)).frames]
    if not work:
        job.fleet = [(flavor or DEFAULT_FLAVORS[0], 1)]
        return Price(None, 0, "all of them are finished")
    known = hardware.flavors(store.api)
    if flavor and flavor not in known:
        raise UserError(f"No speed data for {flavor!r}, so no price. Known: {', '.join(known)}.")
    draft = all(shot.remote["picture"].get("draft") for shot in shots)  # any small GPU does it in seconds
    names = [flavor] if flavor else [name for name in DEFAULT_FLAVORS if name in known] if draft else list(known)
    machines, second = [known[name] for name in names], None if later else time.time() % 60
    if workers:
        best = min(machines, key=lambda machine: _seconds(work, machine))
        option = evaluate(work, [(best, min(workers, len(work)))], finish=job.finish, second=second)
    else:
        worth = DRAFT_TIME_VALUE if draft else DEFAULT_TIME_VALUE
        found = make_plan(work, machines, most_gpus(work), finish=job.finish, second=second, time_value=worth)
        option = found.choice
        if max_usd and option.cost_p90 > max_usd and all(shot.measured for shot in work):
            fits = [one for one in found.options if one.cost_p90 <= max_usd]
            option = min(fits, key=lambda one: burden(one, worth), default=option)
    job.fleet = option.fleet
    measured = [shot for shot in work if shot.measured]
    source = "from the times of its pictures so far"
    if not measured:
        source = "a rule of thumb, can be wrong by 3 times"
        source += "" if draft else "; --draft measures it for 1 to 4 cents"
    elif len(measured) < len(work):
        source += f", and a rule of thumb for {len(work) - len(measured)} of them"
    return Price(option, len(work), source)


def most_gpus(work: list[ShotWork]) -> int:
    """Seventy-five maps of half a second went to 50 GPUs, each paid for a minute (25 December 2026): opening the scene counts, no more."""
    seconds = sum(shot.load + shot.first + shot.frames * min(shot.seconds.values()) for shot in work)
    return min(MOST_GPUS, len(work), max(AT_LEAST, math.ceil(seconds / SMALL)))


def _seconds(work: list[ShotWork], machine: hardware.Flavor) -> float:
    return evaluate(work, [(machine, 1)], draws=20).time_p50


def enough(option: Option) -> float:
    """A cap that lets these pictures start and finish, 9 times out of 10 with some room."""
    cap = option.cost_p90 * 1.2
    return math.ceil(cap) if cap > 1 else math.ceil(cap * 100) / 100


def check(found: Price, max_usd: float, shots: list[ShotFiles], seen: list[dict]) -> None:
    """Refuse what will probably cost more than the cap. A rule of thumb is not a reason to refuse, unless it is far above: the
    run stops at the cap anyway."""
    option = found.option
    if not option or (option.cost_p90 if option.measured or option.cost_p90 <= max_usd else option.price) <= max_usd:
        return
    looks = [look_of(shot, seen) for shot in shots if shot.missing]
    heavy = max(looks, key=lambda look: look.megapixels * look.samples)
    advice = [f"--max-usd {enough(option):g}"]
    if heavy.samples > 512:
        advice.insert(0, f"--samples 512 instead of {heavy.samples} (rarely visible)")
    elif heavy.megapixels > 9:
        advice.insert(0, "a smaller --size")
    raise UserError(
        f"Not launched: {found.text} That may go above --max-usd {max_usd:g}. Choose: {', or '.join(advice)}."
    )
