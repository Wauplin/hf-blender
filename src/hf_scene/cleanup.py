"""What a cleanup may delete in a project, and what it costs to render again. Pure functions, then `clean()`.

Deleting cannot be undone, so this is a list of what may go, never of what must stay: a file that no rule names is kept.
The same rules in JavaScript, for the web page: studio/js/plan.js. Both are tested with tests/cleanup_cases.json: change
them together. Why each rule: studio/DESIGN.md.
"""

import re
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .spec import UserError

RUN = re.compile(r"(\d{8}-\d{4})-([a-z0-9-]+)")
KEY = re.compile(r"([a-z0-9-]+)-[0-9a-f]{8}")
FRAME = re.compile(r"-?[0-9]{4,}\.(png|jpg|exr)")
MADE = re.compile(r"(?:assets/([A-Za-z0-9_-]+)|audio/([A-Za-z0-9_-]+))/takes/[0-9]+/.+")
PROJECT = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
ENDED = ("done", "failed", "stopped")
TESTS = ("still", "estimate", "draft")
FILMS = ("render", "assemble")  # runs whose video is a version of the film
RESULTS = (*FILMS, "image")  # `image`: finished pictures
MAKES = ("asset", "motion", "song")  # their files are in assets/ and audio/, their runs keep the price
QUIET_SECONDS = 300  # a file written since then: something may still work here
LIVE_SECONDS = 24 * 3600  # a run that never said it ended is dead after that time
BATCH = 1000  # files per request, about a second each

TIDY = ("engine", "test_out", "frames_tests")
LEVELS = {
    "tidy": TIDY,
    "versions": (*TIDY, "frames_old"),
    "films": (*TIDY, "frames_old", "frames_current", "bake"),
}
EXTRAS = ("film_old", "frames_unfinished", "recent_tests", "takes_unused")  # only by a separate explicit choice
WORDS = {
    "engine": "copies of the hf-scene code",
    "test_out": "stills and animatics",
    "frames_tests": "frames of tests",
    "frames_old": "frames of older versions",
    "frames_current": "frames of the current films and pictures",
    "bake": "simulations",
    "film_old": "EARLIER VERSIONS OF THE FILMS AND PICTURES",
    "frames_unfinished": "FRAMES OF UNFINISHED WORK",
    "recent_tests": "recent stills and animatics",
    "takes_unused": "OTHER TAKES OF ASSETS AND SONGS: the chosen one stays, choosing another is then no longer possible",
}


def locate(path: str) -> tuple[str, str, str]:
    """What a path (relative to the project) is, from its name alone: (kind, "run", "shot", "bake" or "made", id)."""
    parts = path.split("/")
    if re.search(r"[\\\x00-\x1f\x7f]", path) or any(part in ("", ".", "..") for part in parts):
        return "other", "", ""
    top, name, area, rest = parts[0], *(parts[1:3] + ["", ""])[:2], parts[3:]
    if path == "PROJECT.md":
        return "record", "", ""
    if made := MADE.fullmatch(path):
        return "take", "made", f"{top}/{made[1] or made[2]}"
    if top in ("audio", "assets") and len(parts) > 1:
        return "shared", "", ""
    if top in ("latest", "source") and len(parts) > 1:  # what the links show, and the film itself: never deleted
        return top, "", ""
    package = len(rest) > 1 and rest[0] in ("hf_scene", "hf_blender")  # old name: runs until 26 December 2026
    if top == "runs" and RUN.fullmatch(name) and area:
        if not rest:
            return ("record" if area in ("run.json", "job.json", "state.json") else "other"), "", ""
        if area == "logs":
            return "record", "", ""
        if area in ("source", "film"):
            return "source", "", ""
        if area == "code":
            return ("engine", "run", name) if package else ("other", "", "")
        if area == "out":
            return "out", "run", name
    if top == "shots" and KEY.fullmatch(name) and area:
        if not rest:
            return ("record" if area in ("shot.json", "probe.json", "image.json") else "other"), "", ""
        if area == "src":
            return "source", "", ""
        if area == "frames" and len(rest) == 1 and FRAME.fullmatch(rest[0]):
            return "frame", "shot", name
    if top == "bakes" and KEY.fullmatch(name) and area:
        if not rest:
            if area == "bake.json":
                return "bake", "bake", name
            return ("record" if area in ("shot.json", "log.txt") else "other"), "", ""
        if area == "src":
            return "source", "", ""
        if area == "out":
            return "bake", "bake", name
        if area == "code" and package:
            return "engine", "bake", name
    return "other", "", ""


