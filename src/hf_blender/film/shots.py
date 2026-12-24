"""From a film to what must be rendered: one render shot per film shot and per rendered aspect ratio.

What a shot script receives decides its hash, hence what is paid again after a change. So a script gets only the parts
of the film that it mentions: a new title font re-renders the shots with 3D text, not the others.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from ..spec import Finish, RenderJob, Settings
from ..spec import Shot as RenderShot
from . import timeline as timeline_module
from .encode_presets import PRESETS
from .spec import Film, FilmError, Shot
from .timeline import FIRST_FRAME, Timeline

FINISH = "hf_blender.film.post.finisher:finish"
STILLS = "hf_blender.film.post.finisher:stills"
FILM_FOLDER = "film"  # copy of the film in the folder of the run
CONTEXT = "hf_blender.film.runtime:context"
# CPU seconds of post per megapixel: reading a frame and giving it its look, then each encode.
LOOK_CPU, ENCODE_CPU = 0.06, 0.08
LAST_SECONDS = 12.0  # the last chunk, joining the chunks, the animated previews
WIDE = 2 * FIRST_FRAME  # range given to the renderer around the visible frames; only the needed ones are rendered


def render_name(film: Film, shot_id: str, format: str) -> str:
    """Name of the render shot. The first rendered format keeps the plain name."""
    main = film.sources[film.formats[0].name]
    return shot_id if format == main else f"{shot_id}-{format.replace(':', 'x')}"


def render_shots(film: Film, step: int = 1, preview: bool = False) -> list[RenderShot]:
    """`step` renders one frame in `step`, for animatics. `preview` leaves out what only costs time (motion blur)."""
    timeline = timeline_module.build(film)
    shots = []
    for name in dict.fromkeys(film.sources.values()):
        fmt = film.format(name)
        for index, clip in enumerate(timeline.clips):
            shot = clip.shot
            settings = Settings(width=fmt.width, height=fmt.height, fps=film.fps)
            if film.engine != "cycles":  # the default stays out of the hash
                settings.engine = film.engine
            frames = sorted({FIRST_FRAME + (f - FIRST_FRAME) // step * step for f in clip.scene_frames})
            common = {"name": render_name(film, shot.id, name), "settings": settings}
            if shot.blend:
                shift = shot.blend_start - FIRST_FRAME
                if frames[0] + shift < 0:
                    raise FilmError(
                        film.root / "film.toml",
                        [f'[[shot]] "{shot.id}": its transition needs {clip.head} frames before blend_start = '
                         f"{shot.blend_start}; start later in the .blend or use a transition without overlap"],
                    )  # fmt: skip
                shots.append(
                    RenderShot(
                        film.root / shot.blend,
                        frames=(frames[0] + shift, frames[-1] + shift),
                        only=[f + shift for f in frames],
                        camera=shot.camera,
                        **common,
                    )
                )
                continue
            # The range is fixed by the visible part alone: a longer transition adds frames and changes no hash.
            wide = (1, FIRST_FRAME + clip.length + WIDE)
            params = {"film": script_context(film, timeline, index) | ({"preview": True} if preview else {})}
            assets = [film.root / a for a in params["film"]["assets"]]
            assets += helpers(film.root / shot.script)
            shots.append(
                RenderShot(
                    film.root / shot.script,
                    frames=wide,
                    only=frames,
                    assets=assets,
                    context=CONTEXT,
                    params=params,
                    **common,
                )
            )
    return shots


def script_context(film: Film, timeline: Timeline, index: int) -> dict:
    """The JSON behind `ctx` (see runtime.py)."""
    clip = timeline.clips[index]
    shot: Shot = clip.shot
    script = film.root / shot.script
    source = "\n".join(p.read_text() for p in [script, *helpers(script)])
    context = {
        "shot": shot.id,
        "frames": clip.length,
        "seed": film.seed,
        "quality": shot.quality or film.quality,
        "params": shot.params,
        "assets": used_assets(film.root, source),
    }
    if re.search(r"\b(palette|color)\b", source):
        context["palette"] = film.palette
    if re.search(r"\bfont\b", source):
        context["fonts"] = film.fonts
    if re.search(r"\bbeats?\b", source):
        context["beats"] = beat_frames(film, clip.start, clip.length)
    return context


def beat_frames(film: Film, start: int, length: int) -> list[int]:
    """Scene frames of the beats between the start and the end of a shot."""
    if film.beats is None:
        return []
    first = int(film.beats.beat(start / film.fps)) - 1
    frames = []
    for beat in range(first, first + 10_000):
        frame = round(film.beats.seconds(beat) * film.fps) - start
        if frame >= length:
            break
        if frame >= 0:
            frames.append(FIRST_FRAME + frame)
    return frames


def helpers(script: Path) -> list[Path]:
    """Python files of the shots/ folder that a script imports, directly or not."""
    found: list[Path] = []
    waiting = [script]
    while waiting:
        try:
            tree = ast.parse(waiting.pop().read_text())
        except SyntaxError as error:
            raise FilmError(script, [f"line {error.lineno}: {error.msg}"]) from None
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {alias.name.partition(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module.partition(".")[0])
        for name in sorted(names):
            path = script.parent / f"{name}.py"
            if path.is_file() and path not in (script, *found):
                found.append(path)
                waiting.append(path)
    return found


def used_assets(root: Path, source: str) -> list[str]:
    """Files of assets/ which the source names, or all of them when it uses ctx.asset() with a computed name."""
    folder = root / "assets"
    files = sorted(p for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
    if not re.search(r"\basset\b", source):
        return []
    named = [p for p in files if p.name in source]
    computed = re.search(r"\basset\(\s*(?![\"'])", source)
    return [str(p.relative_to(root)) for p in (files if computed or not named else named)]


def render_job(
    film: Film, project: str, step: int = 1, overrides: dict | None = None, preview: bool = False, **options
) -> RenderJob:
    """The complete job for the render layer. `options` go to RenderJob (fleet, timeout, slug, settings...).

    `overrides` are the ones that `film` was loaded with. `preview` leaves out what only costs time (motion blur).
    """
    skipped = {"runs", "out", "__pycache__"}
    files = {}
    for path in sorted(film.root.rglob("*")):
        parts = path.relative_to(film.root).parts
        if path.is_file() and not skipped & set(parts) and not any(p.startswith(".") for p in parts):
            files["/".join((FILM_FOLDER, *parts))] = path
    finish = Finish(FINISH, {"step": step, "overrides": overrides or {}}, *post_seconds(film))
    shots = render_shots(film, step, preview=preview)
    return RenderJob(project=project, shots=shots, finish=finish, files=files, **options)


def post_seconds(film: Film) -> tuple[float, float]:
    """(CPU seconds of post for the whole film, seconds after the last frame), from benchmarks/data/film_post.json and real films."""
    per_frame = 0.0
    for fmt in film.formats:
        megapixels = fmt.width * fmt.height / 1e6
        per_frame += LOOK_CPU * megapixels
        for name in film.outputs:
            limit = PRESETS[name].max_short_side or 10**6
            per_frame += ENCODE_CPU * megapixels * min(1.0, limit / min(fmt.width, fmt.height)) ** 2
    return round(per_frame * timeline_module.build(film).length, 1), LAST_SECONDS


def still_job(film: Film, project: str, frames: list[int], formats: list[str] | None, overrides: dict, **options):
    """A job that renders only what the film frames `frames` need, and finishes these pictures."""
    timeline, wanted = timeline_module.build(film), {}
    formats = formats or [f.name for f in film.formats]
    for frame in frames:
        needs = timeline.sources(frame)
        for span in timeline.texts:
            if span.start <= frame < span.end:
                for other in timeline_module.deciding_frames(span, film.fps):
                    needs += timeline.sources(other)
        for index, scene_frame in needs:
            shot = timeline.clips[index].shot
            shift = shot.blend_start - FIRST_FRAME if shot.blend else 0
            for source in {film.sources[name] for name in formats}:
                wanted.setdefault(render_name(film, shot.id, source), set()).add(scene_frame + shift)
    job = render_job(film, project, overrides=overrides, **options)
    job.shots = [shot for shot in render_shots(film) if shot.name in wanted]
    for shot in job.shots:
        shot.only = sorted(wanted[shot.name])
    job.finish = Finish(STILLS, {"overrides": overrides, "frames": frames, "formats": formats})
    return job
