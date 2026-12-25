"""The takes of an asset or a song, and the one that is chosen.

    <project>/assets/lamp/takes/<n>/   everything of one take, with result.json
    <project>/assets/lamp/             the files of the chosen one, and asset.json: every take, and how it was made
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from ..spec import UserError
from .place import RECORDS, Place

# file of a take -> file of the asset or song. {name}: its name
CHOSEN = {
    "asset": {"model.glb": "{name}.glb", "preview.jpg": "preview.jpg", "input.png": "input.png", "motion.jpg": "motion.jpg"},
    "song": {"song.flac": "song.flac", "beats.json": "beats.json", "captions.json": "captions.json", "lyrics.txt": "lyrics.txt"},
}  # fmt: skip
NOTHING = {"error": "it left no result"}
NOTE = "Check the licence of each model for your use."
SAID = ("recipe", "version", "models", "note", "settings", "hardware", "place", "seconds", "timing", "gpu_steps", "gpu_peak_gb", "best", "take", "seed")


def read(place: Place, kind: str, name: str) -> dict | None:
    """asset.json or song.json."""
    return place.store.read_json(f"{place.folder(kind, name)}/{RECORDS[kind]}")


def next_number(place: Place, kind: str, name: str) -> int:
    """Also after takes that were never recorded, for example because the computer that waited was closed."""
    found = place.store.folders(f"{place.folder(kind, name)}/takes")
    return max((int(n) for n in found if n.isdigit()), default=0) + 1


def check_free(place: Place, kind: str, name: str) -> None:
    """Refuses to write over a file that somebody else put at the place of this asset or song."""
    folder, main = place.local(kind, name), next(iter(CHOSEN[kind].values())).format(name=name)
    if (folder / main).is_file() and not (folder / RECORDS[kind]).is_file() and not read(place, kind, name):
        raise UserError(f"{folder / main} is there and no command of ours made it: it would be lost. Choose another --name, or move it away.")


def results(place: Place, kind: str, name: str, numbers: list[int]) -> dict[int, dict]:
    """What the recipe said of these takes. A take that is not there has an error too."""
    root = place.folder(kind, name)
    with ThreadPoolExecutor(8) as pool:
        said = pool.map(lambda n: place.store.read_json(f"{root}/takes/{n}/result.json"), numbers)
        return {number: one or NOTHING for number, one in zip(numbers, said)}


def free(place: Place, kind: str, name: str, numbers: list[int]) -> None:
    """Gives back the numbers that work.held kept and nobody used."""
    root, there = f"{place.folder(kind, name)}/takes", place.store.files(f"{place.folder(kind, name)}/takes/")
    if marks := [path for number in numbers if (path := f"{root}/{number}/asked.json") in there]:
        place.store.api.batch_bucket_files(place.store.bucket, delete=marks)


def described(number: int, made: dict, source: str, preset: str, run: str | None, cost: float | None) -> dict:
    """One row of `takes` in the record."""
    timing = made.get("timing") or made.get("seconds", {})
    facts = {key: value for key, value in made.items() if key not in SAID}
    if "timing" in made:
        facts["seconds"] = made["seconds"]
    return {
        "take": number,
        "seed": made.get("seed", made.get("settings", {}).get("seed")),
        "from": source,
        "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "preset": preset,
        "place": made.get("place"),
        "hardware": made.get("hardware"),
        "gpu_seconds": round(timing.get("gpu", 0) / timing.get("takes", 1), 1),
        "cost_usd": cost,
        "run": run,
        "models": made.get("models", []),
        "settings": made.get("settings", {}),
        "facts": facts,
    }


def adopt(place: Place, kind: str, name: str, record: dict) -> dict:
    """With the takes that a Job finished after this computer stopped to wait for it."""
    known = {row["take"] for row in record["takes"]}
    lost = [n for n in range(1, next_number(place, kind, name)) if n not in known]
    good = {n: one for n, one in results(place, kind, name, lost).items() if not one.get("error")}
    rows = [described(n, one, "", "", None, None) for n, one in good.items()]
    return record | {"takes": sorted([*record["takes"], *rows], key=lambda row: row["take"])}


def choose(place: Place, kind: str, name: str, record: dict, number: int) -> dict:
    """Makes this take the asset: its files are copied one level up, in the bucket without a transfer, and here."""
    root = place.folder(kind, name)
    row = next((row for row in record["takes"] if row["take"] == number), None)
    if row is None:
        known = ", ".join(f"take-{row['take']}" for row in record["takes"])
        raise UserError(f"{name} has no take-{number}. It has {known}.")
    there = place.store.files(f"{root}/takes/{number}/")
    copies = chosen_files(kind, name, row, {path.rsplit("/", 1)[-1] for path in there})
    if not copies:
        raise UserError(f"The files of take-{number} of {name} are no longer in the bucket. The chosen one stays.")
    record |= {"kind": kind, "name": name, "file": CHOSEN[kind][next(iter(CHOSEN[kind]))].format(name=name), "take": number}
    record |= {"made": row["made"], "motion": row.get("motion"), "note": NOTE}
    record = {key: value for key, value in record.items() if value is not None}
    copy(place, {f"{root}/takes/{number}/{old}": f"{root}/{new}" for old, new in copies.items()})
    drop(place, kind, name, set(copies.values()))
    place.store.write_json(f"{root}/{RECORDS[kind]}", record)
    place.store.fetch({f"{root}/{new}": place.local(kind, name) / new for new in copies.values()})
    write_here(place, kind, name, record)
    return record


def chosen_files(kind: str, name: str, row: dict, there: set[str]) -> dict[str, str]:
    """{file of the take: file of the asset}. A take that was animated gives the file with its skeleton."""
    wanted = dict(CHOSEN[kind])
    if (moving := (row.get("motion") or {}).get("file")) in there:
        wanted = {moving: wanted.pop("model.glb"), **wanted}
    return {old: new.format(name=name) for old, new in wanted.items() if old in there}


def copy(place: Place, files: dict[str, str]) -> None:
    """{path in the bucket: other path}, on the Hub's side."""
    store = place.store
    hashes = {info.path: info.xet_hash for info in store.api.get_bucket_paths_info(store.bucket, sorted(files))}
    pairs = [("bucket", store.bucket, hashes[old], new) for old, new in files.items() if old in hashes]
    store.api.batch_bucket_files(store.bucket, copy=pairs)


def drop(place: Place, kind: str, name: str, kept: set[str]) -> None:
    """What the take before had and this one has not, like the pictures of its motion."""
    root, store = place.folder(kind, name), place.store
    ours = {new.format(name=name) for new in CHOSEN[kind].values()} - kept
    if old := [f"{root}/{file}" for file in ours if f"{root}/{file}" in store.files(f"{root}/")]:
        store.api.batch_bucket_files(store.bucket, delete=old)
    for file in ours:
        (place.local(kind, name) / file).unlink(missing_ok=True)


def write_here(place: Place, kind: str, name: str, record: dict) -> Path:
    path = place.local(kind, name) / RECORDS[kind]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    return path


def number_of(text: str) -> int:
    """`take-3` or `3`."""
    if not (found := re.fullmatch(r"(?:take-)?(\d+)", text)):
        raise UserError(f"--use {text}: write a take, like --use take-2.")
    return int(found[1])
