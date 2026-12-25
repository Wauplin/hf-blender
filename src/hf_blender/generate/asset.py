"""A photo or a sentence -> a 3D asset in the project: assets/<name>/<name>.glb, with a preview and a record of how it was made."""

import json
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..projects import update_project_page
from ..spec import UserError
from . import place as places
from . import presets, takes, work
from .place import Place

PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp", ".tif", ".tiff")
GLASS = "glass bottle vase crystal window lens water transparent jar aquarium bulb".split()


@dataclass
class Asset:
    """What `make` gives back for each object."""

    place: Place
    kind: str
    name: str
    record: dict
    takes: list[int] = field(default_factory=list)  # made now
    failed: dict[int, str] = field(default_factory=dict)

    @property
    def folder(self) -> Path:
        return self.place.local(self.kind, self.name)

    @property
    def chosen(self) -> dict:
        return next(row for row in self.record["takes"] if row["take"] == self.record["take"])

    def link(self, file: str) -> str:
        """For people, in a browser."""
        return self.place.store.link(f"{self.place.folder(self.kind, self.name)}/{file}")

    def to_dict(self) -> dict:
        """The chosen take in full, a line for each of the others: asset.json or song.json has everything."""
        files = sorted(str(shown(path)) for path in self.folder.iterdir())
        rows = [{"take": row["take"], "warnings": row["facts"].get("warnings", [])} for row in self.record["takes"]]
        return {**self.record, "chosen": self.chosen, "takes": rows, "project": self.place.project, "files": files, "made_now": self.takes, "failed": self.failed}


def shown(path: Path) -> Path:
    """From where one types, when it is below."""
    return path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path


def make(
    sources: list[str],
    *,
    name: str | None = None,
    count: int = 1,
    preset: str | None = None,
    settings: dict | None = None,
    on: str = "auto",
    max_usd: float = 1.0,
    project: str | None = None,
    typed: str = "",
    place: Place | None = None,
    say: Callable[[str], None] = lambda text: None,
) -> list[Asset]:
    """`sources`: photos, sentences or GLB files, one asset each. `count`: takes of each."""
    if not sources:
        raise UserError('Give a photo or a sentence: hf blender asset make lamp.jpg, or hf blender asset make "a red toy robot".')
    if name and len(sources) > 1:
        raise UserError("--name is for one asset: leave it out, or make them one by one.")
    place = place or places.find(project)
    named = unique([places.check_name(name)] if name else [places.name_from(source) for source in sources])
    kept = dict(zip(named, sources))
    brought = {name: source for name, source in kept.items() if source.lower().endswith(".glb")}
    asked = {name: source for name, source in kept.items() if name not in brought}
    done = [bring(place, name, Path(source)) for name, source in brought.items()]
    if asked:
        done += generate(place, asked, count, presets.find("asset", preset), settings or {}, on, max_usd, typed, say)
    update_project_page(place.store, place.project)
    return done


def unique(names: list[str]) -> list[str]:
    """Two photos named `photo` are two assets."""
    found = []
    for name in names:
        first, number = name, 2
        while name in found:
            name, number = f"{first}-{number}", number + 1
        found.append(name)
    return found


def generate(place: Place, asked: dict[str, str], count: int, preset, settings: dict, on, max_usd, typed, say) -> list[Asset]:
    requests, numbers = [], {}
    first_seed = int(settings.get("seed", -1))
    for name, source in asked.items():
        warn(source, say)
        first = takes.next_number(place, "asset", name)
        numbers[name] = list(range(first, first + count))
        for i, number in enumerate(numbers[name]):  # another take: other hidden sides
            seed = first_seed + i if first_seed >= 0 else number - 1
            out = f"assets/{name}/takes/{number}"
            requests.append(work.Request(inputs_of(source), {**preset.settings, **settings, "seed": seed}, out))
    made = work.make("asset", preset, requests, place, on, max_usd, typed, say)
    cost = round(made.cost_usd / len(requests), 4)
    return [record(place, name, asked[name], numbers[name], preset.name, made, cost) for name in asked]


