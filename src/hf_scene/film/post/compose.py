"""Composes any frame of a film from rendered pictures: shot or transition, then grade, then text, then fades.

A frame depends only on its number, so frames can be composed in any order and by several processes.
"""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from .. import timeline as timeline_module
from ..formats import Format
from ..spec import Film, Text
from ..timeline import FIRST_FRAME, Clip, TextSpan
from . import anchors, legibility
from .easing import smooth
from .grade import Grade
from .text import STYLES, Overlay
from .transitions import TRANSITIONS, Context
from .typeset import bgr

cv2.setNumThreads(1)  # the parallelism is one process per chunk of the film


class FrameSource(Protocol):
    """Where rendered pictures are. `format` is the name of the rendered format, `frame` a scene frame (101 = first)."""

    def frame(self, shot: str, format: str, frame: int) -> Path: ...


class Folder:
    """The plain layout `<root>/<shot>/<format>/<frame>.png`.

    With `hold`, only one frame in `hold` was rendered (an animatic) and it stays on screen until the next.
    """

    def __init__(self, root: Path, hold: int = 1):
        self.root, self.hold = Path(root), hold

    def frame(self, shot: str, format: str, frame: int) -> Path:
        frame = FIRST_FRAME + (frame - FIRST_FRAME) // self.hold * self.hold
        return self.root / shot / format.replace(":", "x") / f"{frame:04d}.png"