def chosen_copy(made: str) -> set[str]:
    """The files that say which take of an asset or song was chosen, and hold it: without them its takes may be all there is."""
    top, name = made.split("/")
    return {f"{made}/asset.json", f"{made}/{name}.glb"} if top == "assets" else {f"{made}/song.json", f"{made}/song.flac"}


@dataclass
class Item:
    path: str  # in the bucket
    size: int
    uploaded: float | None
    what: str
    holder: str
    id: str
    category: str


@dataclass
class RunFacts:
    """What we rely on in run.json and state.json."""

    id: str
    kind: str
    launched: float
    shots: dict[str, str]
    status: str | None
    slug: str
    preview: bool
    video: str | None
    pictures: dict[str, str] | None  # {name: file in out/}, of a run of pictures or a draft of some
    size: str
    engine: str
    checked: bool
    updated: float | None
    cost: float | None
    live: bool = False
    film: bool = False  # a finished film, or finished pictures
    test: bool = False
    result: bool = False  # it gave something that is not a film, not pictures and not a test
    current: bool = False
    settled: bool = False  # each of its shots is in a later film, or each of its pictures was made later


@dataclass
class Analysis:
    project: str
    items: list[Item]
    runs: list[RunFacts]
    refusals: list[tuple[str, str]] = field(default_factory=list)  # (code, text)
    notes: list[tuple[str, str]] = field(default_factory=list)

    @property
    def films(self) -> list[str]:
        return [run.id for run in self.runs if run.current]

    def select(self, level: str | None, extras: tuple[str, ...] = ()) -> list[Item]:
        """The files that a level deletes, in the order in which they are deleted."""
        if self.refusals:
            return []
        wanted = {*LEVELS.get(level or "", ()), *(name for name in extras if name in EXTRAS)}
        # bake.json first: without it, a simulation that is half deleted is baked again instead of being used
        order = lambda item: (not item.path.endswith("/bake.json"), item.path)  # noqa: E731
        return sorted((item for item in self.items if item.category in wanted), key=order)

    def guard(self, paths: list[str]) -> list[str]:
        """Last check before a batch leaves. It must never raise."""
        may, categories = {*LEVELS["films"], *EXTRAS}, {item.path: item.category for item in self.items}
        prefix = f"{self.project}/"
        for path in paths:
            what = locate(path[len(prefix) :])[0] if path.startswith(prefix) else "other"
            if what not in ("frame", "out", "engine", "bake", "take") or categories.get(path) not in may:
                raise RuntimeError(f"Refused to delete {path}: it is not something a cleanup may delete.")
        return paths


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _slug(run: str) -> str:
    return re.sub(r"-[0-9a-f]{4}$", "", RUN.fullmatch(run)[2])


def _pictures(rows) -> dict[str, str] | None:
    """None unless every row names a picture and its file: `images` is a number in a run of stills."""
    if not isinstance(rows, list) or not rows:
        return None
    named = all(isinstance(_dict(row).get("name"), str) and isinstance(row.get("file"), str) for row in rows)
    return {row["name"]: row["file"] for row in rows} if named else None