def inputs_of(source: str) -> dict:
    """A file, or a sentence."""
    path = Path(source).expanduser()
    if path.suffix.lower() in PICTURES or path.is_file():
        if not path.is_file():
            raise UserError(f"{source} does not exist.")
        if path.suffix.lower() not in PICTURES:
            raise UserError(f"{source}: give a picture ({', '.join(PICTURES)}), a .glb, or a sentence.")
        return {"image": path}
    if len(source.split()) < 2:
        raise UserError(f'{source!r} is no file. To describe an object, write a few words: "a red toy robot".')
    return {"text": source}


def warn(source: str, say) -> None:
    """What fails with every model, before it costs something."""
    if found := [word for word in GLASS if word in source.lower().replace("-", " ").split()]:
        say(f"Note: {found[0]}: things that light goes through come out as solid metal or milk. Model them in Blender, with a glass material.")


def record(place: Place, name: str, source: str, numbers: list[int], preset: str, made: work.Made, cost: float) -> Asset:
    """Writes asset.json with the new takes, and chooses the first good one."""
    said = takes.results(place, "asset", name, numbers)
    failed = {number: one["error"] for number, one in said.items() if one.get("error")}
    good = {number: one for number, one in said.items() if number not in failed}
    if not good:
        raise UserError(f"No take of {name} worked: {'; '.join(dict.fromkeys(failed.values()))}\n{made.trouble}".strip())
    known = takes.read(place, "asset", name) or {"takes": []}
    source = Path(source).name if Path(source).suffix else source
    run = made.run.id if made.run else None
    known["takes"] = [*known["takes"], *(takes.described(n, one, source, preset, run, cost) for n, one in good.items())]
    best = min(good, key=lambda number: (len(good[number].get("warnings", [])), number))
    if len(good) > 1:  # to compare them. They leave with the next choice
        pictures = {f"{place.folder('asset', name)}/takes/{n}/preview.jpg": place.local("asset", name) / f"take-{n}.jpg" for n in good}
        place.store.fetch(pictures)
    return Asset(place, "asset", name, takes.choose(place, "asset", name, known, best), list(good), failed)


def bring(place: Place, name: str, path: Path) -> Asset:
    """A GLB made elsewhere gets the same place and the same record."""
    if not path.is_file():
        raise UserError(f"{path} does not exist.")
    number = takes.next_number(place, "asset", name)
    facts = {"seconds": {}, "place": "brought", "facts": {}, **glb_facts(path)}
    folder = f"{place.folder('asset', name)}/takes/{number}"
    place.store.upload({f"{folder}/model.glb": path, f"{folder}/result.json": json.dumps(facts).encode()})
    known = takes.read(place, "asset", name) or {"takes": []}
    known["takes"].append(takes.described(number, facts, path.name, "brought", None, 0.0))
    return Asset(place, "asset", name, takes.choose(place, "asset", name, known, number), [number])


def glb_facts(path: Path) -> dict:
    """Faces and clips, read in the header of the file."""
    data = path.read_bytes()[:20]
    if len(data) < 20 or data[:4] != b"glTF":
        raise UserError(f"{path} is not a GLB.")
    with path.open("rb") as file:
        file.seek(20)
        scene = json.loads(file.read(struct.unpack("<I", data[12:16])[0]))
    accessors = scene.get("accessors", [])
    parts = [part for mesh in scene.get("meshes", []) for part in mesh["primitives"]]
    faces = sum(accessors[part["indices"]]["count"] // 3 for part in parts if "indices" in part)
    clips = [clip.get("name", f"clip {i}") for i, clip in enumerate(scene.get("animations", []))]
    return {"faces": faces, "bytes": path.stat().st_size, "clips_inside": clips, "warnings": []}


def use(name: str, take: str, project: str | None = None, place: Place | None = None, kind: str = "asset") -> Asset:
    """Another take becomes the asset, or the song. Free."""
    place, name = place or places.find(project), places.check_name(name)
    known = takes.adopt(place, kind, name, takes.read(place, kind, name) or {"takes": []})
    if not known["takes"]:
        raise UserError(f"Project {place.project} has no {kind} {name}. Its folder: {place.store.url(place.folder(kind, ''))}")
    record = takes.choose(place, kind, name, known, takes.number_of(take))
    update_project_page(place.store, place.project)
    return Asset(place, kind, name, record)
