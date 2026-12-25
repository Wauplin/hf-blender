"""Makes an asset move: `recipes/motion/route.py` chooses the way, one Job in the image of Blender does it and takes pictures of it."""

import time
from collections.abc import Callable

from .. import jobs as jobs_api
from ..layout import PROJECT_MOUNT, new_run_id, run_dir
from ..projects import update_project_page
from ..recipes.motion import body, route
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
    plans, asked, numbers, ready = {}, [], {}, {}
    for name in dict.fromkeys(places.check_name(name) for name in names):
        record = takes.read(place, "asset", name) or missing(place, name)
        numbers[name] = record["take"]
        row = chosen(record)
        what = subject or (row.get("from", "") if " " in (row.get("from") or "") else "")
        kind, taken = what_it_is(place, name, record, subject, what)
        plan = plan_for(motion, kind, what, name, way, has_skeleton(row.get("motion") or {}, kind))
        folder = f"{PROJECT_MOUNT}/assets/{name}/takes/{record['take']}"
        one = {"name": name, "folder": folder, "motion": motion, "subject": what, "route": way, "kind": kind, "takes": count}
        one = {key: value for key, value in one.items() if value}
        wait_for_the_same(place, one, say)
        if said := left_behind(place, name, record, one):
            say(f"{name}: made by a command that was interrupted, nothing to pay. Again for another one.")
            ready[name] = said
            continue
        plans[name] = plan
        asked.append(one)
        if taken:
            say(f"{name}: {taken}")
        say(f"{name}: {plan.why}")
        if plan.route == "video" and not way:
            say(f"  {dearer(place, plan, plan_for(motion, kind, what, name, 'code', False))}")
        for warning in plan.warnings:
            say(f"  Note: {warning}")
    done, wrong = [adopt(place, name, numbers[name], said) for name, said in ready.items()], []
    if asked:
        made = run(place, asked, max((plan.flavor for plan in plans.values()), key=route.FLAVORS.index), max_usd, typed, say)
        moved, wrong = each(plans, lambda name: finish(place, name, numbers[name], made))
        done += moved
    update_project_page(place.store, place.project)
    if wrong:
        raise SomeFailed(wrong, done)
    return done


def missing(place: Place, name: str):
    known = ", ".join(place.store.folders(f"{place.project}/assets")) or "none yet"
    raise UserError(f"Project {place.project} has no asset {name}. It has: {known}. Make one: hf blender asset make photo.jpg --name {name}")


def chosen(record: dict) -> dict:
    return next(row for row in record["takes"] if row["take"] == record["take"])


def what_it_is(place: Place, name: str, record: dict, subject: str, what: str) -> tuple[str, str]:
    """The kind of the subject, and what to say about it. The words of --subject win; else the legs of the mesh are counted: a
    teddy bear that stands on two legs is no animal on four. A lamp or a car is what its name says."""
    if said := route.kind_of(subject):
        return said, ""
    word = route.kind_of(what, name)
    if word not in ("biped", "quadruped", "plush"):
        return word or (chosen(record).get("motion") or {}).get("kind", ""), ""
    file = place.local("asset", name) / record["file"]
    if not file.is_file():
        place.store.fetch({f"{place.folder('asset', name)}/{record['file']}": file})
    legs = body.legs(file)
    kind = {2: "biped", 4: "quadruped"}.get(legs, word)
    seen = f"it stands on {'two' if legs == 2 else 'four'} legs" if legs else "from its name"
    other = "a small dog" if kind == "biped" else "a toy robot with two arms and two legs"
    return kind, f'I take it for {route.a_kind(kind)}: {seen}. If not: --subject "{other}"'


def has_skeleton(known: dict, kind: str) -> bool:
    """One that serves this kind: not the bones of a video, nor four legs for a biped."""
    return known.get("file") == "rigged.glb" and known.get("route") != "video" and (not kind or known.get("kind") == kind)


def dearer(place: Place, plan, other) -> str:
    """The route with a video costs several times the others: the user hears it before."""
    video, code = (price_of(place, one.flavor, 1).usd for one in (plan, other))
    lost = f" ({other.warnings[0]})" if other.warnings else ""
    return f"The video makes it dearer: about ${video:.2f}, instead of ${code:.2f} with --route code{lost}."


def price_of(place: Place, flavor: str, count: int) -> work.Price:
    return work.Price(Preset("motion", "motion", flavors=(flavor,), load=USUAL[flavor] + 25 * (count - 1), each=0), [], place)


def plan_for(motion: str, kind: str, subject: str, name: str, way: str | None, rigged: bool):
    try:
        return route.choose(motion, kind, subject, name, way, rigged)
    except ValueError as error:
        raise UserError(f"{name}: {error}") from None


def run(place: Place, asked: list[dict], flavor: str, max_usd: float, typed: str, say) -> work.Made:
    price = price_of(place, flavor, len(asked))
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


def answer(place: Place, name: str, number: int) -> dict:
    return place.store.read_json(f"{place.folder('asset', name)}/takes/{number}/motion.json") or {}


def wait_for_the_same(place: Place, one: dict, say) -> None:
    """The Job of an interrupted command may still be at work on this very request: its end is awaited, not a second one paid."""
    for job in running(place):
        asked = place.store.read_json(f"{run_dir(place.project, job.labels['run'])}/requests.json") or []
        if any({key: value for key, value in other.items() if key != "run"} == one for other in asked):
            say(f"{one['name']}: a Job that you started before is making this: waiting for it, nothing more to pay. {job.url}")
            while jobs_api.is_active(place.store.api.inspect_job(job_id=job.id)):
                time.sleep(5)
            return


def running(place: Place) -> list:
    jobs = jobs_api.list_jobs(place.store.api, active=True, role="run", project=place.project)
    return [job for job in jobs if "-motion-" in (job.labels or {}).get("run", "")]


def left_behind(place: Place, name: str, record: dict, one: dict) -> dict:
    """What a Job made for the same request after its command was interrupted: paid, and nobody has it yet."""
    said = answer(place, name, record["take"])
    known = (chosen(record).get("motion") or {}).get("run")
    return said if said.get("asked") == one and said.get("run") != known and not said.get("error") else {}


def finish(place: Place, name: str, number: int, made: work.Made) -> Asset:
    said = answer(place, name, number)
    if said.get("error") or said.get("run") != made.run.id:  # of another run: this Job ended before it wrote its own
        reason = said.get("error") if said.get("run") == made.run.id else ""
        raise UserError(f"{name} does not move: {reason or made.trouble or 'the Job left nothing'}")
    return adopt(place, name, number, said)


def adopt(place: Place, name: str, number: int, said: dict) -> Asset:
    """The motion of a take goes in its row and in the record; the file with its skeleton becomes the asset. The record is read again:
    another command may have added takes since."""
    record = takes.read(place, "asset", name) or missing(place, name)
    row = next(row for row in record["takes"] if row["take"] == number)
    row["motion"] = {key: value for key, value in said.items() if key != "asked"}
    return Asset(place, "asset", name, takes.choose(place, "asset", name, record, number))


__all__ = ["animate", "use"]
