"""Earlier versions of a shot that are still in the bucket: why they differ, and what they are still good for.

A shot whose identity changes gets a new folder and new frames. When only this package changed, nobody asked for that: say
it, with the price, and offer to keep the finished frames. Whatever changed, the time of the earlier version is the best
guess of the time of the new one.
"""

import math
import tempfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path

from .layout import shot_dir
from .planner import resize_times
from .render import ShotFiles, listed
from .spec import UNNAMED, as_before, changes, file_hash
from .store import Store

SAME_CODE = 50e6  # bytes; larger files of versions made before hashes were recorded are compared by size
UNSURE = {"framework": 0.10, "scene": 0.35}  # error added to a time that comes from an earlier version


@dataclass
class Version:
    """An earlier version of a shot."""

    key: str
    folder: str
    stored: dict[str, int]
    frames: set[int]
    description: dict  # its shot.json
    probe: dict | None
    changed: list[str]  # what the user changed since, in words
    framework: list[str]  # what a new version of this package changed

    def covers(self, shot: ShotFiles) -> set[int]:
        """The frames that the shot needs, does not have, and that this version has."""
        missing = shot.missing
        return self.frames - shot.frames if missing is None else self.frames & set(missing)


def find(shots: list[ShotFiles], project: str, store: Store) -> dict[str, list[Version]]:
    """{shot: its earlier versions, the closest first}, for the shots that are not finished."""
    wanted = [shot for shot in shots if shot.missing != []]
    folders = store.folders(f"{project}/shots") if wanted else []
    pairs = [
        (shot, key)
        for shot in wanted
        for key in folders
        if key.rpartition("-")[0] == shot.remote["name"] and key != shot.remote["key"]
    ]
    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(lambda pair: _version(*pair, project, store), pairs))
    versions: dict[str, list[Version]] = {shot.remote["name"]: [] for shot in shots}
    for (shot, _), version in zip(pairs, found):
        if version:
            versions[shot.remote["name"]].append(version)
    for shot in shots:
        versions[shot.remote["name"]].sort(key=lambda v: (len(v.changed), -len(v.covers(shot)), v.probe is None))
    return versions


def _version(shot: ShotFiles, key: str, project: str, store: Store) -> Version | None:
    folder = shot_dir(project, key)
    description = store.read_json(f"{folder}/shot.json")
    if not description or (description.get("look") is None) != (shot.remote.get("look") is None):
        return None  # a draft says nothing of the film
    stored = store.files(f"{folder}/")
    files = _files(shot, description, folder, stored, store)
    changed = changes(_identity(description, files), _identity(shot.remote, shot.remote["files"]))
    old, new = description.get("package"), shot.remote["package"]
    if old is None:
        framework = ["hf-scene"]  # from a time when it was not recorded
    else:
        framework = [path for path in sorted({*old, *new}) if old.get(path) != new.get(path)]
    if description.get("environment", UNNAMED) != shot.remote["environment"]:
        framework.append("Blender or its default settings")
    return Version(
        key=key,
        folder=folder,
        stored=stored,
        frames=store.frames(project, key, stored),
        description=description,
        probe=store.read_json(f"{folder}/probe.json"),
        changed=changed,
        framework=framework,
    )


def _identity(remote: dict, files: dict) -> dict:
    parts = ["source", "settings", "camera", "scene", "context", "params"]
    parts += ["frames"] * remote["source"].endswith(".py")  # a .blend does not depend on its range
    return {part: remote[part] for part in parts} | {"files": files, "context": as_before(remote["context"])}


def _files(shot: ShotFiles, old: dict, folder: str, stored: dict, store: Store) -> dict[str, str | None]:
    """{file: hash} of an earlier version."""
    if "files" in old:
        return old["files"]
    before, source = {}, f"{folder}/src/"
    for path, size in stored.items():  # what it was rendered from is still there
        if path.startswith(source):
            name = path[len(source) :]
            before[name] = _stored_hash(path, size, shot.files.get(name), shot.remote["files"].get(name), store)
    return before


