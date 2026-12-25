"""Where everything lives in the bucket. Pure functions, no network.

    <project>/PROJECT.md
    <project>/assets/<scene file>.json   what --assets was, see assets.py
    <project>/shots/<shot>-<hash8>/   src/  frames/0001.png  shot.json  probe.json
    <project>/bakes/<name>-<hash8>/   src/  out/  bake.json  log.txt
    <project>/runs/<run>/             run.json  job.json  state.json  code/  source/  out/  logs/

`run.json` is written by the launcher (settings, plan, job ids, actual cost), `job.json` is what the jobs execute,
`state.json` is the live progress written by the coordinator.
"""

import os
import re
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BUCKET_NAME = "blender-projects"
STUDIO = "https://wauplin-hf-blender-studio.static.hf.space"  # the page of studio/, where people see their projects
PROJECT_MOUNT = "/project"  # the project folder of the bucket, as seen by the jobs
RUN_MOUNT = "/run-folder"  # the folder of the run, mounted a second time by the coordinator, see Launcher._start


def slugify(text: str, max_length: int = 40) -> str:
    """`My Scene_v2.blend` -> `my-scene-v2-blend`. Safe for paths, job labels and network groups."""
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:max_length].strip("-")
    return slug or "untitled"


def project_name(text: str) -> str:
    """The project that somebody types: its name, or its folder. `.` is the folder where we are, as for the film commands."""
    folder = "/" in text or text in (".", "..")
    return slugify(Path(text).expanduser().resolve().name if folder else text)


def new_run_id(slug: str, now: datetime | None = None) -> str:
    """`20270131-0915-first-try-4f2a`: sortable, readable, and unique when several runs start in the same minute."""
    now = now or datetime.now(timezone.utc)
    return f"{now:%Y%m%d-%H%M}-{slugify(slug, 30)}-{os.urandom(2).hex()}"


def studio_url(bucket: str, project: str = "") -> str:
    return f"{STUDIO}/#/{bucket}" + (f"/{project}" if project else "")


def shot_dir(project: str, key: str) -> str:
    return f"{project}/shots/{key}"


def assets_path(project: str, scene: str) -> str:
    return f"{project}/assets/{slugify(scene)}.json"


def bake_dir(project: str, key: str) -> str:
    return f"{project}/bakes/{key}"


def run_dir(project: str, run: str) -> str:
    return f"{project}/runs/{run}"


def frame_name(frame: int, extension: str = "png") -> str:
    return f"{frame:04d}.{extension}"


def parse_frame_name(path: str) -> int | None:
    """Frame number of `.../frames/0012.png`, None for anything else."""
    match = re.fullmatch(r"(-?\d{4,})\.(png|jpg|exr)", path.rsplit("/", 1)[-1])
    return int(match.group(1)) if match else None
