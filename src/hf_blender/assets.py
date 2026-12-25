"""`--assets` is given once per scene: the project keeps it, and the next commands use it again.

Paths are kept relative to the scene file, one small file per scene in the bucket. The API (`Shot.assets`) stays explicit.
"""

import ast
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
        if shot.assets:
            check_helpers(shot)
        kept = [Path(os.path.relpath(Path(asset).expanduser().resolve(), root)).as_posix() for asset in shot.assets]
        if kept != known:
            store.write_json(path, {"assets": kept})
        return None
    if not known:
        check_helpers(shot)
        return None
    shot.assets = [root / asset for asset in known]
    if missing := [asset for asset, local in zip(known, shot.assets) if not local.exists()]:
        raise UserError(
            f"{shot.source.name} was last used with --assets {' '.join(known)}, but {', '.join(missing)} is not there. "
            "Give --assets again, or --assets none."
        )
    check_helpers(shot)
    return f"{shot.source.name}: same --assets as last time: {' '.join(known)} (--assets none to drop them)"


def check_helpers(shot: Shot) -> None:
    """A script that imports a file next to it, without --assets: said here, for free, and not by a job."""
    if not shot.is_python:
        return
    sent, root, wanted = shot.files(), shot.source.resolve().parent, {}
    for path in sent.values():
        if path.suffix == ".py":
            wanted |= dict.fromkeys(_imports(path))
    folders = {path.partition("/")[0] for path in sent}
    here = [name for module in sorted(wanted) for name in (f"{module}.py", module) if (root / name).exists()]
    if forgotten := [name for name in here if name not in folders]:
        names = " ".join(str(shot.source.parent / name) for name in forgotten)  # from where one types
        raise UserError(
            f"{shot.source.name} imports {', '.join(forgotten)}, next to it, which the jobs do not have: "
            f"add --assets {names}"
        )


def _imports(path: Path) -> list[str]:
    """Names of the top modules that a file imports."""
    try:
        nodes = list(ast.walk(ast.parse(path.read_bytes())))
    except (SyntaxError, ValueError):
        return []
    found = [alias.name for node in nodes if isinstance(node, ast.Import) for alias in node.names]
    found += [node.module for node in nodes if isinstance(node, ast.ImportFrom) and node.module and not node.level]
    return [name.partition(".")[0] for name in found]
