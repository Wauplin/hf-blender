"""`--assets` is given once per scene: the project keeps it, and the next commands use it again.

Paths are kept relative to the scene file, one small file per scene in the bucket. The API (`Shot.assets`) stays explicit.
"""

import ast
import os
import re
import shlex
import sys
from pathlib import Path

from .layout import assets_path
from .spec import Shot, UserError
from .store import Store

FORGET = ["none"]  # --assets none


def recall_assets(shot: Shot, given: list[str], project: str, store: Store) -> str | None:
    """Set `shot.assets`: what was given, which is remembered, else what was given the last time. Returns what to say.
    The assets that `hf blender asset` made come by themselves, see made_assets."""
    message = remembered(shot, given, project, store)
    if shot.is_python:
        code = "\n".join(path.read_text(errors="replace") for path in shot.files().values() if path.suffix == ".py")
        sent = set(shot.files().values())
        shot.assets = [*shot.assets, *(path for path in made_assets(shot.source.resolve().parent, code) if path not in sent)]
    return message


def remembered(shot: Shot, given: list[str], project: str, store: Store) -> str | None:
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


def made_assets(root: Path, code: str) -> list[Path]:
    """The assets of `hf blender asset` that a script asks for: `ctx.asset("lamp")` is assets/lamp/lamp.glb, next to it."""
    found = []
    for name in dict.fromkeys(re.findall(r"\.asset\(\s*[\"']([\w-]+)[\"']", code)):
        path = root / "assets" / name / f"{name}.glb"
        if path.is_file():
            found.append(path)
        elif not (root / "assets" / name).exists() and not (root / name).exists():
            raise UserError(f'ctx.asset("{name}"): there is no {path}. Make it: hf blender asset make photo.jpg --name {name}')
    return found


def check_helpers(shot: Shot) -> None:
    """A script that imports a file next to it, without --assets: said here, for free, and not by a job."""
    if not shot.is_python:
        return
    sent, root = shot.files(), shot.source.resolve().parent
    folders = {path.partition("/")[0] for path in sent}
    waiting, forgotten = [path for path in sent.values() if path.suffix == ".py"], []
    while waiting:  # a helper may import another one: name them all at once
        for module in sorted(set(_imports(waiting.pop()))):
            for name in (f"{module}.py", module):
                if name not in (*folders, *forgotten) and (code := _code(root / name)):
                    forgotten.append(name)
                    waiting += code
    if forgotten:
        # all of them, from where one types: --assets replaces what was given before
        names = shlex.join([*map(str, shot.assets), *(str(shot.source.parent / name) for name in sorted(forgotten))])
        raise UserError(
            f"{shot.source.name} imports {', '.join(sorted(forgotten))}, next to it, which the jobs do not have: "
            f"use --assets {names}"
        )


def _code(path: Path) -> list[Path]:
    """The Python files of a module. None in a folder that only has the name of one, like `numpy/` with arrays."""
    return [path] if path.is_file() else sorted(path.rglob("*.py"))


def _imports(path: Path) -> list[str]:
    """Names of the top modules that a file needs. Not those of Python itself, nor those it can do without (`try: import x`)."""
    try:
        tree = ast.parse(path.read_bytes())
    except (SyntaxError, ValueError):
        return []
    tries = [node for node in ast.walk(tree) if isinstance(node, ast.Try) and any(map(_forgives, node.handlers))]
    optional = {id(node) for one in tries for line in one.body for node in ast.walk(line)}
    nodes = [node for node in ast.walk(tree) if id(node) not in optional]
    found = [alias.name for node in nodes if isinstance(node, ast.Import) for alias in node.names]
    found += [node.module for node in nodes if isinstance(node, ast.ImportFrom) and node.module and not node.level]
    return [name for name in (name.partition(".")[0] for name in found) if name not in sys.stdlib_module_names]


def _forgives(handler: ast.ExceptHandler) -> bool:
    """Whether the script goes on without a module that is not there."""
    names = (
        {node.id for node in ast.walk(handler.type) if isinstance(node, ast.Name)} if handler.type else {"Exception"}
    )
    return bool(names & {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"})
