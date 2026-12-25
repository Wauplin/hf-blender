"""PROJECT.md: the page of a project in the bucket, for the next agent. Rewritten after each run, notes are kept."""

from concurrent.futures import ThreadPoolExecutor

from .planner import duration
from .store import Store

NOTES = "## Notes"


def list_runs(store: Store, project: str, last: int = 200) -> list[dict]:
    """The run.json of the last runs, oldest first."""
    with ThreadPoolExecutor(16) as pool:
        metas = pool.map(lambda run: store.run_file(project, run, "run.json"), store.runs(project)[-last:])
        return [meta for meta in metas if meta]


def list_makes(store: Store, project: str) -> list[str]:
    """One line for each asset and song that has its record: the chosen file, what it was made from, its motion."""
    paths = [f"{project}/assets/{name}/asset.json" for name in store.folders(f"{project}/assets")]
    paths += [f"{project}/audio/{name}/song.json" for name in store.folders(f"{project}/audio")]
    with ThreadPoolExecutor(16) as pool:
        records = pool.map(store.read_json, paths)
        return [_make_line(path, record) for path, record in zip(paths, records) if isinstance(record, dict)]


def _make_line(path: str, record: dict) -> str:
    folder, name = path.split("/", 1)[1].rsplit("/", 1)[0], path.split("/")[-2]
    takes = [take for take in record.get("takes") or [] if isinstance(take, dict)]
    chosen = next((take for take in takes if take.get("take") == record.get("take")), {})
    facts = chosen.get("facts") if isinstance(chosen.get("facts"), dict) else {}
    words = [f"take {record.get('take')} of {len(takes)}"] if len(takes) > 1 else []
    if "/audio/" in path:
        file = "song.flac"
        words += [f"{facts['seconds']:.0f} s"] if isinstance(facts.get("seconds"), (int, float)) else []
        words += [f"{facts['bpm']:.0f} bpm"] if isinstance(facts.get("bpm"), (int, float)) else []
    else:
        file = f"{name}.glb"
        words += ["from " + " ".join(str(chosen["from"]).split())[:80]] if chosen.get("from") else []
        clips = (record.get("motion") or {}).get("clips") if isinstance(record.get("motion"), dict) else None
        clips = [str(clip["name"])[:40] for clip in clips or [] if isinstance(clip, dict) and clip.get("name")]
        words += [f"moves: {', '.join(clips[:8])}{', ...' if len(clips) > 8 else ''}"] if clips else []
    return f"- `{folder}/{file}`" + (f": {', '.join(words)}" if words else "")


def update_project_page(store: Store, project: str, description: str = "") -> None:
    runs = list_runs(store, project, last=30)
    makes = list_makes(store, project)
    path = f"{project}/PROJECT.md"
    page = (store.read(path) or b"").decode()  # at the last moment: others may write notes in it
    title, _, rest = page.partition("\n")
    intro = description or rest.partition("\n## ")[0].strip() or "Made in Blender with hf-blender."
    notes = page[page.index(NOTES) :] if NOTES in page else f"{NOTES}\nKept when this page is rewritten.\n"
    lines = [title or f"# {project}", "", intro, "", "## Runs", ""]
    lines += ["| run | kind | status | frames | time | cost |", "|---|---|---|---|---|---|"]
    for meta in reversed(runs):
        actual = meta.get("actual") or {}
        time_s, cost = actual.get("time_s"), actual.get("cost_usd")
        cells = [meta["run"], meta["kind"], actual.get("status", "running or not checked")]
        cells += [str(actual.get("frames_rendered", "")), duration(time_s) if time_s else ""]
        cells += [f"${cost:.3f}" if cost is not None else ""]
        lines.append(f"| {' | '.join(cells)} |")
    videos = [m for m in runs if ((m.get("actual") or {}).get("result") or {}).get("video")]
    videos = [m for m in videos if m["kind"] != "draft"] or videos  # a draft only when there is nothing better
    if videos:
        best = videos[-1]
        video = f"runs/{best['run']}/out/{best['actual']['result']['video']}"
        lines[4:4] = [f"Latest video: `{video}`", ""]
    if any(meta["kind"] == "image" for meta in runs):
        lines[4:4] = [
            "Finished pictures, the last version of each: `latest/images/` (`images.json`: how they were made)",
            "",
        ]
    if makes:
        lines[4:4] = ["## Assets and songs", "", *makes, "", "How each was made, and its other takes: `asset.json` or `song.json` next to it.", ""]
    lines += ["", "For people, replaced at each run: `latest/draft.mp4`, `latest/film.mp4`, `latest/stills/`."]
    lines += ["", "## Continue", ""]
    lines += [f"- `hf blender status {project}`: the latest run", "- The scenes of a run are in `runs/<run>/source/`."]
    lines += ["- Rendering an unchanged scene again reuses its frames.", "", notes.rstrip(), ""]
    store.upload({path: "\n".join(lines).encode()})
