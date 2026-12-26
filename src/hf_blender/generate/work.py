"""Runs a recipe on a GPU Job. It writes its files in `takes/<n>/` of the bucket itself: nothing is lost when this computer closes."""

import math
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import HfApi, Volume

from .. import jobs as jobs_api
from ..command import _meta
from ..layout import PROJECT_MOUNT, new_run_id, run_dir
from ..planner import duration
from ..render import NoGpu, RenderError, Run, _encode, _package_files
from ..spec import UserError
from . import presets
from .place import Place
from .presets import OWN, Preset

UV_IMAGE = "ghcr.io/astral-sh/uv:python3.12-bookworm"
PATIENCE = 180  # seconds to wait for a GPU, before the next flavor of the preset is asked
QUEUE = 1800  # seconds after which a Job that got no machine is dropped: nobody may be there any more
AROUND = 20  # seconds that nobody pays: sending the code, starting the Job, fetching the files
MARGIN = 1.5  # what a Job may cost, for --max-usd: this many times what it usually costs
STEP = 20  # percent between two lines of progress
FILES = ("image", "audio")  # the inputs that are files


@dataclass
class Request:
    """One call of the recipe. `out`: folder of its (first) take, in the project."""

    inputs: dict
    settings: dict
    out: str
    amount: float = 1  # assets, or minutes of song
    takes: int = 1  # how many it may write: `out` and the numbers after it


@dataclass
class Made:
    run: Run
    cost_usd: float = 0.0
    trouble: str = ""  # why the Job ended badly: some takes may be there all the same
    each: float = 0.0  # the share of one request in cost_usd


def make(kind: str, preset: Preset, requests: list[Request], place: Place, max_usd: float, typed: str, say: Callable, what: str = "") -> Made:
    """`what` is asked, in words, when it is more than one thing."""
    presets.check_settings(preset, requests[0].settings)
    price = Price(preset, requests, place)
    say(f"{what} in one GPU Job, {price.text}." if what else f"On a GPU Job, {price.text}.")
    price.check(max_usd, " Fewer: --takes 1." if "takes" in what else "")
    run_id = new_run_id(kind)
    folder = run_dir(place.project, run_id)
    files, asked = sent(requests)
    place.store.upload({f"{folder}/{path}": content for path, content in (files | code_of(preset)).items()} | {f"{folder}/requests.json": _encode(asked)} | held(requests, place))
    shell = ["bash", f"{PROJECT_MOUNT}/runs/{run_id}/code/hf_blender/recipes/shared/job.sh", preset.recipe, f"{PROJECT_MOUNT}/runs/{run_id}/requests.json"]
    options = {"image": UV_IMAGE, "command": shell, "env": {}}
    made = start(kind, run_id, list(preset.flavors), options, place, price, max_usd, typed, say)
    made.each = round(made.cost_usd / len(requests), 4)
    return made


class Price:
    """What a Job usually takes and costs, from the table of presets and today's prices."""

    def __init__(self, preset: Preset, requests: list[Request], place: Place):
        self.preset, self.place = preset, place
        self.seconds = preset.seconds(sum(r.amount for r in requests))
        self._prices: dict = {}

    @property
    def prices(self) -> dict[str, float]:
        self._prices = self._prices or jobs_api.prices(self.place.store.api)
        return self._prices

    @property
    def usd(self) -> float:
        flavor = self.preset.flavors[0]
        if flavor not in self.prices:
            raise UserError(f"There is no hardware {flavor}. See: hf blender hardware")
        return self.prices[flavor] * (self.seconds / 60 + 1)  # each minute of the clock that it touches: one more on average

    @property
    def text(self) -> str:
        if not self.preset.measured:
            return f"on {self.preset.flavors[0]}, ${self.prices[self.preset.flavors[0]]:.3f} a minute: how long it takes is not known"
        return f"about {duration(self.seconds + AROUND)} and ${self.usd:.2f}"

    def check(self, max_usd: float, hint: str = "") -> None:
        if self.preset.measured and self.usd * MARGIN > max_usd:
            raise UserError(f"Not launched: this usually costs ${self.usd:.2f} and may cost ${self.usd * MARGIN:.2f}, above --max-usd {max_usd:g}.{hint}")

    def timeout(self, flavor: str, max_usd: float) -> int:
        """Seconds. The Job ends before it costs more than `max_usd`."""
        most = max_usd / self.prices[flavor] * 60
        usual = 600 + 4 * self.seconds if self.preset.measured else math.inf
        return max(60, round(min(most, usual, 6 * 3600)))