class Compositor:
    def __init__(self, film: Film, fmt: Format, source: FrameSource):
        self.film, self.fmt, self.source = film, fmt, source
        self.rendered = film.sources[fmt.name]
        self.timeline = timeline_module.build(film)
        width, height = self.fmt.width, self.fmt.height
        self.grade = Grade(film.grade, width, height, film.seed)
        self.shot_grades = {
            i: Grade(clip.shot.grade, width, height) for i, clip in enumerate(self.timeline.clips) if clip.shot.grade
        }
        self.overlays = {}
        self.load_seconds = 0.0  # CPU time spent reading pictures
        self._cache: OrderedDict[tuple[int, int], np.ndarray] = OrderedDict()

    # --- inputs

    def inputs(self, frame: int) -> list[Path]:
        """The files that must exist before `picture(frame)` can run."""
        clips = self.timeline.clips
        paths = []
        for index, scene_frame in self.timeline.sources(frame):
            shot = clips[index].shot
            paths.append(self.source.frame(shot.id, self.rendered, scene_frame))
        for span in self.timeline.texts:
            if span.start <= frame < span.end and self._shows(span):
                for other in timeline_module.deciding_frames(span, self.film.fps):
                    for index, scene_frame in self.timeline.sources(other):
                        paths.append(self.source.frame(clips[index].shot.id, self.rendered, scene_frame))
        return list(dict.fromkeys(paths))

    def _shows(self, span: TextSpan) -> bool:
        return not span.text.only or self.fmt.name in span.text.only

    def _window(self, clip: Clip, width: int, height: int) -> tuple[int, int, int, int]:
        """The part (x, y, w, h) of a rendered picture that this format shows, around the focus of the shot."""
        aspect = self.fmt.aspect
        w, h = min(width, round(height * aspect)), min(height, round(width / aspect))
        if abs(w - width) <= 2 and abs(h - height) <= 2:
            return 0, 0, width, height
        fx, fy = clip.shot.focus
        x = min(max(round(fx * width - w / 2), 0), width - w)
        y = min(max(round(fy * height - h / 2), 0), height - h)
        return x, y, w, h

    def _load(self, index: int, scene_frame: int) -> np.ndarray:
        clip = self.timeline.clips[index]
        path = self.source.frame(clip.shot.id, self.rendered, scene_frame)
        key = (index, str(path))
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key].copy()
        clock = time.process_time()
        picture = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if picture is None:
            raise FileNotFoundError(f"cannot read the frame {path}")
        x, y, w, h = self._window(clip, picture.shape[1], picture.shape[0])
        picture = picture[y : y + h, x : x + w]
        size = (self.fmt.width, self.fmt.height)
        if (w, h) != size:
            picture = cv2.resize(picture, size, interpolation=cv2.INTER_AREA if w > size[0] else cv2.INTER_CUBIC)
        if index in self.shot_grades:
            picture = self.shot_grades[index].apply(picture, 0)
        self.load_seconds += time.process_time() - clock
        self._cache[key] = picture
        while len(self._cache) > 3:
            self._cache.popitem(last=False)
        return picture.copy()

    def anchor(self, index: int, name: str, scene_frame: int) -> tuple[float, float, float, bool] | None:
        """An anchor of a shot, in fractions of this format even when it is a crop of the rendered one."""
        clip = self.timeline.clips[index]
        path = self.source.frame(clip.shot.id, self.rendered, scene_frame)
        found = anchors.read(path).get(name)
        if found is None:
            return None
        source = self.film.format(self.rendered)
        x, y, w, h = self._window(clip, source.width, source.height)
        px, py = (found[0] * source.width - x) / w, (found[1] * source.height - y) / h
        inside = -0.05 <= px <= 1.05 and -0.05 <= py <= 1.05
        return px, py, found[2] * source.height / h, found[3] and inside

    # --- output

    def picture(self, frame: int) -> np.ndarray:
        """The finished 8-bit BGR picture of one film frame."""
        picture = self.grade.apply(self._base(frame), frame)
        self._draw_texts(picture, frame)
        return self._fade(picture, frame)

    def _base(self, frame: int) -> np.ndarray:
        timeline = self.timeline
        cut = timeline.cut_at(frame)
        loaded = {index: self._load(index, scene_frame) for index, scene_frame in timeline.sources(frame)}
        if cut is None:
            return next(iter(loaded.values()))
        options = cut.transition.options
        colors = {k: bgr(self.film.color(v)) for k, v in options.items() if k == "color" and v}
        context = Context(options, colors, self.film.seed + cut.index, frame, 1 / (cut.end - cut.start + 1))
        if cut.transition.type == "match":
            context.anchors = tuple(
                (found := self.anchor(i, options["anchor"], timeline.clips[i].scene_frame(frame))) and found[:3]
                for i in (cut.index, cut.index + 1)
            )
        elif options.get("anchor"):  # a wipe opens from an object of the next shot, or closes in on one of this shot
            for i in (cut.index + 1, cut.index):
                if found := self.anchor(i, options["anchor"], timeline.clips[i].scene_frame(frame)):
                    context.options = options | {"center": [round(place, 4) for place in found[:2]]}
                    break
        p = cut.progress(frame)
        a, b = loaded.get(cut.index), loaded.get(cut.index + 1)
        if not cut.transition.overlap:  # on the side of the cut whose shot is visible, whatever the rounding
            p = min(p, 0.4999) if b is None else max(p, 0.5)
        return TRANSITIONS[cut.transition.type](a, b, p, context)

    def _draw_texts(self, picture: np.ndarray, frame: int) -> None:
        for number, span in enumerate(self.timeline.texts):
            if not span.start <= frame < span.end or not self._shows(span):
                continue
            if number not in self.overlays:
                self.overlays[number] = self._overlay(span)
            seconds = (frame - span.start) / self.film.fps
            self.overlays[number].draw(picture, seconds, self._anchor_lookup(span, frame))

    def _overlay(self, span: TextSpan) -> Overlay:
        def make(text: Text) -> Overlay:
            return STYLES[text.style](self.film, text, self.fmt, (span.end - span.start) / self.film.fps)

        if not timeline_module.automatic(span.text):
            return make(replace(span.text, color="ink") if span.text.color == "auto" else span.text)
        views = [
            (self.grade.apply(self._base(frame), frame), self._anchor_lookup(span, frame))
            for frame in timeline_module.deciding_frames(span, self.film.fps)
        ]

        def look(text: Text) -> list[legibility.Background]:
            overlay = make(text)
            shade = 0.0 if text.plate else text.shade
            boxes = [(picture, overlay.box(lookup)) for picture, lookup in views]
            found = [legibility.measure(p, box, overlay.opposite, shade) for p, box in boxes if box]
            return [background for background in found if background]

        return make(legibility.choose(self.film, span.text, look))

    def _anchor_lookup(self, span: TextSpan, frame: int):
        """`lookup(name, first=False)`: where an anchor of the text's shot is on this frame, or on the text's first one."""
        index = next((i for i, c in enumerate(self.timeline.clips) if c.shot.id == span.text.shot), None)

        def lookup(name: str, first: bool = False):
            if index is None:
                return None
            clip = self.timeline.clips[index]
            scene_frame = clip.scene_frame(span.start if first else frame)
            return self.anchor(index, name, scene_frame) if scene_frame in clip.scene_frames else None

        return lookup

    def _fade(self, picture: np.ndarray, frame: int) -> np.ndarray:
        film, last = self.film, self.timeline.length - 1
        shown = 1.0
        if film.fade_in:
            shown = min(shown, smooth(frame / (film.fade_in * film.fps)))
        if film.fade_out:
            shown = min(shown, smooth((last - frame) / (film.fade_out * film.fps)))
        if shown >= 1:
            return picture
        color = np.full_like(picture, bgr(film.color(film.fade_color)))
        return cv2.addWeighted(picture, shown, color, 1 - shown, 0)
