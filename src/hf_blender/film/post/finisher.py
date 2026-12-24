"""Turns rendered frames into the finished files, while the frames are still arriving.

The film is cut into chunks of one second. As soon as every frame of a chunk exists, a process composes and
encodes it: memory stays constant whatever the length, all CPU cores work, and when the last frame lands only the last
chunks are left. Chunks are joined without encoding again.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable
from concurrent.futures import Future, ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np

from ...remote.finish import check_delivery, dark, motion_sheets
from .. import soundtrack, spec
from .. import timeline as timeline_module
from ..encode_presets import PRESETS
from ..formats import Format
from ..shots import FILM_FOLDER, render_name
from ..spec import Film
from ..timeline import FIRST_FRAME, Timeline
from . import encode, typeset
from .compose import Compositor, FrameSource

# One core works on a chunk, so its cost is also the shortest wait after the last frame: about 10 s for 60 megapixels.
CHUNK_SECONDS = 1.0
CHUNK_MEGAPIXELS = 65.0
CONTACT_CELLS = 24


@dataclass(frozen=True)
class Chunk:
    format: str
    shot: str  # the visible one, or the one that comes in during the second half of a transition
    number: int
    frames: range


class Finisher:
    """`poll()` starts every chunk whose frames are there and never blocks; `close()` waits and writes the files.

    `overrides` replace keys of the [film] table of film.toml (a lower resolution for previews). `shots` and `formats`:
    only these.
    """

    def __init__(
        self,
        root: Path,
        source: FrameSource,
        out: Path,
        workers: int | None = None,
        ready: Callable[[Path], bool] = Path.exists,
        shots: list[str] | None = None,
        formats: list[str] | None = None,
        on_shot: Callable[[Path], None] | None = None,
        **overrides,
    ):
        self.root, self.source, self.out, self.ready = Path(root), source, Path(out), ready
        self.film = spec.load(root, **overrides)
        self.timeline = timeline_module.build(self.film)
        self.workers = workers or os.cpu_count() or 2
        self.parts = self.out / ".parts"
        self.parts.mkdir(parents=True, exist_ok=True)
        self.formats = [f for f in self.film.formats if not formats or f.name in formats]
        self.shown = timeline_module.parts(self.timeline, shots)
        self.length = sum(map(len, self.shown))
        self.seconds = self.length / self.film.fps
        frames = [frame for part in self.shown for frame in part]
        self.thumbnail = self.timeline.thumbnail
        if self.thumbnail not in frames:
            self.thumbnail = frames[len(frames) // 2]
        pixels = max(f.width * f.height for f in self.formats) / 1e6
        size = max(int(min(self.film.fps * CHUNK_SECONDS, CHUNK_MEGAPIXELS / pixels)), 4)
        # A chunk never crosses a cut, so that a finished shot has its own video before the film ends.
        inside = lambda part, clip: part[max(clip.start - part.start, 0) : max(clip.end - part.start, 0)]  # noqa: E731
        pieces = [(clip.shot.id, inside(part, clip)) for part in self.shown for clip in self.timeline.clips]
        ranges = [(shot, piece[a : a + size]) for shot, piece in pieces for a in range(0, len(piece), size)]
        self.waiting = [Chunk(f.name, shot, i, r) for i, (shot, r) in enumerate(ranges) for f in self.formats]
        self.on_shot = on_shot  # called with out/shots/<shot>.mp4, small and silent, as soon as the shot is there
        self.unseen = list(dict.fromkeys(shot for shot, _ in ranges)) if on_shot else []
        self.compositors = {f.name: Compositor(self.film, f, source) for f in self.formats}
        self.contact = [frame for frame in contact_frames(self.timeline) if frame in frames]
        # Processes are spawned: a fork of the coordinator would inherit its threads and locks.
        self.pool = ProcessPoolExecutor(self.workers, get_context("spawn"), _start, (str(root), source, overrides))
        self.running: dict[Chunk, Future] = {}
        self.sound = self.pool.submit(_make_sound, str(self.parts / "sound.wav"), self.shown if shots else [])
        self.started = time.monotonic()
        self.last_ready = self.started

    def poll(self) -> int:
        """Starts the chunks that became complete. Returns how many still wait for frames."""
        for future in self.running.values():
            if future.done():
                future.result()  # raises the error of a failed chunk at once
        still = []
        for chunk in self.waiting:
            if all(self.ready(p) for f in chunk.frames for p in self.compositors[chunk.format].inputs(f)):
                wanted = {f for f in chunk.frames if f in self.contact or f == self.thumbnail}
                arguments = (chunk, str(self.parts), tuple(self._outputs()), sorted(wanted), self.thumbnail)
                self.running[chunk] = self.pool.submit(_make_chunk, *arguments)
                self.last_ready = time.monotonic()
            else:
                still.append(chunk)
        self.waiting = still
        self._show_shots()
        return len(still)

    def _show_shots(self) -> None:
        main = self.formats[0]
        for shot in list(self.unseen):
            mine = [chunk for chunk in (*self.waiting, *self.running) if (chunk.shot, chunk.format) == (shot, main.name)]
            if all(chunk in self.running and self.running[chunk].done() for chunk in mine):
                self.unseen.remove(shot)
                (self.out / "shots").mkdir(exist_ok=True)
                target = self.out / "shots" / f"{shot}.mp4"
                chunks = [self.parts / f"{main.slug}-preview-{n:05d}.mp4" for n in sorted(chunk.number for chunk in mine)]
                encode.join(chunks, target, 0, None, "")
                self.on_shot(target)

    def behind_contact(self) -> dict[str, Path]:
        """The rendered frames, before fades and texts, that the contact sheet shows."""
        compositor = self.compositors[self.formats[0].name]
        paths = [path for frame in self.contact for path in compositor.inputs(frame)]
        return {f"{path.parent.name} frame {int(path.stem)}": path for path in paths}

    def close(self) -> dict:
        """Waits for the chunks, writes every output and returns a JSON report with the measured cost."""
        if self.poll():
            missing = self.missing()
            self.pool.shutdown(cancel_futures=True)
            raise RuntimeError(f"{len(missing)} rendered frames are missing, first: {missing[0]}")
        stats = [future.result() for future in self.running.values()]
        self._show_shots()
        self.audio = self.sound.result()
        self.pool.shutdown()
        chunks_done = time.monotonic()
        with ThreadPoolExecutor() as pool:
            files = [file for made in pool.map(self._deliver, self.formats) for file in made]
        frames = sum(s["frames"] for s in stats)
        report = {
            "frames": self.length,
            "seconds": round(self.seconds, 3),
            "formats": {f.name: self.film.sources[f.name] for f in self.formats},
            "files": files,
            "post": {
                "wall_seconds": round(time.monotonic() - self.started, 2),
                "seconds_after_last_frame": round(time.monotonic() - self.last_ready, 2),
                "delivery_seconds": round(time.monotonic() - chunks_done, 2),
                "workers": self.workers,
                "cpu_ms_per_frame": {
                    k: round(1000 * sum(s[k] for s in stats) / frames, 1) for k in ("load", "compose", "encode")
                },
            },
        }
        (self.out / "post.json").write_text(json.dumps(report, indent=1))
        shutil.rmtree(self.parts)
        return report

    def missing(self) -> list[str]:
        paths = {str(p) for c in self.waiting for f in c.frames for p in self.compositors[c.format].inputs(f)}
        return sorted(p for p in paths if not self.ready(Path(p)))

    def _outputs(self) -> list[str]:
        return list(dict.fromkeys([*self.film.outputs, "preview"]))  # the preview also feeds the GIF

    def _deliver(self, fmt: Format) -> list[str]:
        """The first format gets plain names (film.mp4), the others carry theirs (film-9x16.mp4)."""
        suffix = "" if fmt is self.film.formats[0] else f"-{fmt.slug}"
        files = []
        for i, name in enumerate(self._outputs()):
            chunks = sorted(self.parts.glob(f"{fmt.slug}-{name}-*.mp4"))
            stem = "film" if i == 0 else name
            encode.join(
                chunks, self.out / f"{stem}{suffix}.mp4", self.seconds, self.audio, PRESETS[name].audio
            )
            files.append(f"{stem}{suffix}.mp4")
        poster = cv2.imread(str(self.parts / f"{fmt.slug}-{self.thumbnail:06d}.png"))
        cv2.imwrite(str(self.out / f"poster{suffix}.jpg"), poster, [cv2.IMWRITE_JPEG_QUALITY, 92])
        cells = [(f, cv2.imread(str(self.parts / f"{fmt.slug}-{f:06d}.jpg"))) for f in self.contact]
        sheet = contact_sheet(self.film, self.timeline, cells)
        cv2.imwrite(str(self.out / f"contact{suffix}.jpg"), sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
        starts, before = {clip.start for clip in self.timeline.clips}, 0
        cuts = []
        for part in self.shown:
            cuts += [(before + frame - part.start) / self.film.fps for frame in part if frame in starts]
            before += len(part)
        ranges = encode.highlights([cut for cut in cuts if cut], self.seconds)
        preview = self.out / ("film" if self._outputs()[0] == "preview" else "preview")
        preview = preview.with_name(f"{preview.name}{suffix}.mp4")
        if fmt is self.formats[0]:
            motion_sheets(preview, self.out)
        width = 560 if fmt.aspect >= 1 else 320
        with ThreadPoolExecutor() as pool:  # ffmpeg does the work
            list(
                pool.map(
                    lambda e: encode.loop(preview, self.out / f"preview{suffix}.{e}", ranges, width), ("gif", "webp")
                )
            )
        return [
            *files,
            *(
                f"{n}{suffix}.{e}"
                for n, e in (("poster", "jpg"), ("contact", "jpg"), ("preview", "gif"), ("preview", "webp"))
            ),
        ]


# --- the finish step of a render run ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class RunFrames:
    """Where the coordinator keeps the frames of a run: `<root>/<render shot>/<frame>.png`."""

    root: Path
    names: dict[tuple[str, str], str]  # (shot, format) -> name of the render shot
    shifts: dict[str, int]  # shot -> what a .blend adds to scene frames
    step: int = 1

    def frame(self, shot: str, format: str, frame: int) -> Path:
        frame = FIRST_FRAME + (frame - FIRST_FRAME) // self.step * self.step + self.shifts.get(shot, 0)
        return self.root / self.names[shot, format] / f"{frame:04d}.png"


def _open(context) -> tuple[Path, dict, Film, RunFrames]:
    root = context.run_folder / FILM_FOLDER
    overrides = context.params.get("overrides", {})
    film = spec.load(root, **overrides)
    source = RunFrames(
        root=context.frames_folder,
        names={(s.id, f): render_name(film, s.id, f) for s in film.shots for f in set(film.sources.values())},
        shifts={s.id: s.first - FIRST_FRAME for s in film.shots},
        step=context.params.get("step", 1),
    )
    return root, overrides, film, source


def stills(context) -> dict:
    """Single frames of the film with transitions, grade and texts, as JPG files."""
    _, _, film, source = _open(context)
    timeline, images, frames = timeline_module.build(film), [], {}
    for frame in context.params["frames"]:
        for name in context.params["formats"]:
            compositor = Compositor(film, film.format(name), source)
            for path in compositor.inputs(frame):
                context.frame(path.parent.name, int(path.stem))  # waits for it
                frames[f"{path.parent.name} frame {int(path.stem)}"] = path
            shot = timeline.clips[timeline.clip_at(frame)].shot.id
            images.append(f"{frame / film.fps:05.2f}s-{shot}-{film.format(name).slug}.jpg")
            cv2.imwrite(str(context.out / images[-1]), compositor.picture(frame), [cv2.IMWRITE_JPEG_QUALITY, 93])
    return {"images": images, "warnings": dark(frames)}


def finish(context) -> dict:
    """Called by the coordinator (`hf_blender.remote.finish.FinishContext`) when the run starts."""
    root, overrides, film, source = _open(context)
    # One core stays free for the coordinator, which receives the frames.
    workers = max((os.cpu_count() or 2) - 1, 1)
    chosen = {key: context.params.get(key) for key in ("shots", "formats")}
    if source.step == 1:  # for a length that the laptop could not read; an animatic may come before its music
        soundtrack.check(film, timeline_module.build(film), in_job=True)


    def show(video: Path) -> None:
        (context.run_folder / "out" / "shots").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(video, context.run_folder / "out" / "shots" / video.name)

    on_shot = show if context.job.get("publish") == "film" else None
    finisher = Finisher(root, source, context.out, workers, on_shot=on_shot, **chosen, **overrides)
    seen = 0
    while finisher.poll():
        seen = context.wait_for_more(seen)
    report = finisher.close()
    context.log("post", json.dumps(report["post"]))
    report["warnings"] = dark(finisher.behind_contact())
    if source.step == 1:  # an animatic repeats frames on purpose
        report["check"] = _check(film, context.out / report["files"][0], report["frames"], bool(chosen["shots"]))
    motion = [path.name for path in sorted(context.out.glob("motion-*.jpg"))]
    return {"video": report["files"][0], "audio": bool(finisher.audio), "motion": motion, **report}


def _check(film: Film, video: Path, frames: int, partial: bool) -> dict:
    """The delivery check of the render layer, without the dark frames that its fades and dips ask for."""
    check = check_delivery(video, frames, film.fps)
    if partial:  # its frames have other numbers than those of the film
        return check
    first, last = film.fade_in * film.fps, frames - film.fade_out * film.fps
    dips = [range(c.start, c.end) for c in timeline_module.build(film).cuts if c.transition.type == "dip"]
    check["black_frames"] = [  # numbered from 1
        n for n in check["black_frames"] if first < n <= last and not any(n - 1 in dip for dip in dips)
    ]
    if not check["black_frames"]:
        check["problems"] = [p for p in check["problems"] if "black frames" not in p]
    return {**check, "ok": not check["problems"]}


# --- in the worker processes ------------------------------------------------------------------------------------------

_worker: dict = {}


def _start(root: str, source: FrameSource, overrides: dict) -> None:
    _worker.update(film=spec.load(root, **overrides), source=source, compositors={})


def _make_sound(out: str, shown: list[range]) -> Path | None:
    """`shown`: keeps only the sound of these film frames."""
    film = _worker["film"]
    sound = soundtrack.mix(film, timeline_module.build(film), Path(out))
    if sound and shown:
        import soundfile

        samples, rate = soundfile.read(sound, always_2d=True)
        pieces = [samples[round(p.start / film.fps * rate) : round(p.stop / film.fps * rate)] for p in shown]
        soundfile.write(sound, np.concatenate(pieces), rate, subtype="PCM_24")
    return sound


def _make_chunk(chunk: Chunk, parts: str, outputs: tuple[str, ...], stills: list[int], thumbnail: int) -> dict:
    film, compositors = _worker["film"], _worker["compositors"]
    if chunk.format not in compositors:
        compositors[chunk.format] = Compositor(film, film.format(chunk.format), _worker["source"])
    compositor = compositors[chunk.format]
    fmt = compositor.fmt
    paths = {name: Path(parts) / f"{fmt.slug}-{name}-{chunk.number:05d}.mp4" for name in outputs}
    writer = encode.ChunkWriter(fmt, film.fps, paths)
    clock, load_before = time.process_time(), compositor.load_seconds
    for frame in chunk.frames:
        picture = compositor.picture(frame)
        writer.write(picture)
        if frame in stills:
            name = Path(parts) / f"{fmt.slug}-{frame:06d}"
            if frame == thumbnail:
                cv2.imwrite(f"{name}.png", picture)
            cell = cv2.resize(picture, _cell_size(fmt), interpolation=cv2.INTER_AREA)
            cv2.imwrite(f"{name}.jpg", cell, [cv2.IMWRITE_JPEG_QUALITY, 92])
    own = time.process_time() - clock
    before = os.times()
    writer.close()
    after = os.times()  # the CPU time of the ended ffmpeg shows up in the children of this process
    load = compositor.load_seconds - load_before
    encoding = after.children_user + after.children_system - before.children_user - before.children_system
    return {"frames": len(chunk.frames), "load": load, "compose": own - load, "encode": encoding}


# --- contact sheet ----------------------------------------------------------------------------------------------------


def _cell_size(fmt: Format) -> tuple[int, int]:
    width = 440 if fmt.aspect >= 1.2 else 300 if fmt.aspect >= 0.8 else 220
    return width, round(width / fmt.aspect)


def contact_frames(timeline: Timeline, cells: int = CONTACT_CELLS) -> list[int]:
    """Frames that tell the film: the middle of each transition, and frames spread over each shot by its length."""
    frames = {cut.at for cut in timeline.cuts}
    room = max(cells - len(frames), len(timeline.clips))
    for clip in timeline.clips:
        count = max(round(room * clip.length / timeline.length), 1)
        frames |= {clip.start + int(clip.length * (i + 0.5) / count) for i in range(count)}
    return sorted(frames)


def contact_sheet(film: Film, timeline: Timeline, cells: list[tuple[int, np.ndarray]]) -> np.ndarray:
    """A grid of frames with their time and shot, readable at a glance."""
    height, width = cells[0][1].shape[:2]
    columns = max(1880 // (width + 16), 1)
    label = typeset.Face.named("JetBrains Mono", 15, 500)
    gap, caption = 16, 30
    rows = -(-len(cells) // columns)
    sheet = np.full((rows * (height + caption + gap) + gap, columns * (width + gap) + gap, 3), 24, np.uint8)
    cuts = {cut.at: cut.transition.type for cut in timeline.cuts}
    for i, (frame, cell) in enumerate(cells):
        x = gap + i % columns * (width + gap)
        y = gap + i // columns * (height + caption + gap)
        sheet[y : y + height, x : x + width] = cell
        shot = timeline.clips[timeline.clip_at(frame)].shot.id
        text = f"{frame / film.fps:6.2f}s  {shot}" + (f"  [{cuts[frame]}]" if frame in cuts else "")
        color = (110, 190, 255) if frame in cuts else (205, 205, 205)
        typeset.draw(sheet, typeset.word_sprite(text.strip(), label, x, y + height + 20, color))
    return sheet
