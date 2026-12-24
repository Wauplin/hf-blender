"""`--assets` is given once per scene: the project keeps it, and the next commands use it again.

Paths are kept relative to the scene file, one small file per scene in the bucket. The API (`Shot.assets`) stays explicit.
"""

import os
from pathlib import Path

from .layout import assets_path
from .spec import Shot, UserError
from .store import Store

FORGET = ["none"]  # --assets none


def recall_assets(shot: Shot, given: list[str], project: str, store: Store) -> str | None:
    """Set `shot.assets`: what was given, which is remembered, else what was given the last time. Returns what to say."""
    path = assets_path(project, shot.source.name)
    known = (store.read_json(path) or {}).get("assets", [])
    root = shot.source.resolve().parent
    if given:
        shot.assets = [] if given == FORGET else given
        shot.files()  # raises when one is missing: remember only what exists
        kept = [Path(os.path.relpath(Path(asset).expanduser().resolve(), root)).as_posix() for asset in shot.assets]
        if kept != known:
            store.write_json(path, {"assets": kept})
        return None
    if not known:
        return None
    shot.assets = [root / asset for asset in known]
    if missing := [asset for asset, local in zip(known, shot.assets) if not local.exists()]:
        raise UserError(
            f"{shot.source.name} was last used with --assets {' '.join(known)}, but {', '.join(missing)} is not there. "
            "Give --assets again, or --assets none."
        )
    return f"{shot.source.name}: same --assets as last time: {' '.join(known)} (--assets none to drop them)"
