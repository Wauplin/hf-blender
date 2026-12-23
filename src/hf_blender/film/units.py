"""Times in film.toml: seconds by default, or a string with a unit. Pure Python, no dependency.

`2`, `2.5`, `"2.5s"` are seconds, `"8b"` is beats, `"12f"` is frames.
"""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

_TIME = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(s|b|f|beats?|frames?|seconds?)?\s*$")


@dataclass(frozen=True)
class Time:
    value: float
    unit: str = "s"  # s, b or f

    @classmethod
    def parse(cls, raw: float | int | str | Time) -> Time:
        if isinstance(raw, Time):
            return raw
        if isinstance(raw, bool):
            raise ValueError("expected a time, got a boolean")
        if isinstance(raw, (int, float)):
            return cls(float(raw))
        match = _TIME.match(raw)
        if not match:
            raise ValueError(f'cannot read the time {raw!r}: use 2.5 (seconds), "8b" (beats) or "12f" (frames)')
        return cls(float(match[1]), (match[2] or "s")[0])

    def __str__(self) -> str:
        return f"{self.value:g}{self.unit}"


@dataclass(frozen=True)
class BeatGrid:
    """Maps beats to seconds, from a constant tempo or from the measured beat list of a track.

    Beats count from 0. Outside the measured list the grid continues at the tempo of its nearest beat.
    """

    times: tuple[float, ...]

    @classmethod
    def constant(cls, bpm: float, offset: float = 0.0) -> BeatGrid:
        return cls((offset, offset + 60.0 / bpm))

    @classmethod
    def load(cls, path: Path) -> BeatGrid:
        """Reads `{"beats": [seconds, ...]}`, `{"bpm": 120, "offset": 0}` or a plain list of seconds."""
        data = json.loads(Path(path).read_text())
        if isinstance(data, dict) and not data.get("beats"):
            if "bpm" not in data:
                raise ValueError(f'{path}: expected "beats" (a list of seconds) or "bpm"')
            return cls.constant(float(data["bpm"]), float(data.get("offset", 0.0)))
        beats = data["beats"] if isinstance(data, dict) else data
        times = [float(b["time"] if isinstance(b, dict) else b) for b in beats]
        if len(times) < 2 or any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError(f"{path}: beats must be at least 2 increasing times in seconds")
        return cls(tuple(times))

    def seconds(self, beat: float) -> float:
        index = min(max(int(beat // 1), 0), len(self.times) - 2)
        start, end = self.times[index], self.times[index + 1]
        return start + (beat - index) * (end - start)

    def beat(self, seconds: float) -> float:
        index = min(max(bisect_right(self.times, seconds) - 1, 0), len(self.times) - 2)
        start, end = self.times[index], self.times[index + 1]
        return index + (seconds - start) / (end - start)

    def advance(self, start: float, beats: float) -> float:
        """The time `beats` after `start` (seconds). A whole number of beats always lands on a beat."""
        end = self.beat(start) + beats
        return self.seconds(round(end) if beats == int(beats) else end)
