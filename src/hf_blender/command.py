"""Jobs that render nothing themselves: `hf blender run`, somebody's own command, and `hf blender assemble`, a video from
frames that were made elsewhere. Both are runs like the others: `status`, `stop`, `costs` and the studio know them."""

import math
import re
import time
from collections.abc import Callable
from pathlib import Path

from huggingface_hub import Volume

from . import jobs as jobs_api
from .hardware import check_flavors
from .layout import PROJECT_MOUNT, new_run_id, run_dir, slugify
from .projects import update_project_page
from .remote.finish import PICTURES
from .render import Run, _encode, _package_files
from .spec import UserError, check_dollars
from .store import Store

BUCKET_URL = re.compile(r"hf://buckets/([^/]+/[^/]+)/(.+?)/?")


def run_command(
    project: str,
    command: list[str],
    *,
    flavor: str,
    timeout: float,
    workers: int = 1,
    files: list[str] = (),
    env: dict[str, str] | None = None,
    image: str | None = None,
    max_usd: float | None = None,
    typed: str = "",
    store: Store | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> Run:
    """Start `command` in `workers` jobs with the project folder at /project. Returns at once: `run.wait()` follows it.

    Each job starts in the folder of `files`, else in /project, and has WORKER (0, 1...), WORKERS, PROJECT_DIR and OUT (a folder
    of this run that is kept). `timeout`: seconds, for each job.
    """
    if not command:
        raise UserError(
            "Give the command after --, for example: hf blender run my-film --flavor t4-small -- blender --version"
        )
    check_dollars(max_usd)
    if not 1 <= workers <= 99:
        raise UserError(f"--workers must be from 1 to 99, not {workers}.")
    store, project = store or Store(), slugify(project)
    prices = jobs_api.prices(store.api)
    check_flavors([flavor], prices)
    most = workers * prices[flavor] * (math.ceil(timeout / 60) + 1)
    if max_usd is not None and most > max_usd:
        raise UserError(
            f"Not launched: {workers} x {flavor} until the timeout may cost ${most:.2f}, above --max-usd {max_usd:.2f}. "
            "Use a shorter --timeout, or fewer --workers."
        )
    run_id = new_run_id(Path(command[0]).name)
    folder = f"{PROJECT_MOUNT}/runs/{run_id}"
    sent = {f"{run_dir(project, run_id)}/source/{path}": file for path, file in _sent(files).items()}
    meta = _meta(run_id, project, "run", [(flavor, workers)], typed)
    store.upload({**sent, f"{run_dir(project, run_id)}/run.json": _encode(meta)})
    here = f"{folder}/source" if sent else PROJECT_MOUNT
    shell = ["bash", "-c", f'mkdir -p "$OUT" && cd {here} && exec "$@"', "run", *command]
    with jobs_api.Launch(store.api) as launch:
        started = [
            launch.start(
                store.api.run_job,
                project=project,
                labels={"run": run_id, "role": "run"},
                image=image or jobs_api.IMAGE,
                command=shell,
                env={"PYTHONUNBUFFERED": "1", **(env or {}), "WORKER": str(number), "WORKERS": str(workers)}
                | {"PROJECT_DIR": PROJECT_MOUNT, "OUT": f"{folder}/out"},
                flavor=flavor,
                timeout=round(timeout),
                volumes=[Volume(type="bucket", source=store.bucket, path=project, mount_path=PROJECT_MOUNT)],
            )
            for number in range(workers)
        ]
        run = Run(store, project, run_id, meta | {"jobs": [job.id for job in started]}, prices)
        run.save()
    on_progress(
        f"run {run_id}: {workers} x {flavor}, at most ${most:.3f} if it lasts until its timeout: {started[0].url}"
    )
    return run


def _sent(files: list[str]) -> dict[str, Path]:
    """{path next to the command: local file}."""
    found = {}
    for name in files:
        path = Path(name).expanduser()
        if not path.exists():
            raise UserError(f"{name} does not exist.")
        inside = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        for file in inside:
            parts = file.relative_to(path.parent).parts
            if "__pycache__" not in parts and not any(part.startswith(".") for part in parts[1:]):
                found["/".join(parts)] = file
    return found


def assemble(
    project: str,
    frames: list[str],
    *,
    fps: float,
    audio: str | None = None,
    flavor: str = jobs_api.COORDINATOR_FLAVOR,
    crf: int = 16,
    timeout: float = 3600,
    typed: str = "",
    store: Store | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> Run:
    """A video from pictures, in one CPU job: `frames` are folders of PNG or JPG, here or in a bucket (hf://buckets/...), one after
    the other. Returns once the job started."""
    if not 1 <= fps <= 240:
        raise UserError(f"--fps must be from 1 to 240, not {fps:g}.")
    store, project = store or Store(), slugify(project)
    prices = jobs_api.prices(store.api)
    check_flavors([flavor], prices)
    run_id = new_run_id("assemble")
    folder = run_dir(project, run_id)
    uploads: dict = {f"{folder}/code/{path}": file for path, file in _package_files().items()}
    volumes, places, shots = [], [], {}
    for number, name in enumerate(frames):
        if found := BUCKET_URL.fullmatch(name):
            bucket, path = found.groups()
            if not any(file.lower().endswith(PICTURES) for file in Store(store.api, bucket).files(f"{path}/")):
                raise UserError(f"{name}: no PNG or JPG in this folder.")
            place = f"{_mounted(bucket, volumes)}/{path}"
            if shot := re.fullmatch(rf"{project}/shots/([^/]+-[0-9a-f]{{8}})/frames", path):
                shots[f"part-{number + 1}"] = shot[1]  # a cleanup then knows that this film uses them
        else:
            pictures = [p for p in sorted(Path(name).expanduser().glob("*")) if p.suffix.lower() in PICTURES]
            if not pictures:
                raise UserError(f"{name}: no PNG or JPG in this folder.")
            place = f"frames/{number}"
            uploads |= {f"{folder}/{place}/{picture.name}": picture for picture in pictures}
        places.append(place)
    params = {"frames": places, "source": ", ".join(frames), "fps": fps, "crf": crf}
    if audio:
        params["audio"] = _audio(audio, uploads, volumes, folder)
    options = {"workers": 0, "max_attempts": 1, "on_request": False, "check_scenes": False, "start_timeout": 60}
    options |= {"allow_cpu": True, "coordinator_flavor": flavor, "prices": prices, "max_usd": None}
    finish = {"function": "hf_blender.remote.finish:assemble", "params": params}
    job = {"run": run_id, "project": project, "shots": [], "finish": finish, "options": options, "publish": "film"}
    meta = _meta(run_id, project, "assemble", [(flavor, 1)], typed) | {"shots": shots, "settings": {"fps": fps}}
    store.upload({**uploads, f"{folder}/job.json": _encode(job), f"{folder}/run.json": _encode(meta)})
    with jobs_api.Launch(store.api) as launch:
        launcher = jobs_api.Launcher(launch, store.bucket, project, run_id, timeout, 300)
        started = launcher.coordinator(flavor, volumes)
        run = Run(store, project, run_id, meta | {"jobs": [started.id]}, prices)
        run.save()
    on_progress(f"run {run_id}: assembling on {flavor}")
    return run


def _mounted(bucket: str, volumes: list) -> str:
    """Where the job sees a bucket: one mount for all of its folders, a job may have 20 mounts at most."""
    for volume in volumes:
        if volume.source == bucket:
            return volume.mount_path
    volumes.append(Volume(type="bucket", source=bucket, mount_path=f"/bucket-{len(volumes)}", read_only=True))
    return volumes[-1].mount_path


def _audio(audio: str, uploads: dict, volumes: list, folder: str) -> str:
    """Where the job finds a sound file that is here or in a bucket."""
    if found := BUCKET_URL.fullmatch(audio):
        bucket, path = found.groups()
        return f"{_mounted(bucket, volumes)}/{path}"
    path = Path(audio).expanduser()
    if not path.is_file():
        raise UserError(f"--audio {audio} does not exist.")
    uploads[f"{folder}/source/{path.name}"] = path
    return f"source/{path.name}"


def _meta(run: str, project: str, kind: str, fleet: list, typed: str) -> dict:
    meta = {"run": run, "project": project, "kind": kind, "launched": time.time(), "fleet": fleet, "procs": {}}
    return meta | {"shots": {}, "settings": {}, "command": typed, "max_usd": None, "estimate": None, "actual": None}


def push(project: str, files: dict[str, Path], store: Store) -> str:
    """The film folder, or any files, in <project>/source/. No job. Returns the address."""
    store.upload({f"{project}/source/{path}": file for path, file in files.items()})
    update_project_page(store, project)
    return store.url(f"{project}/source")
