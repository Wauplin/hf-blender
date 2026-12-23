"""Chooses the automatic colour and plate of a text from the finished picture behind its words.

The choice is made once per text, from a few frames at its beginning: it must not flicker, nor depend on which process
draws which part of the film.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import cv2
import numpy as np

from ..spec import Film, Text
from .typeset import luminance

SAMPLES = (0.0, 0.7, 1.5)  # seconds after the start of the text
READABLE = 4.5  # contrast ratio of WCAG for small text
READABLE_LARGE = 3.0
BUSY = 12.0  # standard deviation of the grey levels (0..255) under the halo; flat walls have 1 to 6
PLATE = 0.62  # opacity


@dataclass(frozen=True)
class Background:
    """What is behind the words, in relative luminance (0..1), without its extreme 5%."""

    dark: float
    light: float
    busy: float


def sample_frames(start: int, end: int, fps: int) -> list[int]:
    return sorted({min(start + round(seconds * fps), end - 1) for seconds in SAMPLES})


def automatic(text: Text) -> bool:
    return text.style != "end_card" and (text.color == "auto" or text.plate is None)


def measure(picture: np.ndarray, box, color_behind: tuple[int, int, int], shade: float) -> Background | None:
    """`color_behind` and `shade` are the halo which the words will have."""
    height, width = picture.shape[:2]
    x0, y0, x1, y1 = max(int(box[0]), 0), max(int(box[1]), 0), min(int(box[2]) + 1, width), min(int(box[3]) + 1, height)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    grey = cv2.cvtColor(picture[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY).astype(np.float32)
    grey += (sum(color_behind) / 3 - grey) * shade * 0.85
    dark, light = (float(v / 255) ** 2.2 for v in np.percentile(grey, (5, 95)))
    return Background(dark, light, float(grey.std()))


def contrast(color: str, backgrounds: list[Background]) -> float:
    """The worst contrast ratio of a colour over all the backgrounds."""
    own = luminance(color)
    behind = [v for b in backgrounds for v in (b.dark, b.light)]
    return min((max(own, v) + 0.05) / (min(own, v) + 0.05) for v in behind)


def choose(film: Film, text: Text, look) -> Text:
    """A copy of the text with a real colour and plate. `look(text)` measures the backgrounds of that version of it."""
    options = ["ink", "bg"] if text.color == "auto" else [text.color]
    versions = []
    for color in options:
        version = replace(text, color=color, plate=text.plate or 0.0)
        backgrounds = look(version)
        if not backgrounds:  # its point is out of sight
            return version
        versions.append((contrast(film.color(color), backgrounds), max(b.busy for b in backgrounds), version))
    best = versions[0]
    if len(versions) > 1 and best[0] < READABLE_LARGE and versions[1][0] > best[0] * 1.2:
        best = versions[1]
    ratio, busy, version = best
    if text.plate is None and (ratio < READABLE or busy > BUSY):
        version = replace(version, plate=PLATE)
    return version
