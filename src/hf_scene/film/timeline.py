"""Timeline maths: where each shot, transition and text falls, in whole frames.

Vocabulary: film frames count from 0. A shot occupies [start, end) of the film. Its scene frames follow the habit of
visual effects studios: the first visible frame is always FIRST_FRAME (101), so that handle frames (extra frames rendered
before and after for a transition) have positive numbers, and a longer transition never moves the animation.

Shots keep their place on the beat: a transition is centred on the cut and is paid with handles, it does not shorten
the film.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import catalog
from .spec import Film, FilmError, Shot, Sound, Text, Transition

FIRST_FRAME = 101


@dataclass(frozen=True)
class Clip:
    """A shot placed on the timeline."""

    shot: Shot
    start: int
    end: int
    head: int = 0  # handle frames before `start`
    tail: int = 0  # handle frames from `end`

    @property
    def length(self) -> int:
        return self.end - self.start

    def scene_frame(self, film_frame: int) -> int:
        return FIRST_FRAME + film_frame - self.start

    @property
    def scene_frames(self) -> range:
        """Every frame to render, handles included."""
        return range(FIRST_FRAME - self.head, FIRST_FRAME + self.length + self.tail)


@dataclass(frozen=True)
class Cut:
    """The transition from clip `index` to the next: film frames [start, end) around `at`."""

    index: int
    at: int
    start: int
    end: int
    transition: Transition

    def progress(self, frame: int) -> float:
        """0 on the last clean frame before the transition, 1 on the first clean one after it."""
        return (frame - self.start + 1) / (self.end - self.start + 1)


@dataclass(frozen=True)
class TextSpan:
    text: Text
    start: int
    end: int


def automatic(text: Text) -> bool:
    """The colour or the plate of the text is chosen from the pictures behind it, see post/legibility.py."""
    return text.style != "end_card" and (text.color == "auto" or text.plate is None)


SAMPLES = (0.0, 0.7, 1.5)  # seconds after the start of the text


def deciding_frames(span: TextSpan, fps: int) -> list[int]:
    """The film frames from which a text chooses its colour, its plate, or the side of a callout."""
    if automatic(span.text):
        return sorted({min(span.start + round(seconds * fps), span.end - 1) for seconds in SAMPLES})
    return [span.start] if span.text.options.get("anchor") else []


@dataclass(frozen=True)
class Timeline:
    fps: int
    clips: list[Clip]
    cuts: list[Cut]
    texts: list[TextSpan]
    thumbnail: int
    sounds: list[tuple[Sound, float]]  # with their second in the film

    @property
    def length(self) -> int:
        return self.clips[-1].end

    @property
    def seconds(self) -> float:
        return self.length / self.fps

    def clip_at(self, frame: int) -> int:
        return next(i for i, clip in enumerate(self.clips) if frame < clip.end)

    def cut_at(self, frame: int) -> Cut | None:
        return next((c for c in self.cuts if c.start <= frame < c.end), None)

    def sources(self, frame: int) -> list[tuple[int, int]]:
        """The rendered pictures which film frame `frame` needs, as (clip index, scene frame)."""
        cut = self.cut_at(frame)
        if cut and cut.transition.overlap:
            return [(i, self.clips[i].scene_frame(frame)) for i in (cut.index, cut.index + 1)]
        index = self.clip_at(frame)
        sources = [(index, self.clips[index].scene_frame(frame))]
        if cut and frame >= cut.at and cut.transition.holds:
            sources.insert(0, (cut.index, self.clips[cut.index].scene_frame(cut.at - 1)))
        return sources


def parts(timeline: Timeline, shots: list[str] | None) -> list[range]:
    """The film frames of some shots, as few ranges as possible. All of them by default."""
    if not shots:
        return [range(timeline.length)]
    found: list[range] = []
    for clip in timeline.clips:
        if clip.shot.id not in shots:
            continue
        if found and found[-1].stop == clip.start:
            found[-1] = range(found[-1].start, clip.end)
        else:
            found.append(range(clip.start, clip.end))
    return found


def build(film: Film) -> Timeline:
    fps, problems = film.fps, []

    def advance(start: float, amount) -> float:
        if amount.unit == "b":
            return film.beats.advance(start, amount.value)
        return start + (amount.value if amount.unit == "s" else amount.value / fps)

    # Places are kept in seconds and rounded once per boundary, so rounding never adds up along the film.
    edges = [0.0]
    for shot in film.shots:
        edges.append(advance(edges[-1], shot.duration))
    bounds = [round(edge * fps) for edge in edges]

    cuts = []
    for index, shot in enumerate(film.shots[:-1]):
        at = bounds[index + 1]
        length = round((advance(edges[index + 1], shot.transition.duration) - edges[index + 1]) * fps)
        if length > 0 and shot.transition.type != "cut":
            before = length - length // 2
            cuts.append(Cut(index, at, at - before, at - before + length, shot.transition))
    if film.shots[-1].transition.type != "cut":
        problems.append(
            f'[[shot]] "{film.shots[-1].id}" is the last one, its transition leads nowhere; use fade_out in [film]'
        )

    clips = []
    for index, shot in enumerate(film.shots):
        start, end = bounds[index], bounds[index + 1]
        if end <= start:
            problems.append(f'[[shot]] "{shot.id}" lasts {shot.duration}, less than one frame at {fps} fps')
        into = next((c for c in cuts if c.index == index - 1), None)
        out = next((c for c in cuts if c.index == index), None)
        if (into.end if into else start) > (out.start if out else end):
            problems.append(f'[[shot]] "{shot.id}" is too short: its two transitions overlap')
        head = start - into.start if into and into.transition.overlap else 0
        tail = out.end - end if out and out.transition.overlap else 0
        if head >= FIRST_FRAME:
            problems.append(
                f'[[shot]] "{shot.id}": the transition into it may take at most {2 * FIRST_FRAME - 2} frames'
            )
        clips.append(Clip(shot, start, end, head, tail))

    spans = []
    for number, text in enumerate(film.texts, 1):
        index = next((i for i, s in enumerate(film.shots) if s.id == text.shot), None)
        origin = 0.0 if index is None else edges[index]
        limit = edges[-1] if index is None else edges[index + 1]
        if out := next((c for c in cuts if c.index == index), None):
            limit = out.start / fps  # words are gone before the transition starts
        start = advance(origin, text.at)
        usual = catalog.TEXT_STYLES[text.style].duration
        if text.duration:
            end = advance(start, text.duration)
        else:
            end = min(start + usual, limit) if usual else limit
        first, last = round(start * fps), min(round(end * fps), bounds[-1])
        if last <= first:
            problems.append(f"[[text]] {number} {text.text[:30]!r} starts after its end ({start:.2f} s to {end:.2f} s)")
        spans.append(TextSpan(text, first, last))

    sounds = []
    for number, sound in enumerate(film.sounds, 1):
        index = next((i for i, s in enumerate(film.shots) if s.id == sound.shot), None)
        at = advance(0.0 if index is None else edges[index], sound.at)
        if not 0 <= at < edges[-1]:
            problems.append(f"[[sound]] {number} is at {at:.2f} s, outside of the film ({edges[-1]:.2f} s)")
        sounds.append((sound, at))

    if problems:
        raise FilmError(film.root / "film.toml", problems)
    thumb = bounds[-1] // 3 if film.thumbnail is None else round(advance(0.0, film.thumbnail) * fps)
    return Timeline(fps, clips, cuts, spans, min(max(thumb, 0), bounds[-1] - 1), sounds)
