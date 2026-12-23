"""Aspect ratios: output sizes, safe areas, and which format can be cut out of another one's frames."""

from __future__ import annotations

import re
from dataclasses import dataclass

RESOLUTIONS = {"360p": 360, "480p": 480, "540p": 540, "720p": 720, "1080p": 1080, "1440p": 1440, "4k": 2160}


@dataclass(frozen=True)
class SafeArea:
    """Margins where text must not go, as fractions of the frame."""

    left: float
    top: float
    right: float
    bottom: float


# Vertical video is covered by the interface of the platforms (caption, buttons on the right, header).
VERTICAL_SAFE = SafeArea(left=0.07, top=0.12, right=0.13, bottom=0.20)
PLAIN_SAFE = SafeArea(left=0.06, top=0.07, right=0.06, bottom=0.07)


def _even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


@dataclass(frozen=True)
class Format:
    """One exported aspect ratio, named like "16:9"."""

    name: str
    width: int
    height: int

    @classmethod
    def make(cls, name: str, short_side: int) -> Format:
        match = re.fullmatch(r"(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)", name)
        if not match or 0 in (float(match[1]), float(match[2])):
            raise ValueError(f'cannot read the format {name!r}: write it like "16:9", "9:16", "1:1" or "4:5"')
        ratio = float(match[1]) / float(match[2])
        if ratio >= 1:
            return cls(name, _even(short_side * ratio), _even(short_side))
        return cls(name, _even(short_side), _even(short_side / ratio))

    @property
    def slug(self) -> str:
        return self.name.replace(":", "x")

    @property
    def aspect(self) -> float:
        return self.width / self.height

    @property
    def safe(self) -> SafeArea:
        return VERTICAL_SAFE if self.aspect < 0.7 else PLAIN_SAFE

    def crop_from(self, source: Format) -> tuple[int, int]:
        """Size of the largest window of this aspect ratio inside `source`."""
        width = min(source.width, source.height * self.aspect)
        return _even(width), _even(width / self.aspect)

    def can_reuse(self, source: Format) -> bool:
        """True when cutting this format out of `source` needs no upscaling (2 px of rounding allowed)."""
        width, height = self.crop_from(source)
        return width >= self.width - 2 and height >= self.height - 2


def plan_sources(formats: list[Format], render: set[str], crop: dict[str, str] | None = None) -> dict[str, str]:
    """For each format, the name of the format whose frames it uses: itself when it must be rendered.

    `render` names the formats which must have their own frames even when a crop would do. `crop` names the
    format to cut another one out of, when several would do: {"1:1": "16:9"}.
    """
    crop = crop or {}
    render = render | set(crop.values())
    sources: dict[str, str] = {}
    for fmt in sorted(formats, key=lambda f: -f.width * f.height):
        rendered = [f for f in formats if sources.get(f.name) == f.name]
        parent = next((f for f in rendered if fmt.can_reuse(f)), None) if fmt.name not in render else None
        sources[fmt.name] = crop.get(fmt.name) or (parent.name if parent else fmt.name)
    return {f.name: sources[f.name] for f in formats}
