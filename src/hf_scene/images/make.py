"""The whole way of a picture: open the scene if nobody did, say the price, render, bring the files here."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from .. import jobs as jobs_api
from .. import made_of
from ..assets import recall_assets
from ..layout import new_run_id, run_dir, slugify
from ..render import Run, ShotFiles, _encode, _package_files, inspect_shots, render
from ..spec import Finish, RenderJob, Settings, Shot, UserError, check_dollars, parse_frames
from ..store import Store
from . import plan, poster
from .pictures import Picture, Request, check_params, expand, lookup, title_of, to_shots

FINISH = "hf_scene.remote.pictures:finish"
LOOKUP = "hf_scene.remote.pictures:scene_only"
MAX_USD = 1.0
FOLDER = Path("out/images")


@dataclass
class Result:
    """What came out. `images`: one dict for each picture, as in images.json, with its local `path` and its `link`."""

    images: list[dict]
    run: Run
    warnings: list[str] = field(default_factory=list)
    contact: Path | None = None  # all of them on one page, None when there is only one
    price: plan.Price | None = None  # what was said before
    finished: plan.Price | None = None  # of a draft: what the finished pictures would cost
    link: str = ""  # to show them to somebody
    made_of: list[dict] = field(default_factory=list)  # what the scenes wrote down with kit.record, as in made-of.json
    wait_s: float | None = None  # from the call to the files on the disk

    @property
    def files(self) -> list[Path]:
        return [Path(image["path"]) for image in self.images if image.get("path")]

    @property
    def cost_usd(self) -> float | None:
        return (self.run.meta.get("actual") or {}).get("cost_usd")

    @property
    def time_s(self) -> float | None:
        return (self.run.meta.get("actual") or {}).get("time_s")

    def to_dict(self) -> dict:
        actual = self.run.meta.get("actual") or {}
        return {
            "images": self.images,
            "contact": self.contact and str(self.contact),
            "link": self.link,
            "warnings": self.warnings,
            "made_of": self.made_of,
            "status": actual.get("status", "running"),
            "wait_s": self.wait_s,
            "time_s": self.time_s,
            "cost_usd": self.cost_usd,
            "estimate": self.price and self.price.to_dict(),
            "finished": self.finished and self.finished.to_dict(),
            "project": self.run.project,
            "run": self.run.id,
            "files": self.run.url,
        }


def render_images(
    scenes: str | Path | list[str | Path],
    *,
    camera: str | None = None,
    at: str | int | None = None,
    vary: dict[str, list] | list[str] | None = None,
    params: dict | None = None,
    size: str | None = None,
    frames: tuple[int, int] | str | None = None,
    engine: str | None = None,
    samples: int | None = None,
    noise: float | None = None,
    denoiser: str | None = None,
    transparent: bool | str = False,
    format: str = "png",
    color_depth: int | None = None,
    text: str | None = None,
    assets: list[str | Path] | None = None,
    blend: str | Path | None = None,
    scene: str | None = None,
    draft: bool = False,
    max_usd: float = MAX_USD,
    flavor: str | None = None,
    workers: int | None = None,
    out: str | Path | None = None,
    project: str | None = None,
    detach: bool = False,
    command: str = "",
    store: Store | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> Result:
    """Make pictures of one scene or several, and bring them here. The arguments are the options of `hf scene image`.

    `vary`: {"flavour": ["lemon", "lime"]}. `transparent`: True, or "clean" for no shadow. `draft`: small ones, and the price of the
    finished ones. `detach`: come back once the jobs have started, `result.run.wait()` follows them.
    """
    began = time.monotonic()
    if isinstance(vary, dict):
        vary = [f"{key}={json.dumps(list(values))}" for key, values in vary.items()]
    request = Request(
        scenes=[scenes] if isinstance(scenes, (str, Path)) else list(scenes),
        camera=camera,
        at=None if at is None else str(at),
        vary=list(vary or []),
        params=dict(params or {}),
        size=size,
        frames=parse_frames(frames) if isinstance(frames, str) else frames,
        settings=Settings(engine=engine, samples=samples, noise_threshold=noise, denoiser=denoiser, color_depth=color_depth),
        transparent="shadow" if transparent is True else transparent or None,
        format=format,
        text=text,
        assets=list(assets or []),
        base=blend,
        scene=scene,
        draft=draft,
    )  # fmt: skip
    request.validate()
    request.settings.validate()
    check_dollars(max_usd)
    if workers is not None and workers < 1:
        raise UserError(f"--workers {workers}: at least 1, or leave it out.")
    store = store or Store()
    project = slugify(project) if project else project_of(request.scenes[0])
    words, fonts = poster.read(text) if text else (None, {})
    known = open_scenes(request, project, store, on_progress)
    pictures = expand(request, known)
    job, shots = prepare(request, pictures, project, known, store)
    job.command, job.files = command, {f"source/text/{name}": path for name, path in fonts.items()}
    job.finish.params["text"] = words
    seen = plan.records(store, project, {shot.remote["source"] for shot in shots})
    for shot in shots:
        shot.info = shot.info or info_from(seen, shot)
    price = plan.price(job, shots, store, seen, flavor, workers, max_usd=max_usd)
    plan.check(price, max_usd, shots, seen)
    on_progress(("Draft: " if draft else "") + price.text)
    run = render(
        job, store=store, shots=shots, estimate=price.option, max_usd=max_usd, detach=detach, on_progress=on_progress
    )
    result = Result([], run, price=price, link=link_of(run, draft))
    if detach:
        return result
    collect(result, request, pictures, known, flavor, Path(out) if out else folder_for(request))
    result.wait_s = round(time.monotonic() - began, 1)
    return result


def project_of(scene: str | Path) -> str:
    """The film that the scene lies in, so that its costs are all together; else the name of the scene."""
    folder = Path(scene).expanduser().resolve().parent
    film = next((place for place in (folder, folder.parent) if (place / "film.toml").is_file()), None)
    return slugify(film.name) if film else title_of(scene)


def folder_for(request: Request) -> Path:
    """Next to the scene, a draft apart: it never replaces a finished picture."""
    folder = Path(request.scenes[0]).expanduser().parent / FOLDER
    return folder / "draft" if request.draft else folder


def link_of(run: Run, draft: bool) -> str:
    """Always the same address: the last draft, or the folder with the last version of each picture."""
    if draft:
        return run.store.link(f"{run.project}/latest/draft.jpg")
    return run.store.link(f"{run.project}/latest/images", folder=True)


# ---- before


def open_scenes(request: Request, project: str, store: Store, on_progress) -> dict[Path, dict]:
    """{scene: what Blender says of it}, for those where we must know: a `.blend` has its own cameras, size and samples. Once for
    each version of a file, on a CPU, for a tenth of a cent."""
    todo = {}
    for scene in map(Path, request.scenes):
        shot = Shot(source=scene, assets=list(request.assets), base=request.base)
        shot.validate()
        if message := recall_assets(shot, request.assets, project, store):
            on_progress(message)
        request.remembered[scene] = list(shot.assets)
        check_params(scene, request)
        if scene.suffix == ".blend" or request.base or (request.camera or "").strip().lower() == "all":
            todo[scene] = lookup(scene, request)
    if not todo:
        return {}
    job = RenderJob(project=project, shots=list(todo.values()), kind="estimate", slug="look", finish=Finish(LOOKUP))
    job.fleet = [(jobs_api.COORDINATOR_FLAVOR, 1)]
    shots = inspect_shots(job, store)
    if new := [shot for shot in shots if not (shot.info or {}).get("picture")]:
        names = ", ".join(scene.name for scene, shot in zip(todo, shots) if shot in new)
        on_progress(f"opening {names} on a CPU, once, to know its cameras, size and samples (less than a cent)")
        said = look(job, new, store, on_progress)
        for shot in new:
            shot.info = said[shot.remote["name"]]
    return {scene: {**shot.info, **shot.info["picture"]} for scene, shot in zip(todo, shots)}


def look(job: RenderJob, shots: list[ShotFiles], store: Store, on_progress) -> dict[str, dict]:
    """One CPU job, no GPU: opens the scenes. {name: info}. Raises RenderError with what is wrong in them."""
    prices, run_id = jobs_api.prices(store.api), new_run_id(job.slug)
    folder, lead = run_dir(job.project, run_id), jobs_api.COORDINATOR_FLAVOR
    options = {"workers": 0, "max_attempts": 1, "on_request": True, "check_scenes": True, "start_timeout": 600}
    options |= {"allow_cpu": True, "coordinator_flavor": lead, "prices": prices, "max_usd": None}
    described = [shot.remote for shot in shots]
    finish = {"function": LOOKUP, "params": {}}
    remote_job = {"run": run_id, "project": job.project, "shots": described, "finish": finish, "options": options}
    meta = {"run": run_id, "project": job.project, "kind": "estimate", "launched": time.time(), "fleet": [(lead, 1)]}
    meta |= {"procs": {}, "shots": {shot["name"]: shot["key"] for shot in described}, "settings": {}, "command": ""}
    meta |= {"max_usd": None, "estimate": None, "actual": None}
    uploads: dict = {f"{folder}/code/{path}": file for path, file in _package_files().items()}
    for shot in shots:
        uploads |= {f"{shot.folder}/src/{path}": file for path, file in shot.files.items()}
    uploads |= {f"{folder}/run.json": _encode(meta), f"{folder}/job.json": _encode(remote_job | {"publish": ""})}
    with jobs_api.Launch(store.api) as launch:
        launcher = jobs_api.Launcher(launch, store.bucket, job.project, run_id, 1800, 300)
        started = launcher.lead(lead, on_progress)
        store.upload(uploads, last=f"{folder}/job.json")
        run = Run(store, job.project, run_id, meta | {"jobs": [started.id]}, prices)
        run.save()
    run.wait(lambda message: None)
    return {name: shot["info"] for name, shot in run.state()["shots"].items()}


def prepare(
    request: Request, pictures: list[Picture], project: str, known: dict[Path, dict], store: Store
) -> tuple[RenderJob, list[ShotFiles]]:
    """The run, and what the bucket already has of it."""
    shots = to_shots(pictures, request)
    described = [picture.described() for picture in pictures]
    if request.draft:  # too small to print
        described = [{key: value for key, value in one.items() if key != "dpi"} for one in described]
    job = RenderJob(
        project=project,
        shots=shots,
        settings=replace(request.settings, color_depth=None) if request.draft else request.settings,
        kind="draft" if request.draft else "image",
        publish="draft" if request.draft else "images",
        slug="draft" if request.draft else title_of(request.scenes[0]),
        finish=Finish(FINISH, {"pictures": described, "format": "jpg" if request.draft else request.format}),
    )
    if request.draft and request.transparent:
        job.finish.params["format"] = "webp"
    job.validate()
    found = inspect_shots(job, store)
    job.finish.params["subjects"] = {shot.remote["name"]: plan.subject(shot.remote) for shot in found}
    for picture, shot in zip(pictures, found):
        said = known.get(picture.source)
        if said and not shot.info:  # its scene was opened: no need to do it again before the GPUs start
            shot.info = info_for(said, shot)
    return job, found


def info_for(said: dict, shot: ShotFiles) -> dict:
    """What Blender would say of a picture, from what it said of its scene."""
    look = plan.look_of(ShotFiles(shot.remote, "", {}, {}, set(), {"picture": said["picture"]}, None), [])
    engine = {"cycles": "CYCLES", "eevee": "BLENDER_EEVEE"}[look.engine]
    camera = shot.remote["camera"] or said["camera"]
    changed = {"width": look.width, "height": look.height, "samples": look.samples, "engine": engine, "camera": camera}
    return {**{key: value for key, value in said.items() if key in ("frames", "fps", "blender", "own_range", "picture")},
            **changed, "percentage": 100, "warnings": said["warnings"]}  # fmt: skip


def info_from(seen: list[dict], shot: ShotFiles) -> dict | None:
    """What Blender would say of a script that it opened before with the same values and camera, for a draft: no need to check it
    again before the GPUs start. Another variant can fail, and is checked."""
    camera, params = shot.remote["camera"], shot.remote["params"]
    rows = [row for row in seen if row["subject"] == plan.subject(shot.remote) and row.get("params") == params]
    if not (rows := [row for row in rows if camera in (None, row["camera"])]):
        return None
    look, [frame] = plan.look_of(shot, seen), shot.remote["only"]
    engine = {"cycles": "CYCLES", "eevee": "BLENDER_EEVEE"}[look.engine]
    size = {"width": look.width, "height": look.height, "samples": look.samples, "engine": engine}
    return {**size, "frames": [frame, frame], "camera": shot.remote["camera"] or rows[0]["camera"], "warnings": []}


# ---- after


def collect(
    result: Result, request: Request, pictures: list[Picture], known: dict, flavor: str | None, out: Path
) -> None:
    """Bring the files here, and for a draft say what the finished pictures cost."""
    run, store = result.run, result.run.store
    made = run.meta["actual"]["result"]
    files = {f"{run.folder}/out/{row['file']}": out / row["file"] for row in made["images"]}
    if len(made["images"]) > 1:
        result.contact = out / "contact.jpg"
        files[f"{run.folder}/out/contact.jpg"] = result.contact
    store.fetch(files)
    kind = "draft" if request.draft else "images"
    for row in made["images"]:
        address = f"{run.folder}/out/{row['file']}" if request.draft else f"{run.project}/latest/{kind}/{row['file']}"
        result.images.append({**row, "path": str(out / row["file"]), "link": store.link(address)})
    if found := made.get("made_of"):
        result.made_of = found
        made_of.keep(out / made_of.FILE, found)
    replaced = keep_record(out / "images.json", made["images"], run.id)
    result.warnings = made.get("warnings", []) + ([] if request.draft else replaced)
    if request.draft:
        result.finished = price_of_finished(request, pictures, known, run, flavor)


def keep_record(path: Path, rows: list[dict], run: str) -> list[str]:
    """images.json next to the pictures: how each one was made. Those of earlier runs stay. Returns what replaced another picture:
    --params is not in a name."""
    try:
        before = {row["file"]: row for row in json.loads(path.read_text())["images"]}
    except (OSError, ValueError, KeyError, TypeError):
        before = {}
    replaced: dict[str, list[str]] = {}  # by what they had
    for row in rows:
        if row["file"] in before and (old := before[row["file"]].get("params")) != row["params"]:
            replaced.setdefault(json.dumps(old), []).append(row["file"])
    before |= {row["file"]: {**row, "run": row.get("run", run)} for row in rows}
    path.write_text(json.dumps({"images": list(before.values())}, indent=1))
    said = "{} replaced what was made with {}. To keep both, name what changes: --vary NAME=A,B"
    return [said.format(", ".join(files), old) for old, files in replaced.items()]


def price_of_finished(
    request: Request, pictures: list[Picture], known: dict, run: Run, flavor: str | None
) -> plan.Price | None:
    """The same command without --draft, from the times of this draft."""
    request.draft = False
    try:
        job, shots = prepare(request, pictures, run.project, known, run.store)
        rows = [row for row in run.meta["actual"]["result"]["images"] if row.get("seconds")]
        return plan.price(job, shots, run.store, rows, flavor, None, later=True)
    except UserError:
        return None
    finally:
        request.draft = True
