"""Which recipe a name stands for: `recipes/presets.toml`, or somebody's own recipe or Space.

    find("asset", "best")                 one of ours
    find("asset", "my_recipe.py")         a recipe of yours, on a Job: see docs/assets.md, "Another model"
    find("asset", "someone/their-space")  a Space made from a recipe
"""

import os
import re
import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from ..spec import PACKAGE, UserError, python_tree

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

RECIPES = PACKAGE / "recipes"
OWN = "own"  # the folder of somebody's own recipe, in the code that a Job gets


@dataclass(frozen=True)
class Preset:
    kind: str  # asset or song
    name: str
    about: str = ""
    recipe: str = ""  # folder of recipes/. Empty: only a Space knows how
    own: Path | None = None  # the recipe.py of somebody
    settings: dict = field(default_factory=dict)
    space: str | None = None  # owner/name
    flavors: tuple[str, ...] = ()
    load: float = 120  # seconds, see presets.toml
    each: float = 60
    sentence: float = 0
    models: tuple[str, ...] = ()
    measured: bool = True

    def seconds(self, amount: float, sentence: bool = False) -> float:
        """From the creation of the Job to the files. `amount`: assets, or minutes of song."""
        return self.load + self.each * amount + (self.sentence if sentence else 0)

    def requirements(self) -> str:
        """What a Job installs for somebody's own recipe: the dependencies of its header (PEP 723)."""
        return "\n".join([*header(self.own).get("dependencies", []), "numpy", "huggingface_hub", "hf_xet"]) + "\n"


@cache
def table() -> dict:
    return tomllib.loads((RECIPES / "presets.toml").read_text())


def names(kind: str) -> list[str]:
    return list(table()[kind])


def find(kind: str, name: str | None = None) -> Preset:
    name = name or names(kind)[0]
    if name in table()[kind]:
        return ours(kind, name)
    if name.endswith(".py"):
        return own_recipe(kind, Path(name).expanduser())
    if re.fullmatch(r"[\w.-]+/[\w.-]+", name):
        return Preset(kind, name, "a Space of the Hub", space=name, measured=False)
    known = ", ".join(names(kind))
    raise UserError(f"--preset {name}: use one of {known}, a recipe FILE.py of yours, or a Space owner/name.")


def ours(kind: str, name: str) -> Preset:
    row = dict(table()[kind][name])
    owner = os.environ.get("HF_BLENDER_SPACE_OWNER") or "Wauplin"
    row["space"] = f"{owner}/{row['space']}" if row.get("space") else None
    row |= {"flavors": tuple(row["flavors"]), "models": tuple(row["models"]), "about": row.pop("for")}
    return Preset(kind, name, **row)


def own_recipe(kind: str, path: Path) -> Preset:
    if not path.is_file():
        raise UserError(f"--preset {path} does not exist.")
    code = path.read_text()
    missing = [name for name in ("CARD", "load", "prepare", "gpu_seconds", "generate", "finish") if not defines(path, name)]
    if missing:
        raise UserError(f"{path}: a recipe defines CARD, load, prepare, gpu_seconds, generate and finish. Missing: {', '.join(missing)}.")
    said = re.search(r"^# flavor = \"?([\w-]+)", code, re.M)
    flavors = (said[1],) if said else ("rtx-pro-6000",)
    return Preset(kind, path.stem, "your own recipe", recipe=OWN, own=path, flavors=flavors, measured=False)


def defines(path: Path, name: str) -> bool:
    for node in python_tree(path).body:
        targets = getattr(node, "targets", [node])
        if any(getattr(target, "id", getattr(target, "name", None)) == name for target in targets):
            return True
    return False


def header(path: Path) -> dict:
    """The `# /// script` block of a Python file."""
    found = re.search(r"^# /// script\n(.*?)^# ///$", path.read_text(), re.M | re.S)
    lines = (line[2:] if line.startswith("# ") else line[1:] for line in (found[1] if found else "").splitlines())
    try:
        return tomllib.loads("\n".join(lines))
    except tomllib.TOMLDecodeError as error:
        raise UserError(f"{path}: its header is not valid: {error}") from None