def _stored_hash(path: str, size: int, local: Path | None, digest: str | None, store: Store) -> str | None:
    if size > SAME_CODE or local is None:
        return digest if local and local.stat().st_size == size else None
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder, local.name)
        copy.write_bytes(store.read(path) or b"")
        return file_hash(copy)


# ---- frames that only an update of this package made obsolete


@dataclass
class Outdated:
    shot: ShotFiles
    version: Version
    frames: set[int]  # finished frames that would be rendered again

    @property
    def text(self) -> str:
        because = ", ".join(self.version.framework) or "the way versions are compared"
        return f"{self.shot.remote['name']}: {len(self.frames)} frames ({because} changed)"

    def kept(self) -> ShotFiles:
        """The shot, going on with its earlier version."""
        old = self.version
        remote = {**self.shot.remote, "key": old.key}
        recorded = ("files", "package", "environment")
        remote |= {name: old.description[name] for name in recorded if name in old.description}
        info = old.description.get("info") or self.shot.info
        return replace(
            self.shot,
            remote=remote,
            folder=old.folder,
            stored=old.stored,
            frames=old.frames,
            info=info,
            probe=old.probe,
        )


def outdated(shots: list[ShotFiles], versions: dict[str, list[Version]]) -> list[Outdated]:
    found = []
    for shot in shots:
        same = [version for version in versions[shot.remote["name"]] if not version.changed]
        best = max(same, key=lambda version: len(version.covers(shot)), default=None)
        if best and (frames := best.covers(shot)):
            found.append(Outdated(shot, best, frames))
    return found


def explain(shots: list[ShotFiles], versions: dict[str, list[Version]]) -> list[str]:
    """Why shots that you changed are rendered again. Those with the same reasons share a line."""
    groups: dict[tuple, list[tuple[str, int]]] = {}
    for shot in shots:
        older = [version for version in versions[shot.remote["name"]] if version.covers(shot)]
        if older and older[0].changed:
            group = groups.setdefault(tuple(older[0].changed + older[0].framework), [])
            group.append((shot.remote["name"], len(older[0].covers(shot))))
    return [
        f"{listed([name for name, _ in group])}: new frames, since this changed: {listed(list(reasons), 6)}. "
        f"{sum(count for _, count in group)} older frame(s) are not used."
        for reasons, group in groups.items()
    ]


# ---- times borrowed from an earlier version


def borrowed(shot: ShotFiles, versions: list[Version]) -> ShotFiles | None:
    """The shot with the measurements of its closest earlier version, brought to its size, and a larger error.
    None when no version was rendered in the same way."""
    for version in versions:
        info = version.description.get("info")
        if not version.probe or not info or not version.probe.get("flavors") or not _same_way(shot, version):
            continue
        settings = shot.remote["settings"]
        scale = settings.get("scale", 100) / 100
        width, height = (
            round(settings[side] * scale) if side in settings else info[side] for side in ("width", "height")
        )
        size = width * height / (info["width"] * info["height"])
        probe = deepcopy(version.probe)
        probe["flavors"] = resize_times(probe["flavors"], "cycles" if info["engine"] == "CYCLES" else "eevee", size)
        if any(what.partition(" ")[0] not in ("width", "height") for what in version.changed):
            unsure = UNSURE["scene"]
        else:  # the same scene, maybe at another size
            unsure = UNSURE["framework"] if version.framework or not version.changed else 0
        for data in probe["flavors"].values():
            data["error"] = math.hypot(data["error"], unsure)
        probe["borrowed"] = version.changed or version.framework or ["hf-scene"]
        return replace(shot, probe=probe, info={**info, "width": width, "height": height})
    return None


def _same_way(shot: ShotFiles, version: Version) -> bool:
    new, old = ({**side["defaults"], **side["settings"]} for side in (shot.remote, version.description))
    free = {"width", "height", "scale", "fps", "format", "color_depth"}
    films = [side["params"].get("film", {}) for side in (shot.remote, version.description)]  # see film/shots.py
    return all(new.get(name) == old.get(name) for name in {*new, *old} - free) and all(
        films[0].get(name) == films[1].get(name) for name in ("quality", "preview")
    )
