"""Makes an asset move: `recipes/motion/route.py` chooses the way, one Job in the image of Blender does it and takes pictures of it."""

from collections.abc import Callable

from .. import jobs as jobs_api
from ..layout import PROJECT_MOUNT, new_run_id, run_dir
from ..projects import update_project_page
from ..recipes.motion import route
from ..render import _encode, _package_files
from ..spec import UserError
from . import place as places
from . import takes, work
from .asset import Asset, SomeFailed, each, use
from .place import Place
from .presets import Preset

# seconds of the Job, by the machine that the route needs: 25 December 2026, benchmarks/data/motion_runs.json
USUAL = {"t4-small": 90, "l4x1": 170, "rtx-pro-6000": 280}
LARGER = {"t4-small": "l4x1", "l4x1": "a10g-large"}  # when no machine comes


def animate(
    names: list[str],
    motion: str,
    *,
    subject: str = "",
    way: str | None = None,
    count: int | None = None,
    max_usd: float = 1.0,
    project: str | None = None,
    typed: str = "",
    place: Place | None = None,
    say: Callable[[str], None] = lambda text: None,
) -> list[Asset]:
    """The chosen take of each asset learns `motion`: "walks in and waves". `way`: a route, else the best one for the subject.
    `subject`: what it is, when its name does not say it. `count`: takes of the skeleton, or of the video."""
    place = place or places.find(project)
    if count is not None and not 1 <= count <= 20:
        raise UserError(f"--takes must be from 1 to 20, not {count}.")
    plans, asked, numbers = {}, [], {}
    for name in dict.fromkeys(places.check_name(name) for name in names):
        record = takes.read(place, "asset", name) or missing(place, name)
        numbers[name] = record["take"]
        row = chosen(record)
        what = subject or (row.get("from", "") if " " in (row.get("from") or "") else "")
        known = row.get("motion") or {}
        plan = plan_for(motion, known.get("kind", "") if not subject else "", what, name, way, "clips" in known and known.get("file") == "rigged.glb")
        plans[name] = plan
        say(f"{name}: {plan.why}")
        for warning in plan.warnings:
            say(f"  Note: {warning}")
        folder = f"{PROJECT_MOUNT}/assets/{name}/takes/{record['take']}"
        one = {"name": name, "folder": folder, "motion": motion, "subject": what, "route": way, "kind": known.get("kind"), "takes": count}
        asked.append({key: value for key, value in one.items() if value})
    made = run(place, asked, max((plan.flavor for plan in plans.values()), key=route.FLAVORS.index), max_usd, typed, say)
    done, wrong = each(plans, lambda name: finish(place, name, numbers[name], made))
    update_project_page(place.store, place.project)
    if wrong:
        raise SomeFailed(wrong, done)
    return done


def missing(place: Place, name: str):
    known = ", ".join(place.store.folders(f"{place.project}/assets")) or "none yet"
    raise UserError(f"Project {place.project} has no asset {name}. It has: {known}. Make one: hf blender asset make photo.jpg --name {name}")


def chosen(record: dict) -> dict:
    return next(row for row in record["takes"] if row["take"] == record["take"])


def plan_for(motion: str, kind: str, subject: str, name: str, way: str | None, rigged: bool):
    try:
        return route.choose(motion, kind, subject, name, way, rigged)
    except ValueError as error:
        raise UserError(f"{name}: {error}") from None


def run(place: Place, asked: list[dict], flavor: str, max_usd: float, typed: str, say) -> work.Made:
    seconds = USUAL[flavor] + 25 * (len(asked) - 1)
    price = work.Price(Preset("motion", "motion", flavors=(flavor,), load=seconds, each=0), [], place)
    say(f"On a GPU Job, {price.text}.")
    price.check(max_usd)
    run_id = new_run_id("motion")
    asked = [{**one, "run": run_id} for one in asked]
    folder = run_dir(place.project, run_id)
    code = {f"{folder}/code/{path}": file for path, file in _package_files().items() if "/recipes/assets" not in path and "/recipes/songs" not in path}
    place.store.upload(code | {f"{folder}/requests.json": _encode(asked)})
    root = f"{PROJECT_MOUNT}/runs/{run_id}"
    options = {
        "image": jobs_api.IMAGE,
        "command": ["python3", "-m", "hf_blender.recipes.motion.run", f"{root}/requests.json"],
        "env": {"PYTHONPATH": f"{root}/code", "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"},
    }
    flavors = [flavor, *([LARGER[flavor]] if flavor in LARGER else [])]
    return work.start("motion", run_id, flavors, options, place, price, max_usd, typed, say)


def finish(place: Place, name: str, number: int, made: work.Made) -> Asset:
    """The motion of a take goes in its row and in the record; the file with its skeleton becomes the asset. The record is read again:
    another command may have added takes since."""
    record = takes.read(place, "asset", name) or missing(place, name)
    row = next(row for row in record["takes"] if row["take"] == number)
    said = place.store.read_json(f"{place.folder('asset', name)}/takes/{number}/motion.json") or {}
    if said.get("error") or said.get("run") != made.run.id:  # of another run: this Job ended before it wrote its own
        reason = said.get("error") if said.get("run") == made.run.id else ""
        raise UserError(f"{name} does not move: {reason or made.trouble or 'the Job left nothing'}")
    row["motion"] = said
    return Asset(place, "asset", name, takes.choose(place, "asset", name, record, number))


__all__ = ["animate", "use"]