def start(kind: str, run_id: str, flavors: list[str], options: dict, place: Place, price: Price, max_usd: float, typed: str, say) -> Made:
    """One Job with the project at /project, followed to its end. The next flavor when no machine comes."""
    api = place.store.api
    for number, flavor in enumerate(flavors):
        last = number == len(flavors) - 1
        with jobs_api.Launch(api) as launch:
            job = launch.start(
                api.run_job,
                project=place.project,
                labels={"run": run_id, "role": "run"},
                flavor=flavor,
                timeout=price.timeout(flavor, max_usd),
                scheduling_timeout=QUEUE,
                volumes=[Volume(type="bucket", source=place.store.bucket, path=place.project, mount_path=PROJECT_MOUNT)],
                **options,
            )
            meta = _meta(run_id, place.project, kind, [(flavor, 1)], typed) | {"jobs": [job.id], "max_usd": max_usd}
            meta["estimate"] = {"time_s": round(price.seconds + AROUND), "cost_usd": round(price.usd, 3)} if price.preset.measured else None
            run = Run(place.store, place.project, run_id, meta, price.prices)
            run.save()
        say(f"{flavor}: {job.url}")
        follow_log(api, job.id, say)
        trouble = ""
        try:
            run.wait(lambda text: None, patience=None if last else PATIENCE)
        except NoGpu as error:
            say(f"{error} Trying {flavors[number + 1]}.")
            continue
        except KeyboardInterrupt:
            after = "The same command later waits for it and takes what it made, free" if kind == "motion" else f"Its takes stay: choose one later with hf blender {'song' if kind == 'song' else 'asset make'} --name NAME --use take-N"
            say(f"\nThe Job goes on, and costs money: hf blender stop {run_id}\n{after}.")
            raise
        except RenderError as error:  # some of the takes may be there: their result.json says what went wrong
            trouble = str(error)
        return Made(run, (run.meta.get("actual") or {}).get("cost_usd") or 0.0, trouble)


def held(requests: list[Request], place: Place) -> dict[str, bytes]:
    """A small file in the folder of each take to come: another command on the same asset, started meanwhile, gets the next numbers."""
    marks = {}
    for request in requests:
        root, first = request.out.rsplit("/", 1)
        marks |= {f"{place.project}/{root}/{int(first) + i}/asked.json": _encode({"settings": request.settings}) for i in range(request.takes)}
    return marks


def sent(requests: list[Request]) -> tuple[dict, list[dict]]:
    """The files of the inputs, and requests.json, where they have the names that the Job sees."""
    files, asked, names = {}, [], {}
    for number, request in enumerate(requests, 1):
        inputs = {}
        for name, value in request.inputs.items():
            if name in FILES and value:
                path = names.setdefault(value, f"source/{number}{Path(value).suffix.lower()}")  # once for all its takes
                files[path], value = Path(value), path
            inputs[name] = value
        asked.append({"inputs": inputs, "settings": request.settings, "out": f"{PROJECT_MOUNT}/{request.out}"})
    return files, asked


def code_of(preset: Preset) -> dict:
    """The part of this package that a recipe needs."""
    needed = ("hf_blender/__init__.py", "hf_blender/audio/", "hf_blender/recipes/shared/", f"hf_blender/recipes/{preset.recipe}/")
    files: dict = {f"code/{path}": file for path, file in _package_files().items() if path.startswith(needed)}
    if preset.own:
        folder = f"code/hf_blender/recipes/{OWN}"
        files |= {f"{folder}/recipe.py": preset.own, f"{folder}/requirements.txt": preset.requirements().encode()}
    return files


def follow_log(api: HfApi, job: str, say: Callable) -> None:
    """Tells the steps, `[1] 35% painting`: a few for each thing that is made. In the background: it ends with the Job."""

    def read() -> None:
        shown: dict[str, int] = {}
        try:
            for line in api.fetch_job_logs(job_id=job, follow=True):
                for number, percent, step in re.findall(r"\[(\d+)\] +(\d+)% (.+?)(?=\[\d+\] |$)", line.strip()):
                    if int(percent) >= shown.get(number, -STEP) + STEP:
                        shown[number] = int(percent)
                        say(f"  [{number}] {percent}% {step}")
        except Exception:  # the log is a comfort: run.wait knows how the Job ends
            return

    threading.Thread(target=read, daemon=True).start()
