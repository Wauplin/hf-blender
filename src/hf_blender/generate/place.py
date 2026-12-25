"""Where a project is: its folder here, and its name in the bucket."""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from ..layout import slugify
from ..spec import UserError
from ..store import Store


@dataclass
class Place:
    project: str
    here: Path  # holds assets/ and audio/ on this computer
    store: Store

    def folder(self, kind: str, name: str) -> str:
        """In the bucket."""
        return f"{self.project}/{FOLDERS[kind]}/{name}"

    def local(self, kind: str, name: str) -> Path:
        return self.here / FOLDERS[kind] / name


FOLDERS = {"asset": "assets", "song": "audio"}
RECORDS = {"asset": "asset.json", "song": "song.json"}


def find(project: str | None, store: Store | None = None) -> Place:
    """`--project film` is the folder `film` when it is here. Without it, the folder where we are: a film has one."""
    here = Path(project).expanduser() if project and Path(project).expanduser().is_dir() else Path()
    here = here.resolve()
    named = project and here.name != Path(project).name
    name = slugify(project if named else here.name)
    return Place(name, here, store or Store())


def check_name(name: str) -> str:
    """The name of an asset is a name of file, of variable and of folder."""
    slug = slugify(plain(name))
    if not re.match(r"[a-z]", slug):
        raise UserError(f"--name {name}: start with a letter, like --name lamp.")
    return slug


def plain(text: str) -> str:
    """Été -> Ete: an accent must not cost a letter."""
    return "".join(letter for letter in unicodedata.normalize("NFKD", text) if not unicodedata.combining(letter))


SMALL = {"a", "an", "the", "of", "with", "and", "in", "on", "at", "for", "its", "his", "her", "small", "big", "little", "large", "old", "new"}


def name_from(what: str) -> str:
    """`desk lamp.jpg` -> desk-lamp, "a red toy robot with big eyes" -> toy-robot."""
    path = Path(what := plain(what))
    if re.fullmatch(r"\.[a-zA-Z]\w{1,4}", path.suffix):  # not the full stop of a sentence
        return check_name(re.sub(r"^[^a-zA-Z]+", "", path.stem) or "asset")
    words = [word for word in re.findall(r"[a-z]+", re.split(r"[^a-z\s-]|\b(?:with|holding|wearing|standing|sitting|lying|made|on|in|of|for)\b", what.lower())[0]) if word not in SMALL]
    return check_name("-".join(words[-2:]) or "asset")
