"""A song to the exact length of a film, on its own bars, without touching a word.

Whole bars leave from places where nobody sings, so the beats stay regular and the real ending stays. What is kept is a list of pieces
of the original: the times of words and beats follow by arithmetic, to the sample.
"""

from __future__ import annotations

import numpy as np

from hf_blender.audio.beats import BeatGrid
from hf_blender.audio.dsp import SR, n_samples

MARGIN = 0.15  # seconds left alone around each word
JOIN, FADE_IN, FADE_OUT = 0.03, 0.004, 1.5  # seconds
TAIL = 0.4  # seconds: what may be missing of the last sound as it dies away
SILENCE_DB = -38.0  # under the loud parts: the song is over


class Cut:
    """`pieces`: (start, end) in seconds of the original, in order. `length`: seconds of the result."""

    def __init__(self, pieces: list[tuple[float, float]], length: float):
        self.pieces, self.length = pieces, length

    @property
    def joins(self) -> list[float]:
        """Where two pieces meet, in the result."""
        return [round(float(t), 3) for t in np.cumsum([b - a for a, b in self.pieces])[:-1]]

    def place(self, seconds: float) -> float | None:
        """A time of the original in the result; None when it was cut."""
        before = 0.0
        for start, end in self.pieces:
            if start - 1e-6 <= seconds <= end + 1e-6:
                at = before + seconds - start
                return at if at <= self.length + 1e-6 else None
            before += end - start
        return None

    def apply(self, song: np.ndarray, fade: tuple[float, float] | None = None) -> np.ndarray:
        """The audio. `fade`: where the sound goes down and where it is gone, in the result."""
        half = n_samples(JOIN) // 2
        out = np.zeros((n_samples(self.length), 2))
        at = 0.0
        for number, (start, end) in enumerate(self.pieces):
            a, b, to = round(start * SR), min(round(end * SR), len(song)), round(at * SR)
            left = min(half, a, to) if number else 0
            right = min(half, len(song) - b) if number + 1 < len(self.pieces) else 0
            part = song[a - left : b + right].astype(np.float64)
            _ramp(part, 2 * left, start=True)
            _ramp(part, 2 * right, start=False)
            room = out[to - left : to - left + len(part)]
            room += part[: len(room)]
            at += end - start
        out[: n_samples(FADE_IN)] *= np.linspace(0, 1, n_samples(FADE_IN))[:, None]
        if fade:
            first, last = (round(t * SR) for t in fade)
            out[first:last] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, last - first)))[:, None]
            out[last:] = 0
        return out


def _ramp(part: np.ndarray, size: int, start: bool) -> None:
    """Equal power on both sides of a join."""
    if size:
        curve = np.sin(np.linspace(0, np.pi / 2, size))[:, None]
        if start:
            part[:size] *= curve
        else:
            part[-size:] *= curve[::-1]


def sounding(song: np.ndarray) -> tuple[float, float]:
    """Where the sound begins and ends, in seconds."""
    size = SR // 50
    power = (song[: len(song) // size * size].reshape(-1, size, 2) ** 2).mean((1, 2))
    db = 10 * np.log10(power + 1e-12)
    loud = np.flatnonzero(db > np.percentile(db, 95) + SILENCE_DB)
    return (loud[0] / 50, (loud[-1] + 1) / 50) if len(loud) else (0.0, len(song) / SR)


def beginning(grid: BeatGrid, words: list[tuple[float, float]], sound: float) -> float:
    """The first downbeat that is heard, if no more than a bar is lost and no word is. Else the sound itself."""
    first_word = min((start for start, _ in words), default=np.inf) - MARGIN
    bar = 4 * grid.beat_s
    downbeats = [grid.time(beat) for beat in grid.downbeats]
    good = [t for t in downbeats if sound - 0.05 <= t <= min(first_word, sound + bar)]
    return max(0.0, good[0] if good else min(sound, max(0.0, first_word)))


def free_places(grid: BeatGrid, words, start: float, end: float) -> list[tuple[int, int]]:
    """Runs of bars without a word: (first beat, number of bars). The first and the last bar stay."""
    bar = 4 * grid.beat_s
    beats = [b for b in grid.downbeats if start + bar - 0.01 <= grid.time(b) and grid.time(b) + 2 * bar <= end + 0.01]
    runs: list[tuple[int, int]] = []
    for beat in beats:
        a, b = grid.time(beat) - MARGIN, grid.time(beat) + bar + MARGIN
        if any(first < b and last > a for first, last in words):
            continue
        if runs and runs[-1][0] + 4 * runs[-1][1] == beat:
            runs[-1] = (runs[-1][0], runs[-1][1] + 1)
        else:
            runs.append((beat, 1))
    return runs


def choose(grid: BeatGrid, words: list[tuple[float, float]], start: float, end: float, length: float) -> list:
    """The pieces to keep of start..end so that they last `length`, or a little less. `words`: when somebody sings."""
    bar = 4 * grid.beat_s
    missing = int(np.ceil((end - start - length - TAIL) / bar))
    gone = []
    for beat, bars in sorted(free_places(grid, words, start, end), key=lambda run: -run[1]):
        if missing <= 0:
            break
        take = min(bars, missing)
        first = grid.time(beat + 4 * ((bars - take) // 2))
        gone.append((first, first + take * bar))
        missing -= take
    pieces, at = [], start
    for first, last in sorted(gone):
        pieces.append((at, first))
        at = last
    return [*pieces, (at, end)]


def fade_out(cut: Cut, words: list[tuple[float, float]]) -> tuple[float, float]:
    """Where the sound of a song that is longer than its place goes down, and where it is gone: before the first word that would be
    cut in two."""
    placed = [(cut.place(a), cut.place(b)) for a, b in words]
    gone = min((a for a, b in placed if a is not None and b is None), default=cut.length)
    last = max((b for a, b in placed if b is not None and b <= gone), default=0.0)
    return max(min(last, gone - 0.05), gone - FADE_OUT), gone


def fit(song: np.ndarray, grid: BeatGrid, words: list[tuple[float, float]], length: float | None = None):
    """The audio, how it was cut, and facts: joins, ending ("real" or "faded"), quiet_end (seconds of silence after it).
    Without `length` the song keeps its own, to the next whole second."""
    first, last = sounding(song)
    start = beginning(grid, words, first)
    end = max(last, max((end for _, end in words), default=0.0))
    end = min(end, len(song) / SR)
    length = length or float(np.ceil(end - start))
    cut = Cut(choose(grid, words, start, end, length), length)
    used = sum(b - a for a, b in cut.pieces)
    whole = used <= length + TAIL and all(cut.place(end) is not None for _, end in words)
    fade = None if used <= length else (length - TAIL, length) if whole else fade_out(cut, words)
    over = min(fade[1] if fade else length, used)
    facts = {"joins": cut.joins, "ending": "real" if whole else "faded"}
    return cut.apply(song, fade), cut, facts | {"quiet_end": round(float(max(0.0, length - over)), 2)}


def move(grid: BeatGrid, cut: Cut) -> BeatGrid:
    """The beats of the result. Only whole bars left, so one tempo and one phase still hold."""
    start = cut.pieces[0][0]
    offset = (grid.offset - start) % grid.beat_s
    if grid.beat_s - offset < 0.02:
        offset -= grid.beat_s
    skipped = round((start + offset - grid.offset) / grid.beat_s)
    phase = ((grid.downbeats or [0])[0] - skipped) % 4
    out = BeatGrid(grid.bpm, cut.length, round(offset, 4), info={**grid.info, "joins": cut.joins})
    out.downbeats = list(range(phase, len(out.beats), 4))
    return out
