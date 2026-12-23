"""Typesetting: fonts, letter-spacing, balanced line breaks, and drawing words onto pictures with sub-pixel precision."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .. import catalog

FONTS = Path(__file__).parent.parent / "fonts"


def bgr(color: str) -> tuple[int, int, int]:
    return int(color[5:7], 16), int(color[3:5], 16), int(color[1:3], 16)


def luminance(color: str) -> float:
    b, g, r = ((c / 255) ** 2.2 for c in bgr(color))
    return 0.0722 * b + 0.7152 * g + 0.2126 * r


@lru_cache(maxsize=64)
def _load(path: str, size: int, weight: int | None) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(path, size)
    try:
        axes = font.get_variation_axes()
    except OSError:
        return font  # a static font
    values = []
    for axis in axes:
        name = axis["name"].decode() if isinstance(axis["name"], bytes) else axis["name"]
        wanted = {"Weight": weight or axis["default"], "Optical Size": size, "Optical size": size}
        values.append(min(max(wanted.get(name, axis["default"]), axis["minimum"]), axis["maximum"]))
    font.set_variation_by_axes(values)
    return font


@dataclass(frozen=True)
class Face:
    """A font at one size, weight and letter-spacing (`tracking`, in ems)."""

    path: str
    size: int
    weight: int | None = None
    tracking: float = 0.0
    tabular: bool = False  # digits share one width, so that a counter does not jitter

    @classmethod
    def named(cls, name: str, size: float, weight: int | None = None, root: Path = Path(), tabular=False) -> Face:
        """`name` is a family of catalog.FONTS or the path of a font file in the film folder."""
        size = max(int(round(size)), 6)
        if name not in catalog.FONTS:
            return cls(str(root / name), size, weight, 0.0, tabular)
        family = catalog.FONTS[name]
        weight = (weight or family["weight"]) if family["weight"] else None
        # Tight tracking belongs to large sizes; small text needs air.
        amount = min(max((size - 18) / 50, 0.0), 1.0)
        return cls(str(FONTS / family["file"]), size, weight, family["tracking"] * amount, tabular)

    @property
    def font(self) -> ImageFont.FreeTypeFont:
        return _load(self.path, self.size, self.weight)

    @property
    def cap_height(self) -> float:
        return -self.font.getbbox("H", anchor="ls")[1]

    def positions(self, text: str) -> tuple[list[float], float]:
        """The x of each letter, with kerning and tracking, and the total width."""
        font, x, xs = self.font, 0.0, []
        digit = 0.94 * max(font.getlength(d) for d in "0123456789") if self.tabular else 0
        for i, char in enumerate(text):
            advance = font.getlength(char)
            if self.tabular and char.isdigit():
                xs.append(x + (digit - advance) / 2)
                x += digit + self.tracking * self.size
                continue
            xs.append(x)
            if i + 1 < len(text) and not (self.tabular and text[i + 1].isdigit()):
                advance = font.getlength(char + text[i + 1]) - font.getlength(text[i + 1])
            x += advance + (self.tracking * self.size if i + 1 < len(text) else 0)
        return xs, x

    def width(self, text: str) -> float:
        return self.positions(text)[1]

    @property
    def space(self) -> float:
        return self.font.getlength(" ") + self.tracking * self.size


@dataclass
class Sprite:
    """A piece of text as an opacity mask (float, 0..1). (x, y) is the top-left corner of the mask in the picture."""

    mask: np.ndarray
    x: float
    y: float
    color: tuple[int, int, int]
    line_top: float = 0.0  # the band where a word that rises from below becomes visible
    line_bottom: float = 0.0
    order: int = 0  # reading order, for staggered animations


def word_sprite(
    text: str, face: Face, x: float, baseline: float, color: tuple[int, int, int], order: int = 0
) -> Sprite:
    pad = max(face.size // 5, 3)
    xs, width = face.positions(text)
    top, bottom = int(face.size * 1.05) + pad, int(face.size * 0.36) + pad
    # The sprite sits on whole pixels; the fraction goes into the glyphs, which stay sharp at rest.
    left, base = int(np.floor(x)), int(round(baseline))
    image = Image.new("L", (int(width) + 2 * pad + 2, top + bottom), 0)
    draw = ImageDraw.Draw(image)
    for char, dx in zip(text, xs):
        draw.text((pad + dx + x - left, top), char, font=face.font, fill=255, anchor="ls")
    mask = np.asarray(image, np.float32) / 255
    return Sprite(mask, left - pad, base - top, color, baseline - face.size * 1.0, baseline + face.size * 0.27, order)


@dataclass
class Line:
    """One paragraph of a block: it wraps to the width of the block."""

    text: str
    face: Face
    color: str
    leading: float = 1.08  # line height, in ems
    gap: float = 0.0  # extra space above, in pixels
    sprites: list[Sprite] = field(default_factory=list)


def wrap(text: str, face: Face, max_width: float) -> list[list[str]]:
    """Breaks into the fewest lines that fit, then evens them out, so that no word is left alone on the last line."""
    lines = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        if not words:
            lines.append([])
            continue
        best = _greedy(words, face, max_width)
        low, high = max(face.width(w) for w in words), max_width
        while len(best) > 1 and high - low > 2:
            middle = (low + high) / 2
            attempt = _greedy(words, face, middle)
            if len(attempt) <= len(best):
                best, high = attempt, middle
            else:
                low = middle
        lines.extend(best)
    return lines


def _greedy(words: list[str], face: Face, max_width: float) -> list[list[str]]:
    lines, width = [[]], 0.0
    for word in words:
        advance = face.width(word)
        if lines[-1] and width + face.space + advance > max_width:
            lines.append([])
            width = 0.0
        width += advance + (face.space if lines[-1] else 0)
        lines[-1].append(word)
    return lines


def fit(text: str, name: str, size: float, weight, root, max_width: float, max_lines: int) -> Face:
    """The largest face up to `size` whose text keeps to `max_lines` lines and whose longest word fits."""
    limit = max(max_lines, text.count("\n") + 1)
    while True:
        face = Face.named(name, size, weight, root)
        longest = max((face.width(w) for w in text.split()), default=0)
        if size < 12 or (longest <= max_width and len(wrap(text, face, max_width)) <= limit):
            return face
        size *= 0.95


@dataclass
class Block:
    """Paragraphs laid out together. After `place`, `sprites` holds one sprite per word."""

    lines: list[Line]
    max_width: float
    align: str = "left"

    def measure(self) -> None:
        self.rows = []  # (line, words, width, baseline from the top of the block)
        y = 0.0
        for line in self.lines:
            y += line.gap
            for i, words in enumerate(wrap(line.text, line.face, self.max_width)):
                # The first row starts at the top of its capitals, the next ones follow the leading.
                if not self.rows:
                    y += line.face.cap_height
                elif i == 0:
                    y += line.face.cap_height
                else:
                    y += line.face.size * line.leading
                width = sum(line.face.width(w) for w in words) + line.face.space * max(len(words) - 1, 0)
                self.rows.append((line, words, width, y))
        self.width = max((r[2] for r in self.rows), default=0.0)
        self.height = y

    def place(self, x: float, y: float) -> list[Sprite]:
        """Sets the top-left corner of the block; returns the word sprites in reading order."""
        sprites = []
        for line, words, width, baseline in self.rows:
            shift = {"left": 0.0, "center": 0.5, "right": 1.0}[self.align]
            cursor = x + (self.width - width) * shift
            for word in words:
                sprites.append(word_sprite(word, line.face, cursor, y + baseline, bgr(line.color), len(sprites)))
                line.sprites.append(sprites[-1])
                cursor += line.face.width(word) + line.face.space
        self.box = (x, y, self.width, self.height)
        return sprites


def draw(
    picture: np.ndarray,
    sprite: Sprite,
    alpha: float = 1.0,
    dx: float = 0.0,
    dy: float = 0.0,
    clip: bool = False,
    color: tuple[int, int, int] | None = None,
    scale: float = 1.0,
) -> None:
    """Blends a sprite into the picture, moved by (dx, dy). `clip` hides what leaves the line, as a mask would."""
    if alpha <= 0.002:
        return
    mask, x, y = sprite.mask, sprite.x + dx, sprite.y + dy
    if scale != 1.0:
        height, width = mask.shape
        matrix = np.float32([[scale, 0, width * (1 - scale) / 2], [0, scale, height * (1 - scale) / 2]])
        mask = cv2.warpAffine(mask, matrix, (width, height))
    fx, fy = x - np.floor(x), y - np.floor(y)
    if fx > 0.01 or fy > 0.01:
        matrix = np.float32([[1, 0, fx], [0, 1, fy]])
        mask = cv2.warpAffine(mask, matrix, (mask.shape[1] + 1, mask.shape[0] + 1))
    left, top = int(np.floor(x)), int(np.floor(y))
    if clip:
        low, high = int(sprite.line_top) - top, int(sprite.line_bottom) - top
        mask = mask.copy()
        mask[max(high, 0) :] = 0
        mask[: max(low, 0)] = 0
    blend(picture, mask, color or sprite.color, left, top, alpha)


def blend(picture: np.ndarray, mask: np.ndarray, color, left: int, top: int, alpha: float = 1.0) -> None:
    height, width = picture.shape[:2]
    x0, y0 = max(left, 0), max(top, 0)
    x1, y1 = min(left + mask.shape[1], width), min(top + mask.shape[0], height)
    if x1 <= x0 or y1 <= y0:
        return
    mask, color = mask[y0 - top : y1 - top, x0 - left : x1 - left, None], np.float32(color)
    for start in range(y0, y1, 64):  # in strips which fit in the cache, see grade.py
        region = picture[start : min(start + 64, y1), x0:x1]
        weight = mask[start - y0 : start - y0 + 64] * np.float32(alpha)
        region[:] = (region + (color - region) * weight + 0.5).astype(np.uint8)


def frost(picture: np.ndarray, box, radius: float, color, opacity: float, alpha: float) -> None:
    """A rounded panel (x0, y0, x1, y1) through which the picture shows, blurred and tinted."""
    height, width = picture.shape[:2]
    x0, y0, x1, y1 = max(int(box[0]) - 1, 0), max(int(box[1]) - 1, 0), min(int(box[2]) + 2, width), min(int(box[3]) + 2, height)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    radius = min(radius, (box[2] - box[0]) / 2, (box[3] - box[1]) / 2)
    xs, ys = np.arange(x0, x1, dtype=np.float32) + 0.5, np.arange(y0, y1, dtype=np.float32) + 0.5
    dx = np.maximum(np.maximum(box[0] + radius - xs, xs - box[2] + radius), 0)
    dy = np.maximum(np.maximum(box[1] + radius - ys, ys - box[3] + radius), 0)
    mask = np.clip(radius + 0.5 - np.hypot(dx[None], dy[:, None]), 0, 1)[..., None].astype(np.float32) * alpha
    region = picture[y0:y1, x0:x1]
    step = max(int(radius / 4), 1)
    small = cv2.resize(region, (max((x1 - x0) // step, 1), max((y1 - y0) // step, 1)), interpolation=cv2.INTER_AREA)
    glass = cv2.resize(cv2.GaussianBlur(small, (0, 0), 3), (x1 - x0, y1 - y0)).astype(np.float32)
    glass += (np.float32(color) - glass) * opacity
    region[:] = (region + (glass - region) * mask + 0.5).astype(np.uint8)


def fill(picture: np.ndarray, x0: float, y0: float, x1: float, y1: float, color, alpha: float = 1.0) -> None:
    """A rectangle with anti-aliased edges."""
    left, top, right, bottom = int(np.floor(x0)), int(np.floor(y0)), int(np.ceil(x1)), int(np.ceil(y1))
    if x1 - x0 < 0.05 or y1 - y0 < 0.05:
        return
    xs, ys = np.arange(left, right, dtype=np.float32), np.arange(top, bottom, dtype=np.float32)
    across = np.clip(np.minimum(xs + 1, x1) - np.maximum(xs, x0), 0, 1)
    down = np.clip(np.minimum(ys + 1, y1) - np.maximum(ys, y0), 0, 1)
    blend(picture, np.outer(down, across), color, left, top, alpha)
