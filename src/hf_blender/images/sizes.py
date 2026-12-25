"""Sizes of pictures by name: `4k`, `square`, `a3`, `3:2`, `1200x630`. No table to look up, no pixels to compute."""

import re
from dataclasses import dataclass

from ..spec import UserError

SCREENS = {"hd": (1920, 1080), "4k": (3840, 2160), "8k": (7680, 4320)}
SHAPES = {"square": (1, 1), "portrait": (4, 5), "story": (9, 16)}
SHORT_SIDE = 2160  # of a shape: twice what the social networks show
PAPER = {  # millimetres, upright
    "a6": (105, 148),
    "a5": (148, 210),
    "a4": (210, 297),
    "a3": (297, 420),
    "a2": (420, 594),
    "a1": (594, 841),
    "letter": (215.9, 279.4),
}
DPI = 300  # of a print that one holds in the hands
LARGEST = 16384  # pixels of a side

NAMES = "hd, 4k, 8k; square, portrait, story; a6 to a1, letter (300 dpi, a3-wide lies down, a1@150 for less dpi)"


@dataclass(frozen=True)
class Size:
    name: str  # as it was asked, in the name of the file
    width: int
    height: int
    dpi: int | None = None  # for a print: written in the file

    @property
    def megapixels(self) -> float:
        return self.width * self.height / 1e6


def parse_size(text: str) -> Size:
    name = text.strip().lower()
    if name in SCREENS:
        return Size(name, *SCREENS[name])
    if name in SHAPES:
        return _shape(name, *SHAPES[name])
    if match := re.fullmatch(r"(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)", name):
        width, height = float(match[1]), float(match[2])
        if min(width, height) > 0 and max(width, height) / min(width, height) <= 5:
            return _shape(name.replace(":", "x"), width, height)
    if match := re.fullmatch(r"(\d{1,6})\s*x\s*(\d{1,6})", name):
        return _checked(Size(f"{match[1]}x{match[2]}", int(match[1]), int(match[2])))
    if match := re.fullmatch(rf"({'|'.join(PAPER)})(-wide)?(?:@(\d+)(?:dpi)?)?", name):
        short, long = PAPER[match[1]]
        dpi = int(match[3] or DPI)
        sides = [round(side / 25.4 * dpi) for side in ((long, short) if match[2] else (short, long))]
        return _checked(Size(match[1] + (match[2] or "") + (f"-{dpi}dpi" if match[3] else ""), *sides, dpi))
    raise UserError(f"Unknown size {text!r}. Use {NAMES}; a ratio like 3:2; or pixels like 1200x630.")


def parse_sizes(text: str | None) -> list[Size]:
    return [parse_size(part) for part in (text or "").split(",") if part.strip()]


def _shape(name: str, width: float, height: float) -> Size:
    unit = SHORT_SIDE / min(width, height)
    return Size(name, *(round(side * unit / 2) * 2 for side in (width, height)))


def _checked(size: Size) -> Size:
    if not 16 <= min(size.width, size.height) or max(size.width, size.height) > LARGEST:
        raise UserError(
            f"{size.width}x{size.height} pixels: use sides from 16 to {LARGEST}. For a large print: a1@150."
        )
    return size
