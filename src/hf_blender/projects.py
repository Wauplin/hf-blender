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


def update_project_page(store: Store, project: str, description: str = "") -> None:
    runs = list_runs(store, project, last=30)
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
    lines += ["", "For people, replaced at each run: `latest/draft.mp4`, `latest/film.mp4`, `latest/stills/`."]
    lines += ["", "## Continue", ""]
    lines += [f"- `hf blender status {project}`: the latest run", "- The scenes of a run are in `runs/<run>/source/`."]
    lines += ["- Rendering an unchanged scene again reuses its frames.", "", notes.rstrip(), ""]
    store.upload({path: "\n".join(lines).encode()})