def _read_run(name: str, meta, state) -> RunFacts | None:
    """None when run.json cannot be trusted."""
    if not isinstance(meta, dict) or not isinstance(meta.get("kind"), str) or not _number(meta.get("launched")):
        return None
    shots = meta.get("shots")
    if not isinstance(shots, dict) or not all(isinstance(key, str) for key in shots.values()):
        return None
    actual, state = _dict(meta.get("actual")), _dict(state)
    result = actual.get("result") if isinstance(actual.get("result"), dict) else _dict(state.get("finish"))
    check, updated = _dict(result.get("check")), _dict(state.get("times")).get("updated")
    sized = _number(check.get("width")) and _number(check.get("height"))
    cost = next((c for c in (actual.get("cost_usd"), state.get("spend_usd")) if _number(c)), None)
    engines = (_dict(_dict(shot).get("info")).get("engine") for shot in _dict(state.get("shots")).values())
    return RunFacts(
        id=name,
        kind=meta["kind"],
        launched=meta["launched"],
        shots=shots,
        status=next((s for s in (actual.get("status"), state.get("status")) if s in ENDED), None),
        slug=_slug(name),
        # drafts have their own kind since runs say what they publish: a later film may be called "preview"
        preview=meta["kind"] == "render" and _slug(name) == "preview" and "publish" not in meta,
        video=result["video"] if isinstance(result.get("video"), str) else None,
        pictures=_pictures(result.get("images")),
        size=f"{check['width']}x{check['height']}" if sized else "",
        engine=next((name for name in engines if isinstance(name, str)), ""),
        checked=check.get("ok") is not False,
        updated=updated if _number(updated) else None,
        cost=cost,
    )


def analyse(
    project: str,
    files: list[tuple[str, int, float | None]],
    runs: dict[str, dict | None],
    states: dict[str, dict | None],
    bakes: dict[str, dict | None],
    now: float,
    active: set[str] | None = None,
) -> Analysis:
    """Sort every file. `files`: (path in the bucket, size, time of upload). `active`: ids of the runs with active jobs, None
    when we cannot know."""
    prefix, refusals, notes = f"{project}/", [], []
    if not PROJECT.fullmatch(project):
        refusals.append(("name", "This folder does not have the name of an hf-scene project."))
    items = []
    for path, size, uploaded in files:
        if path.startswith(prefix):  # the Hub also lists `film-2/` when asked for `film`
            what, holder, name = locate(path[len(prefix) :])
            items.append(Item(path, size, uploaded, what, holder, name, what))
    if max((item.uploaded or 0 for item in items), default=0) > now - QUIET_SECONDS:
        text = "A file was written less than 5 minutes ago. Try again when nothing works on it."
        refusals.append(("recent", text))

    # ---- the runs
    split = (item.path[len(prefix) :].split("/") for item in items)
    known, unreadable = {}, []
    for name in sorted({parts[1] for parts in split if parts[0] == "runs" and len(parts) > 2}):
        run = _read_run(name, runs.get(name), states.get(name)) if RUN.fullmatch(name) else None
        if run:
            known[name] = run
        else:
            unreadable.append(name)
    outputs = {item.path: item.size for item in items if item.what == "out"}
    for run in known.values():
        if active is not None and run.id in active:
            run.live = True
        elif run.status:
            run.live = False
        elif active is not None:
            run.live = run.launched > now - 600  # its jobs may not be listed yet
        else:
            run.live = run.launched > now - LIVE_SECONDS or (run.updated or 0) > now - 3600
        if run.live:
            refusals.append(("live", f"{run.id} may still be running."))
        video = run.video and outputs.get(f"{prefix}runs/{run.id}/out/{run.video}")
        shown = [f"{prefix}runs/{run.id}/out/{file}" for file in (run.pictures or {}).values()]
        whole = bool(shown) and all(outputs.get(path) for path in shown) if run.kind == "image" else bool(video)
        run.film = run.kind in RESULTS and run.status == "done" and whole
    if any(run.film and run.kind in FILMS and not run.preview for run in known.values()):
        for run in known.values():  # else these previews are the only finished videos: they are the films
            run.film = run.film and not run.preview
    for run in known.values():
        run.test = run.kind in TESTS or run.preview and not run.film
        run.result = not run.film and not run.test and (run.kind not in RESULTS or run.status == "done")
    if unreadable:
        text = f"{len(unreadable)} run(s) without a readable run.json: no frame is proposed, one of them may need it."
        notes.append(("unreadable", text))

    # ---- the films: the last of each name, size and engine, and the last that shows each shot
    order = sorted(known.values(), key=lambda run: (run.launched, run.id))
    families, last_film, last_image = {}, {}, {}
    for run in order:
        if run.film and run.kind == "image":  # the names of the pictures decide, nothing else
            last_image |= dict.fromkeys(run.pictures, run)
        elif run.film:
            families[run.slug, run.size, run.engine] = run
            last_film |= dict.fromkeys(run.shots, run)
    current = {run.id for run in [*families.values(), *last_film.values(), *last_image.values()]}
    for run in order:
        run.current = run.id in current
        # films and pictures never replace each other
        later = last_image if run.kind == "image" or run.kind == "draft" and run.pictures else last_film
        run.settled = bool(run.shots) and all(
            name in later and later[name].launched > run.launched for name in run.shots
        )
    if any(run.current and not run.checked for run in order):
        text = "The delivery check of a current film found a problem: watch it before you delete its frames."
        notes.append(("check", text))

    # ---- the frames, by what used them
    users = defaultdict(list)
    for run in order:
        for key in run.shots.values():
            users[key].append(run)

    def frames(key: str) -> str:
        refs = users.get(key, [])
        if any(run.result for run in refs):
            return "frames_only"
        if unreadable or not refs:
            return "frames_unsure"
        if any(run.current for run in refs):
            return "frames_current"
        if any(not run.film and not run.settled for run in refs):
            return "frames_unfinished"
        return "frames_old" if any(run.kind in RESULTS and not run.preview for run in refs) else "frames_tests"

    def out(run: RunFacts | None) -> str:
        if not run:
            return "other"
        if run.film:
            return "film" if run.current else "film_old"
        if run.result:
            return "result"
        return "test_out" if run.settled else "recent_tests"

    kinds = {key: frames(key) for key in {item.id for item in items if item.what == "frame"}}
    unfinished = any(not run.film and not run.settled and run.kind not in MAKES for run in order)
    there = {item.path[len(prefix) :] for item in items if item.size}
    baking = set()
    for item in items:
        if item.what == "frame":
            item.category = kinds[item.id]
        elif item.what == "out":
            item.category = out(known.get(item.id))
        elif item.what == "take":
            item.category = "takes_unused" if chosen_copy(item.id) <= there else "shared"
        elif item.what == "engine" and item.holder == "run" and item.id not in known:
            item.category = "other"
        elif item.holder == "bake":
            bake = _dict(bakes.get(item.id))
            if bake.get("ok") is not True:
                item.category = "other"
                since = now if item.uploaded is None else item.uploaded
                works = f"bake-{item.id}" in active if active is not None else since > now - LIVE_SECONDS
                if works and not bake.get("error"):
                    baking.add(item.id)
            elif item.what == "bake" and (unfinished or unreadable):
                item.category = "bake_kept"
    refusals += [("live", f"The simulation {name} may still be running.") for name in sorted(baking)]
    if not current:
        text = "No finished film or picture here: its stills and frames may be all there is, so they stay."
        notes.append(("nofilm", text))
    return Analysis(project, items, order, refusals, notes)


