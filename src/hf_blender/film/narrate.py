"""`hf blender film narrate`: the words of a film, spoken by a CPU job and stored in the film with their times.

audio/narration.txt holds one line per row. `hero:0.5: Then the light arrives.` starts 0.5 s after the start of the shot
`hero`, `12.4: ...` counts from the start of the film, a line without a time follows the one before.
"""

from __future__ import annotations

import json
import re
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import Volume

from .. import jobs
from ..spec import UserError
from ..store import Store
from .spec import NARRATED, Film
from .timeline import Timeline

LINE = re.compile(r"\s*(?:([a-z0-9][a-z0-9-]*)\s*:\s*)?(\d+(?:\.\d+)?)\s*:\s*(.+)")


@dataclass
class Narration:
    files: list[Path]
    lines: list[dict]  # text, start, end, shot, note
    cost_usd: float

    def to_dict(self) -> dict:
        return {"files": [str(path) for path in self.files], "lines": self.lines, "cost_usd": self.cost_usd}


def placed_lines(film: Film, timeline: Timeline) -> list[str]:
    """The lines as narrate.py reads them: "<seconds of the film>: text", or the text alone."""
    path = film.root / film.narration.file
    if not path.is_file():
        raise UserError(f'{path} does not exist. Write one line per row, like "{film.shots[0].id}:0.5: Hello."')
    starts = {clip.shot.id: clip.start / film.fps for clip in timeline.clips}
    lines, problems = [], []
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        if not raw.strip() or raw.startswith("#"):
            continue
        match = LINE.match(raw)
        if not match:
            lines.append(raw.strip())
            continue
        shot, seconds, text = match.groups()
        if shot and shot not in starts:
            problems.append(f"  - line {number}: there is no shot {shot!r}. Shots: {', '.join(starts)}")
            continue
        at = float(seconds) + starts.get(shot, 0.0)
        if at >= timeline.seconds:
            problems.append(f"  - line {number} starts at {at:.2f} s, after the end of the film ({timeline.seconds:.2f} s)")
        lines.append(f"{round(at, 3):g}: {text.strip()}")
    if problems:
        raise UserError(f"{path}:\n" + "\n".join(problems))
    if not lines:
        raise UserError(f"{path} is empty.")
    return lines


def narrate(film: Film, timeline: Timeline, project: str, store: Store, on_progress: Callable[[str], None]) -> Narration:
    lines, voice = placed_lines(film, timeline), film.narration
    script = Path(__file__).parent.parent / "audio" / "narrate.py"  # not imported: that would need numpy
    arguments = ["--out", "/project/audio", "--duration", f"{timeline.seconds:.3f}"]
    arguments += ["--voice", voice.voice, "--speed", f"{voice.speed:g}"]
    arguments += [part for line in lines for part in ("--line", line)]
    with jobs.Launch(store.api) as launch:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # run_uv_job calls itself experimental
            job = launch.start(
                store.api.run_uv_job,
                str(script),
                script_args=arguments,
                flavor="cpu-upgrade",
                timeout="15m",
                labels={**jobs.LABEL, "project": project, "run": "narrate", "role": "narrate", **jobs.extra_labels()},
                volumes=[Volume(type="bucket", source=store.bucket, path=project, mount_path="/project")],
            )
        on_progress(f"speaking {len(lines)} line(s), voice {voice.voice}: {job.url}")
        while jobs.is_active(now := store.api.inspect_job(job_id=job.id)):
            time.sleep(2)
    if now.status.stage != "COMPLETED":
        tail = "\n".join(store.api.fetch_job_logs(job_id=job.id, tail=20))
        raise UserError(f"The narration job ended as {now.status.stage}: {now.status.message or ''}\n{tail}")
    files = [film.root / name for name in NARRATED]
    files[0].parent.mkdir(parents=True, exist_ok=True)
    for path in files:
        content = store.read(f"{project}/audio/{path.name}")
        if content is None:
            raise UserError(f"The job wrote no {path.name}: {now.url}")
        path.write_bytes(content)
    spoken = json.loads(files[1].read_text())["lines"]
    return Narration(files, check(spoken, timeline), round(jobs.cost(now, jobs.prices(store.api)), 5))


def check(spoken: list[dict], timeline: Timeline) -> list[dict]:
    """The lines with the shot in which they start, and what does not fit."""
    result = []
    for line, following in zip(spoken, [*spoken[1:], None]):
        clip = timeline.clips[timeline.clip_at(min(int(line["start"] * timeline.fps), timeline.length - 1))]
        notes = []
        if line["end"] > timeline.seconds:
            notes.append(f"cut by the end of the film, {line['end'] - timeline.seconds:.2f} s too long")
        elif (over := line["end"] - clip.end / timeline.fps) > 0.05:
            notes.append(f"ends {over:.2f} s after its shot")
        if line.get("asked") is not None and line["start"] - line["asked"] > 0.01:
            notes.append(f"moved by {line['start'] - line['asked']:.2f} s: the line before was not finished")
        if following and following.get("asked") and following["asked"] < line["end"]:
            notes.append(f"{line['end'] - following['asked']:.2f} s too long for the next line")
        result.append({**line, "shot": clip.shot.id, "note": "; ".join(notes)})
    return result
