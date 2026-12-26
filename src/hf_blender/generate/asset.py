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
SENTENCE_LETTERS = 500  # what the recipe takes
SHEET = "takes.jpg"  # all the takes on one picture, drawn by the Job: recipes/shared/sheet.py
TELLING = ("faces", "mesh", "likeness", "arms_out", "seconds", "bpm", "sung", "missing", "ending", "warnings")  # facts to choose by
SAME = 0.03  # likeness: closer than that says nothing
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

    def look_at(self, row: dict) -> str:
        """What a person opens to judge this take."""
        return self.link(f"takes/{row['take']}/{'song.flac' if self.kind == 'song' else 'preview.jpg'}")

    def to_dict(self) -> dict:
        """The chosen take in full, and what tells the takes apart: asset.json or song.json has everything."""
        sheet = {"sheet": self.link(SHEET)} if (self.folder / SHEET).is_file() else {}
        files = sorted(str(shown(path)) for path in self.folder.iterdir())
        rows = [{"take": row["take"], "link": self.look_at(row), **{key: row["facts"][key] for key in TELLING if key in row["facts"]}} for row in self.record["takes"]]
        return {**self.record, "chosen": self.chosen, "takes": rows, **sheet, "project": self.place.project, "files": files, "made_now": self.takes, "failed": self.failed}


class SomeFailed(UserError):
    """`done`: the assets that worked all the same. They are recorded."""

    def __init__(self, wrong: list[str], done: list[Asset]):
        super().__init__("\n".join(wrong))
        self.done = done


def each(names, finish: Callable[[str], Asset]) -> tuple[list[Asset], list[str]]:
    """One bad asset must not lose the others, which are made and paid. Returns the good ones, and what is wrong with the rest."""
    done, wrong = [], []
    for name in names:
        try:
            done.append(finish(name))
        except UserError as error:
            wrong.append(str(error))
    return done, wrong


def shown(path: Path) -> Path:
    """From where one types, when it is below."""
    return path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path