def frame_prices(analysis: Analysis, states: dict[str, dict | None]) -> dict[str, float]:
    """`{shot key: dollars per frame}`, from what the runs recorded: the price of a run is shared between its frames by
    their time. Measurements count only for shots that no render timed."""
    sums = {"render": {}, "other": {}}
    for run in analysis.runs:
        shots, rows = _dict(_dict(states.get(run.id)).get("shots")), []
        for name, key in run.shots.items():
            timings = _dict(_dict(shots.get(name)).get("timings")).values()
            seconds = [t["seconds"] for t in timings if isinstance(t, dict) and _number(t.get("seconds"))]
            seconds = [value for value in seconds if value >= 0]
            rows.append((key, len(seconds), sum(seconds)))
        total = sum(row[2] for row in rows)
        if not total or run.cost is None:
            continue
        table = sums["render" if run.kind in ("render", "image") else "other"]
        for key, count, seconds in rows:
            if count:
                before = table.get(key, (0, 0.0))
                table[key] = (before[0] + count, before[1] + run.cost * seconds / total)
    return {key: usd / count for key, (count, usd) in {**sums["other"], **sums["render"]}.items()}


def render_again(items: list[Item], prices: dict[str, float], categories=("frames_current",)) -> float | None:
    """Dollars to render these frames again. A shot without a recorded time borrows the price of the same shot, else of the
    project. None when nothing is known."""
    dollars = 0.0
    for item in items:
        if item.what != "frame" or item.category not in categories:
            continue
        price = prices.get(item.id)
        if price is None:
            same = [usd for key, usd in prices.items() if KEY.fullmatch(key)[1] == KEY.fullmatch(item.id)[1]]
            same = same or list(prices.values())
            if not same:
                return None
            price = sum(same) / len(same)
        dollars += price
    return dollars


