"""Runs a recipe where it is cheapest: on a ZeroGPU Space of the Hub, which costs quota and no money, or on a GPU Job.

Both write the same files in `takes/<n>/` of the bucket. A Job writes them itself: nothing is lost when this computer closes.
"""

import math
import os
import re
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import HfApi, Volume

from .. import jobs as jobs_api
from ..command import _meta
from ..layout import PROJECT_MOUNT, new_run_id, run_dir
from ..planner import duration
from ..recipes.shared.takes import spread
from ..render import NoGpu, RenderError, Run, _encode, _package_files
from ..space_client import Event, Space, SpaceError
from ..spec import UserError
from .place import Place
from .presets import OWN, Preset

UV_IMAGE = "ghcr.io/astral-sh/uv:python3.12-bookworm"
PATIENCE = 180  # seconds to wait for a GPU, before the next flavor of the preset is asked
AROUND = 30  # seconds that nobody pays: sending the code, starting the Job, fetching the files
MARGIN = 1.5  # what a Job may cost, for --max-usd: this many times what it usually costs
AT_ONCE = {"asset": 3, "song": 1}  # calls that a Space takes for one command. A song call makes up to 4 takes
STEP = 20  # percent between two lines of progress
FILES = ("image", "audio")  # the inputs that are files


@dataclass
class Request:
    """One call of the recipe. `out`: folder of its (first) take, in the project."""

    inputs: dict
    settings: dict
    out: str
    amount: float = 1  # assets, or minutes of song


@dataclass
class Made:
    place: str  # space or job
    run: Run | None = None
    cost_usd: float = 0.0
    trouble: str = ""  # why the Job ended badly: some takes may be there all the same


def make(kind: str, preset: Preset, requests: list[Request], place: Place, on: str, max_usd: float, typed: str, say: Callable) -> Made:
    """`on`: auto, space or job. Auto takes the Space for a few things when there is quota, else a Job, and says so."""
    price = Price(preset, requests, place)
    if on == "space" and not preset.space:
        raise UserError(f"Preset {preset.name} has no Space: leave out --on space.")
    if on == "job" and not preset.recipe:
        raise UserError(f"{preset.space} is a Space, it does not run on a Job: leave out --on job.")
    if preset.space and (on == "space" or on == "auto" and (len(requests) <= AT_ONCE[kind] or not preset.recipe)):
        try:
            return on_space(preset, requests, place, say)
        except SpaceError as error:
            if on == "space" or not error.elsewhere or not preset.recipe:
                raise
            say(f"{error} Going on with a GPU Job, {price.text}.")
    else:
        say(f"On a GPU Job, {price.text}.")
    price.check(max_usd)
    return on_job(kind, preset, requests, place, price, max_usd, typed, say)


class Price:
    """What a Job usually takes and costs, from the table of presets and today's prices."""

    def __init__(self, preset: Preset, requests: list[Request], place: Place):
        self.preset, self.place = preset, place
        self.seconds = preset.seconds(sum(r.amount for r in requests), any(r.inputs.get("text") for r in requests))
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
        return self.prices[flavor] * math.ceil(self.seconds / 60 + 0.5)  # whole minutes of the clock, half a one more on average

    @property
    def text(self) -> str:
        if not self.preset.measured:
            return f"on {self.preset.flavors[0]}, ${self.prices[self.preset.flavors[0]]:.3f} a minute: how long it takes is not known"
        return f"about {duration(self.seconds + AROUND)} and ${self.usd:.2f}"

    def check(self, max_usd: float) -> None:
        if self.preset.measured and self.usd * MARGIN > max_usd:
            raise UserError(f"Not launched: this usually costs ${self.usd:.2f} and may cost ${self.usd * MARGIN:.2f}, above --max-usd {max_usd:g}.")

    def timeout(self, flavor: str, max_usd: float) -> int:
        """Seconds. The Job ends before it costs more than `max_usd`."""
        most = max_usd / self.prices[flavor] * 60
        usual = 600 + 4 * self.seconds if self.preset.measured else math.inf
        return max(60, round(min(most, usual, 6 * 3600)))


# ---- on a Job


def on_job(kind: str, preset: Preset, requests: list[Request], place: Place, price: Price, max_usd: float, typed: str, say) -> Made:
    run_id = new_run_id(kind)
    folder = run_dir(place.project, run_id)
    files, asked = sent(requests)
    place.store.upload({f"{folder}/{path}": content for path, content in (files | code_of(preset)).items()} | {f"{folder}/requests.json": _encode(asked)})
    shell = ["bash", f"{PROJECT_MOUNT}/runs/{run_id}/code/hf_blender/recipes/shared/job.sh", preset.recipe, f"{PROJECT_MOUNT}/runs/{run_id}/requests.json"]
    options = {"image": UV_IMAGE, "command": shell, "env": {}}
    return start(kind, run_id, list(preset.flavors), options, place, price, max_usd, typed, say)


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
        except RenderError as error:  # some of the takes may be there: their result.json says what went wrong
            trouble = str(error)
        return Made("job", run, (run.meta.get("actual") or {}).get("cost_usd") or 0.0, trouble)


def sent(requests: list[Request]) -> tuple[dict, list[dict]]:
    """The files of the inputs, and requests.json, where they have the names that the Job sees."""
    files, asked = {}, []
    for number, request in enumerate(requests, 1):
        inputs = {}
        for name, value in request.inputs.items():
            if name in FILES and value:
                path = f"source/{number}{Path(value).suffix.lower()}"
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


# ---- on a Space


def on_space(preset: Preset, requests: list[Request], place: Place, say) -> Made:
    space = Space(preset.space, api=space_api(), follow=Follower(say))
    need = space.plan(requests[0].settings)["quota_seconds"]
    left = space.check_quota(need * len(requests))
    quota = f", you have {left:.0f} s left today" if left < math.inf else ""
    say(f"On the Space {preset.space}: no money, about {need * len(requests) / 1.5:.0f} s of your ZeroGPU day{quota}.")
    for request in requests:
        with tempfile.TemporaryDirectory() as folder:
            inputs = {name: Path(value) if name in FILES and value else value for name, value in request.inputs.items()}
            done = space.call("make", {**inputs, "settings": request.settings}, Path(folder) / "files", need=need)
            facts = done.data[1]
            folders = spread(list(done.files.values()), facts, Path(folder) / "takes" / Path(request.out).name)
            root = request.out.rsplit("/", 1)[0]
            files = {f"{place.project}/{root}/{made.name}/{file.name}": file for made in folders for file in made.iterdir()}
            place.store.upload(files)
    return Made("space")


def space_api() -> HfApi:
    """HF_BLENDER_SPACE_TOKEN_FILE: a file with another token for the Space alone, for a login that may not call it."""
    file = os.environ.get("HF_BLENDER_SPACE_TOKEN_FILE")
    return HfApi(library_name="hf-blender", token=Path(file).read_text().strip() if file else None)


class Follower:
    """The steps of a call, each once."""

    def __init__(self, say: Callable):
        self.say, self.shown = say, ""

    def __call__(self, event: Event) -> None:
        if event.stage in ("waking", "queued", "running") and (event.stage, event.text) != self.shown and str(event):
            self.shown = (event.stage, event.text)
            self.say(f"  {event}")