def make(
    sources: list[str],
    *,
    name: str | None = None,
    count: int = 4,
    preset: str | None = None,
    settings: dict | None = None,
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
    for name in asked:
        takes.check_free(place, "asset", name)
    done, wrong = [bring(place, name, Path(source).expanduser()) for name, source in brought.items()], []
    if asked:
        made, wrong = generate(place, asked, count, presets.find("asset", preset), settings or {}, max_usd, typed, say)
        done += made
    update_project_page(place.store, place.project)
    if wrong:
        raise SomeFailed(wrong, done)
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


def generate(place: Place, asked: dict[str, str], count: int, preset, settings: dict, max_usd, typed, say) -> tuple[list[Asset], list[str]]:
    requests, numbers = [], {}
    first_seed = seed_of(settings, -1)
    for name, source in asked.items():
        warn(source, say)
        first = takes.next_number(place, "asset", name)
        numbers[name] = list(range(first, first + count))
        for i, number in enumerate(numbers[name]):  # another take: other hidden sides
            seed = first_seed + i if first_seed >= 0 else number - 1
            out = f"assets/{name}/takes/{number}"
            requests.append(work.Request(inputs_of(source), {**preset.settings, **settings, "seed": seed}, out))
    each_one = f"{count} takes" if count > 1 else ""
    what = f"{len(asked)} objects{', ' + each_one + ' of each' if each_one else ''}" if len(asked) > 1 else each_one
    made = work.make("asset", preset, requests, place, max_usd, typed, say, what)
    return each(asked, lambda name: record(place, name, asked[name], numbers[name], preset.name, made))


def seed_of(settings: dict, usual: int) -> int:
    seed = settings.get("seed", usual)
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise UserError(f"--set seed={seed}: a seed is a whole number.")
    return seed


def is_file(path: Path) -> bool:
    try:
        return path.expanduser().is_file()
    except (OSError, ValueError):  # a sentence: longer than any name
        return False


def inputs_of(source: str) -> dict:
    """A file, or a sentence."""
    path = Path(source).expanduser()
    if path.suffix.lower() in PICTURES or is_file(path):
        if not is_file(path):
            raise UserError(f"{source} does not exist.")
        if path.suffix.lower() not in PICTURES:
            raise UserError(f"{source}: give a picture ({', '.join(PICTURES)}), a .glb, or a sentence.")
        check_picture(path)
        return {"image": path}
    if len(source.split()) < 2:
        raise UserError(f'{source!r} is no file. To describe an object, write a few words: "a red toy robot".')
    if len(source) > SENTENCE_LETTERS:
        raise UserError(f"This sentence has {len(source)} letters, at most {SENTENCE_LETTERS}: the object, its material, its colours, its pose.")
    return {"text": source}


def check_picture(path: Path) -> None:
    """What the recipe would refuse, before a Job is paid for it. A phone often calls a HEIC file .jpg."""
    with path.open("rb") as file:
        head = file.read(64)
    if head[4:8] == b"ftyp" and b"avif" not in head:
        raise UserError(f"{path.name} is a HEIC picture or a video, whatever its name says: save it as JPG or PNG first.")
    if not head.startswith((b"\xff\xd8", b"\x89PNG", b"RIFF", b"BM", b"II", b"MM")) and head[4:8] != b"ftyp":
        raise UserError(f"{path.name} is not a picture that can be read. Save it as JPG or PNG.")


def warn(source: str, say) -> None:
    """What fails with every model, before it costs something."""
    if found := [word for word in GLASS if word in source.lower().replace("-", " ").split()]:
        say(f"Note: {found[0]}: things that light goes through come out as solid metal or milk. Model them in Blender, with a glass material.")


def record(place: Place, name: str, source: str, numbers: list[int], preset: str, made: work.Made) -> Asset:
    """Writes asset.json with the new takes, and chooses the one that measures best."""
    said = takes.results(place, "asset", name, numbers)
    failed = {number: one["error"] for number, one in said.items() if one.get("error")}
    good = {number: one for number, one in said.items() if number not in failed}
    if not good:
        raise UserError(f"No take of {name} worked: {'; '.join(dict.fromkeys(failed.values()))}\n{made.trouble}".strip())
    known = takes.read(place, "asset", name) or {"takes": []}
    source = Path(source).name if is_file(Path(source)) else source
    known["takes"] = [*known["takes"], *(takes.described(n, one, source, preset, made.run.id, made.each) for n, one in good.items())]
    best, known["suggested"] = suggest(good)
    sheet = f"{place.folder('asset', name)}/{SHEET}"
    if sheet in place.store.files(sheet):  # not for a single take, nor from every recipe
        place.store.fetch({sheet: place.local("asset", name) / SHEET})
    return Asset(place, "asset", name, takes.choose(place, "asset", name, known, best), list(good), failed)


def suggest(good: dict[int, dict]) -> tuple[int, dict]:
    """The take with the best measures, and why in one line. A bad back is not measured: we found nothing that tells it from a plain one."""
    like = {number: facts.get("likeness", 1) for number, facts in good.items()}
    flaws = {
        number: (len(facts.get("warnings", [])), (facts.get("mesh") or {}).get("pieces", 1), like[number] < max(like.values()) - SAME)
        for number, facts in good.items()
    }
    best = min(good, key=lambda number: (*flaws[number], number))
    better = [mine < max(all_) for mine, all_ in zip(flaws[best], zip(*flaws.values()))]
    words = ("fewest warnings", "fewest loose pieces", f"its outline is {like[best]:.0%} that of the picture")
    return best, {"take": best, "why": ", ".join(word for word, yes in zip(words, better) if yes) or "the measures do not tell them apart"}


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
        try:
            scene = json.loads(file.read(struct.unpack("<I", data[12:16])[0]))
        except ValueError:
            raise UserError(f"{path} is not a whole GLB.") from None
    accessors = scene.get("accessors", [])
    parts = [part for mesh in scene.get("meshes", []) for part in mesh["primitives"]]
    faces = sum(accessors[part["indices"]]["count"] // 3 for part in parts if "indices" in part)
    clips = [clip.get("name", f"clip {i}") for i, clip in enumerate(scene.get("animations", []))]
    return {"faces": faces, "bytes": path.stat().st_size, "clips_inside": clips, "warnings": []}


def pick(name: str, take: str | int | None = None, project: str | None = None, kind: str | None = None, place: Place | None = None) -> Asset:
    """Another take becomes the asset, or the song. Free. Without `take`, only what there is. `kind`: "asset" or "song", when both have this name."""
    place, name = place or places.find(project), places.check_name(name)
    known = {one: takes.adopt(place, one, name, takes.read(place, one, name) or {"takes": []}) for one in ([kind] if kind else places.FOLDERS)}
    known = {one: record for one, record in known.items() if record["takes"]}
    if not known:
        raise UserError(f"Project {place.project} has no {kind or 'asset or song'} {name}. Its folders: {', '.join(place.store.url(place.folder(one, '')) for one in places.FOLDERS)}")
    if len(known) > 1:
        raise UserError(f"{name} is an asset and a song: add --kind asset or --kind song.")
    kind, record = known.popitem()
    if take is None:
        return Asset(place, kind, name, record)
    record = takes.choose(place, kind, name, record, takes.number_of(str(take)))
    update_project_page(place.store, place.project)
    return Asset(place, kind, name, record)