# ---- on a real bucket


def scan(store, project: str, active: set[str] | None) -> tuple[Analysis, dict]:
    """Read a project of the bucket. Returns its analysis and its state.json files."""
    prefix = f"{project}/"
    tree = store.api.list_bucket_tree(store.bucket, prefix, recursive=True)
    files = []
    for item in tree:
        if hasattr(item, "size"):
            uploaded = getattr(item, "uploaded_at", None)
            files.append((item.path, item.size, uploaded.timestamp() if uploaded else None))
    paths = {path for path, _, _ in files if path.startswith(prefix)}

    def read(folder: str, name: str) -> dict[str, dict | None]:
        found = re.compile(rf"{re.escape(prefix)}{folder}/([^/]+)/.+")
        names = sorted({match[1] for path in paths if (match := found.fullmatch(path))})
        with ThreadPoolExecutor(16) as pool:
            path = lambda n: f"{prefix}{folder}/{n}/{name}"  # noqa: E731
            return dict(zip(names, pool.map(lambda n: store.read_json(path(n)) if path(n) in paths else None, names)))

    runs, states, bakes = read("runs", "run.json"), read("runs", "state.json"), read("bakes", "bake.json")
    return analyse(project, files, runs, states, bakes, time.time(), active), states


def delete(store, analysis: Analysis, items: list[Item], on_progress: Callable[[str], None]) -> int:
    """In batches. Running it again goes on where it stopped."""
    paths = analysis.guard([item.path for item in items])
    for start in range(0, len(paths), BATCH):
        store.api.batch_bucket_files(store.bucket, delete=paths[start : start + BATCH])
        on_progress(f"{min(start + BATCH, len(paths))} of {len(paths)} files deleted")
    return len(paths)


def clean(
    store, project: str, level: str, extras: tuple[str, ...], active: Callable[[], set[str]], confirm, on_progress
) -> dict:
    """Plan, ask, look again, delete, look again. `confirm(report)` says whether to go on."""
    analysis, states = scan(store, project, active())
    if not analysis.items:
        raise UserError(f"No project {project!r} in {store.bucket}. See: hf scene projects")
    items = analysis.select(level, extras)
    report = describe(analysis, items, states, level)
    if analysis.refusals or not items or not confirm(report):
        return report
    now, _ = scan(store, project, active())
    if now.refusals:
        raise UserError("Nothing was deleted: " + " ".join(text for _, text in now.refusals))
    seen = {(item.path, item.size) for item in items}
    items = [item for item in now.select(level, extras) if (item.path, item.size) in seen]
    delete(store, now, items, on_progress)
    left = {path for path in store.files(f"{project}/")} & {item.path for item in items}
    gone = [item for item in items if item.path not in left]
    report["deleted"] = {"files": len(gone), "bytes": sum(item.size for item in gone), "left": len(left)}
    return report


def describe(analysis: Analysis, items: list[Item], states: dict, level: str) -> dict:
    groups = defaultdict(lambda: {"files": 0, "bytes": 0})
    for item in items:
        groups[item.category]["files"] += 1
        groups[item.category]["bytes"] += item.size
    prices = frame_prices(analysis, states)
    cost = {name: render_again(items, prices, (name,)) for name in ("frames_current", "frames_old")}
    return {
        "project": analysis.project,
        "level": level,
        "refused": [text for _, text in analysis.refusals],
        "notes": [text for _, text in analysis.notes],
        "films_kept": analysis.films,
        "files": len(items),
        "bytes": sum(item.size for item in items),
        "project_bytes": sum(item.size for item in analysis.items),
        "delete": dict(groups),
        "render_again_usd": cost["frames_current"],
        "older_takes_usd": cost["frames_old"],
        "paths": [item.path for item in items],
        "deleted": None,
    }
