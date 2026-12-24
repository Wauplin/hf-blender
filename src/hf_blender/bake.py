"""Run a simulation once, on a CPU job, and bring its result home. See docs/simulation.md.

    result = bake(Shot("cloth_sim.py", frames=(1, 600)), "my-project")   # runs bake(ctx), which writes in ctx.out
    Shot("cloth.py", assets=[result.out])                                 # build(ctx) reads them from ctx.root

A worker renders any frame at any time, so it cannot simulate: it needs the result. The result is an ordinary asset,
hence part of the hash of the shot: same bake = same frames. Bakes are content-addressed as well: changing a material
in the scene never simulates again, changing the simulation always renders again.
"""

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from huggingface_hub import Volume

from . import jobs as jobs_api
from .layout import PROJECT_MOUNT, bake_dir, slugify
from .render import PROGRESS_SECONDS, RenderError, _package_files
from .spec import Settings, Shot, UserError, parse_duration
from .store import Store


@dataclass
class Bake:
    out: str  # local folder
    files: dict[str, int]  # {local path: bytes}
    url: str
    key: str
    reused: bool
    time_s: float  # of the job, from launch to end. The first time, not this one, when reused
    cost_usd: float
    log: list[str]  # what bake() printed

    def to_dict(self) -> dict:
        return asdict(self)


def bake(
    shot: Shot,
    project: str,
    *,
    out: str | Path | None = None,
    settings: Settings | None = None,
    flavor: str = "cpu-upgrade",
    timeout: str | float = "1h",
    force: bool = False,
    store: Store | None = None,
    on_progress: Callable[[str], None] = lambda message: None,
) -> Bake:
    """Blocks until the simulation is there. Raises RenderError with the traceback when `bake(ctx)` fails."""
    shot.validate()
    if shot.is_python and "def bake(" not in shot.source.read_text():
        raise UserError(f"{shot.source} has no bake(ctx). It writes files in ctx.out: see docs/simulation.md.")
    out = Path(out) if out else shot.source.parent / "bakes" / shot.name
    store = store or Store()
    remote = shot.remote(settings or Settings())
    project = slugify(project)
    folder = bake_dir(project, remote["key"])
    meta = None if force else store.read_json(f"{folder}/bake.json")
    reused = bool(meta and meta["ok"])
    if not reused:
        meta = _run(shot, remote, project, folder, store, flavor, timeout, on_progress)
    if out.exists():
        # only what an earlier bake wrote: --out may be a folder with other things in it
        for name in _written_before(out):
            (out / name).unlink(missing_ok=True)
    store.download(f"{folder}/out", out)
    (out / ".bake.json").write_text(json.dumps({"key": remote["key"], "files": list(meta["files"])}))
    return Bake(
        out=str(out),
        files={str(out / name): size for name, size in meta["files"].items()},
        url=store.url(folder),
        key=remote["key"],
        reused=reused,
        time_s=meta["time_s"],
        cost_usd=meta["cost_usd"],
        log=meta["log"],
    )


def _written_before(out: Path) -> list[str]:
    try:
        return json.loads((out / ".bake.json").read_text())["files"]
    except (OSError, ValueError, KeyError):
        return []


def _last_line(store: Store, job_id: str) -> str | None:
    """The latest line of the log of a job. kit.bake prints its pace there."""
    try:
        lines = [line.strip() for line in store.api.fetch_job_logs(job_id=job_id, tail=5)]
    except Exception:  # progress is nice to have, the bake goes on
        return None
    return next((line for line in reversed(lines) if line), None)


def _run(shot, remote, project, folder, store, flavor, timeout, on_progress) -> dict:
    launched = time.time()
    uploads: dict = {f"{folder}/src/{path}": file for path, file in shot.files().items()}
    uploads |= {f"{folder}/code/{path}": file for path, file in _package_files().items()}
    uploads[f"{folder}/shot.json"] = json.dumps(remote).encode()
    uploads[f"{folder}/bake.json"] = json.dumps({"ok": False, "error": None}).encode()
    store.upload(uploads)
    here = f"{PROJECT_MOUNT}/bakes/{remote['key']}"
    blender = "exec blender -b -t ${CPU_CORES:-0} --factory-startup --enable-autoexec -noaudio --python-use-system-env"
    with jobs_api.Launch(store.api) as launch:
        job = launch.start(
            store.api.run_job,
            image=jobs_api.IMAGE,
            command=["bash", "-c", f"{blender} --python {here}/code/hf_blender/remote/bake_host.py -- {here}"],
            env={"PYTHONPATH": f"{here}/code", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"},
            flavor=flavor,
            timeout=round(parse_duration(timeout)),
            labels={
                **jobs_api.LABEL,
                "project": project,
                "run": f"bake-{remote['key']}",
                "role": "bake",
                **jobs_api.extra_labels(),
            },
            volumes=[Volume(type="bucket", source=store.bucket, path=project, mount_path=PROJECT_MOUNT)],
        )
        on_progress(f"baking {remote['key']} on {flavor}: {job.url}")
        shown, line = time.monotonic(), None
        while jobs_api.is_active(now := store.api.inspect_job(job_id=job.id)):
            time.sleep(2)
            if time.monotonic() - shown > PROGRESS_SECONDS and now.status.stage == "RUNNING":
                before, line = line, _last_line(store, job.id)
                if line and line != before:
                    on_progress(f"| {line}")
                shown = time.monotonic()
    meta = store.read_json(f"{folder}/bake.json") or {}
    if not meta.get("ok"):
        reason = meta.get("error")
        if not reason:
            tail = "\n".join(store.api.fetch_job_logs(job_id=job.id, tail=20))
            reason = f"The job ended as {now.status.stage} ({now.status.message or 'no message'}).\n{tail}"
        raise RenderError(f"{shot.source.name} cannot be baked:\n{reason}\nFiles: {store.url(folder)}", None)
    cost = jobs_api.cost(now, jobs_api.prices(store.api))
    meta |= {"time_s": round(time.time() - launched, 1), "cost_usd": round(cost, 5), "flavor": flavor, "job": job.id}
    store.write_json(f"{folder}/bake.json", meta)
    return meta
