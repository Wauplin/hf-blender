"""The text styles of film.toml: each one lays its words out once, then draws them at any time of its life.

Motion follows one rule: things arrive fast and settle slowly (ease out), and leave quicker than they came.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import cv2
import numpy as np

from ..formats import Format
from ..spec import Film, Text
from . import typeset
from .easing import in_cubic, out_cubic, out_quint, ramp, smooth
from .typeset import Block, Face, Line, Sprite, bgr, draw, fill, fit

# (name, at the start of the text?) -> position in the picture: (x, y in 0..1, radius, visible). None when not exported.
AnchorLookup = Callable[..., "tuple[float, float, float, bool] | None"]


class Overlay:
    """Base of the styles: resolves fonts, colours and the place of a block inside the safe area."""

    shaded = True
    max_lines = 2

    def __init__(self, film: Film, text: Text, fmt: Format, seconds: float):
        """`text` has a real colour and plate: legibility.py has chosen them when they are automatic."""
        self.film, self.text, self.fmt, self.seconds = film, text, fmt, seconds
        self.unit = min(fmt.width, fmt.height) / 1000
        self.options = text.options
        safe = fmt.safe
        self.widest = (text.width or 1.0) * fmt.width
        self.left, self.right = safe.left * fmt.width, (1 - safe.right) * fmt.width
        self.top, self.bottom = safe.top * fmt.height, (1 - safe.bottom) * fmt.height
        if text.position in ("center", "top", "bottom"):  # centred text stays on the axis of the picture
            margin = max(safe.left, safe.right) * fmt.width
            self.left, self.right = margin, fmt.width - margin
        self.sprites: list[Sprite] = []
        self.layout()
        self.shade = self._shade() if self.shaded and text.shade and not text.plate else None

    # Each style defines these two.
    def layout(self) -> None: ...

    def paint(self, picture: np.ndarray, t: float, leave: float, anchors: AnchorLookup) -> None: ...

    def draw(self, picture: np.ndarray, t: float, anchors: AnchorLookup = lambda name, first=False: None) -> None:
        """Draws the overlay at `t` seconds after its start. `leave` goes from 0 to 1 during the exit."""
        exit_ = min(self.text.leave, self.seconds / 3)
        leave = ramp(t, self.seconds - exit_, exit_) if exit_ else 0.0
        if self.text.plate and self.shaded:
            self.plate(picture, self.box(anchors), smooth(ramp(t, 0, 0.35)) * (1 - smooth(leave)))
        if self.shade is not None:
            mask, x, y, color = self.shade
            strength = smooth(ramp(t, 0, 0.6)) * (1 - smooth(leave)) * self.text.shade
            if strength > 0.004:
                typeset.blend(picture, mask, color, x, y, strength)
        self.paint(picture, t, leave, anchors)

    def box(self, anchors: AnchorLookup) -> tuple[float, float, float, float] | None:
        """The rectangle (x0, y0, x1, y1) of the words, without what surrounds them."""
        return bounds(self.sprites)

    def plate(self, picture: np.ndarray, box, strength: float) -> None:
        """A panel of frosted glass behind the words."""
        if box is None or strength <= 0.004:
            return
        pad = self.text.size * self.unit * 0.42
        box = (box[0] - pad * 1.25, box[1] - pad * 0.7, box[2] + pad * 1.25, box[3] + pad * 0.7)
        typeset.frost(picture, box, pad, self.opposite, self.text.plate, strength)

    # --- shared tools

    @property
    def opposite(self) -> tuple[int, int, int]:
        """What to put behind the words: nearly black for light ones, nearly white for dark ones."""
        return (12, 9, 9) if typeset.luminance(self.color(self.text.color)) > 0.35 else (250, 250, 250)

    def color(self, name: str) -> str:
        return self.film.color(name)

    def font(self, role: str) -> str:
        return self.film.fonts.get(role, role)

    def face(self, role: str, size: float, weight: int | None = None, tabular: bool = False) -> Face:
        return Face.named(self.font(role), size * self.unit, weight, self.film.root, tabular)

    def headline(self, max_width: float) -> Face:
        text = self.text
        return fit(
            text.text,
            self.font(text.font),
            text.size * self.unit,
            text.weight,
            self.film.root,
            max_width,
            self.max_lines,
        )

    @property
    def align(self) -> str:
        if self.text.align != "auto":
            return self.text.align
        position = self.text.position
        return "left" if "left" in position else "right" if "right" in position else "center"

    def place(self, block: Block) -> tuple[float, float]:
        """The top-left corner of a measured block for the position and offset of the text."""
        position = self.text.position
        x = (self.left + self.right - block.width) / 2
        if "left" in position:
            x = self.left
        elif "right" in position:
            x = self.right - block.width
        y = (self.fmt.height - block.height) / 2
        if "top" in position:
            y = self.top
        elif "bottom" in position:
            y = self.bottom - block.height
        dx, dy = self.text.offset
        return x + dx * self.fmt.width, y + dy * self.fmt.height

    def _shade(self):
        """A wide, soft halo behind the words, computed small. Dark behind light text, light behind dark text."""
        if not self.sprites:
            return None
        spread = self.text.size * self.unit * 0.55
        pad = int(spread * 3)
        left = int(min(s.x for s in self.sprites)) - pad
        top = int(min(s.y for s in self.sprites)) - pad
        right = int(max(s.x + s.mask.shape[1] for s in self.sprites)) + pad
        bottom = int(max(s.y + s.mask.shape[0] for s in self.sprites)) + pad
        step = max(int(spread / 4), 1)
        small = np.zeros(((bottom - top) // step + 1, (right - left) // step + 1), np.float32)
        for s in self.sprites:
            x, y = int(s.x - left) // step, int(s.y - top) // step
            shrunk = cv2.resize(
                s.mask, (max(s.mask.shape[1] // step, 1), max(s.mask.shape[0] // step, 1)), interpolation=cv2.INTER_AREA
            )
            region = small[y : y + shrunk.shape[0], x : x + shrunk.shape[1]]
            np.maximum(region, shrunk[: region.shape[0], : region.shape[1]], out=region)
        small = np.clip(cv2.GaussianBlur(small, (0, 0), spread / step) * 2.2, 0, 1)
        mask = cv2.resize(small, (right - left, bottom - top), interpolation=cv2.INTER_CUBIC)
        return np.clip(mask, 0, 1), left, top, self.opposite


def bounds(sprites: list[Sprite]) -> tuple[float, float, float, float] | None:
    """The rectangle around the ink of some sprites, whose masks have wide margins."""
    boxes = []
    for sprite in sprites:
        rows, columns = np.flatnonzero(sprite.mask.max(axis=1) > 0.2), np.flatnonzero(sprite.mask.max(axis=0) > 0.2)
        if len(rows):
            boxes.append((columns[0] + sprite.x, rows[0] + sprite.y, columns[-1] + sprite.x, rows[-1] + sprite.y))
    if not boxes:
        return None
    x0, y0, x1, y1 = zip(*boxes)
    return min(x0), min(y0), max(x1), max(y1)


def rise(picture, sprites, t, leave, start=0.0, stagger=0.055, length=0.75, clip=True):
    """Words climb into their line from below, one after the other, and fade upwards when they leave."""
    for i, sprite in enumerate(sprites):
        travel = out_quint(ramp(t, start + i * stagger, length))
        if travel <= 0:
            continue
        height = sprite.line_bottom - sprite.line_top
        dy = (1 - travel) * height * 1.02 - in_cubic(leave) * height * 0.22
        draw(picture, sprite, alpha=1 - smooth(leave), dy=dy, clip=clip and leave == 0)


def fade(picture, sprites, t, leave, start=0.0, length=0.6, lift=0.4):
    """A line appears as one piece, with a small lift (in ems of its own height)."""
    amount = ramp(t, start, length)
    if amount <= 0:
        return
    for sprite in sprites:
        dy = (1 - out_cubic(amount)) * (sprite.line_bottom - sprite.line_top) * lift
        draw(picture, sprite, alpha=smooth(amount) * (1 - smooth(leave)), dy=dy)


class Title(Overlay):
    max_lines = 3

    def layout(self):
        width = min(self.right - self.left, self.widest, max(self.fmt.width, self.fmt.height) * 0.7)
        face = self.headline(width)
        size, color = self.text.size, self.color(self.text.color)
        shrink = face.size / (size * self.unit)
        small = max(size * 0.32 * shrink, 34)
        self.kicker = Line(
            self.options["kicker"].upper(), self.face("mono", max(small * 0.68, 25), 550), self.color("accent")
        )
        self.kicker.face = Face(self.kicker.face.path, self.kicker.face.size, self.kicker.face.weight, 0.12)
        self.main = Line(self.text.text, face, color, gap=face.size * 0.42 if self.kicker.text else 0)
        self.main.leading = 1.02
        self.detail = Line(self.options["detail"], self.face("text", small, 450), color, 1.35, face.size * 0.42)
        block = Block([part for part in (self.kicker, self.main, self.detail) if part.text], width, self.align)
        block.measure()
        self.sprites = block.place(*self.place(block))

    def paint(self, picture, t, leave, anchors):
        fade(picture, self.kicker.sprites, t, leave, 0.0, 0.5)
        start = 0.18 if self.kicker.sprites else 0.0
        rise(picture, self.main.sprites, t, leave, start)
        after = start + 0.35 + 0.055 * len(self.main.sprites)
        fade(picture, self.detail.sprites, t, leave, after, 0.7)


class Subtitle(Overlay):
    def layout(self):
        width = min(self.right - self.left, self.widest, self.text.size * self.unit * 24)
        weight = self.text.weight or 480
        face = fit(
            self.text.text, self.font(self.text.font), self.text.size * self.unit, weight, self.film.root, width, 3
        )
        block = Block([Line(self.text.text, face, self.color(self.text.color), 1.35)], width, self.align)
        block.measure()
        self.sprites = block.place(*self.place(block))

    def paint(self, picture, t, leave, anchors):
        fade(picture, self.sprites, t, leave)


class LowerThird(Overlay):
    """An accent bar grows, then the name and the role come out from behind it."""

    max_lines = 1

    def layout(self):
        self.bar = max(self.unit * 5, 2)
        gutter = self.bar + self.text.size * self.unit * 0.42
        width = min((self.right - self.left) * 0.8, self.widest)
        face = self.headline(width)
        detail = self.face("text", self.text.size * 0.56, 450)
        self.name = Line(self.text.text, face, self.color(self.text.color))
        self.role = Line(self.options["detail"], detail, self.color(self.text.color), 1.3, face.size * 0.46)
        block = Block([part for part in (self.name, self.role) if part.text], width, "left")
        block.measure()
        x, y = self.place(block)
        if "right" in self.text.position:
            x -= gutter
        self.sprites = block.place(x + gutter, y)
        pad = face.size * 0.14
        self.bar_box = (x, y - pad, x + self.bar, y + block.height + pad)

    def paint(self, picture, t, leave, anchors):
        x0, y0, x1, y1 = self.bar_box
        grown = out_quint(ramp(t, 0, 0.6)) * (1 - in_cubic(leave))
        fill(picture, x0, y1 - (y1 - y0) * grown, x1, y1, bgr(self.color("accent")))
        for sprites, start in ((self.name.sprites, 0.14), (self.role.sprites, 0.26)):
            amount = ramp(t, start, 0.7)
            shift = (1 - out_quint(amount)) * self.text.size * self.unit * 0.9 + in_cubic(leave) * self.unit * 14
            for sprite in sprites:
                draw(picture, sprite, alpha=smooth(amount * 1.6) * (1 - smooth(leave)), dx=-shift)


class Caption(Overlay):
    """A few words at a time; spoken words are bright, the current one takes the highlight colour."""

    def layout(self):
        # a transcript may hold two words with a space between them as one entry
        words = [(word, at) for text, at in self.options["words"] or self._spread() for word in text.split()]
        weight = self.text.weight
        size = self.text.size * self.unit
        face = Face.named(self.font(self.text.font), size, weight, self.film.root)
        width = min(self.right - self.left, self.widest, size * 15)
        self.groups = []
        for group in _group(words, self.options["max_words"]):
            block = Block([Line(" ".join(w for w, _ in group), face, self.color(self.text.color))], width, self.align)
            block.measure()
            sprites = block.place(*self.place(block))
            self.groups.append((group[0][1], [at for _, at in group], sprites))
            self.sprites += sprites
        everything = self.sprites
        self.halo = [self._halo(sprites) for _, _, sprites in self.groups]
        self.sprites = everything
        self.words_box = bounds(self.sprites)
        self.sprites = []  # the halo of each group replaces the common one

    def draw(self, picture, t, anchors=lambda name, first=False: None):
        """The plate fits the words on screen, not the longest group of the line."""
        everything = self.words_box
        shown = [bounds(sprites) for start, _, sprites in self.groups if t >= start]
        self.words_box = shown[-1] if shown else None
        super().draw(picture, t, anchors)
        self.words_box = everything

    def box(self, anchors):
        return self.words_box

    def _halo(self, sprites):
        self.sprites = sprites
        return self._shade()

    def _spread(self) -> list[tuple[str, float]]:
        """Times without a transcript: words share the duration by length, with a breath after punctuation."""
        words = self.text.text.split()
        weights = [len(w) + 2 + (4 if w[-1] in ".,;:!?" else 0) for w in words]
        total, clock, times = sum(weights), 0.0, []
        for word, weight in zip(words, weights):
            times.append((word, clock))
            clock += weight / total * max(self.seconds - 0.3, 0.1)
        return times

    def paint(self, picture, t, leave, anchors):
        current = next((i for i in reversed(range(len(self.groups))) if t >= self.groups[i][0]), None)
        if current is None:
            return
        start, times, sprites = self.groups[current]
        age = t - start
        visible = 1 - smooth(leave)
        if self.halo[current] is not None:
            mask, x, y, color = self.halo[current]
            typeset.blend(picture, mask, color, x, y, self.text.shade * 1.3 * visible * smooth(age / 0.12))
        for i, sprite in enumerate(sprites):
            begun = t >= times[i]
            over = i + 1 < len(times) and t >= times[i + 1]
            color = bgr(self.color(self.options["highlight"])) if begun and not over else sprite.color
            # The block lands together; each word gets a little life when it is spoken.
            pop = 1 + 0.07 * (1 - out_cubic((t - times[i]) / 0.22)) if begun and i else 1.0
            lift = (1 - out_cubic(age / 0.18)) * self.text.size * self.unit * 0.18
            alpha = (1.0 if begun else 0.45) * smooth(age / 0.1 + 0.3) * visible
            draw(picture, sprite, alpha=alpha, dy=lift, color=color, scale=pop)


def _group(words, most: int):
    """Phrases, cut at punctuation, in even parts of up to `most` words: no word is left alone at the end of one. 0: all together."""
    if not most:
        return [[(word, float(at)) for word, at in words]]
    phrases, phrase = [], []
    for word, at in words:
        phrase.append((word, float(at)))
        if word[-1:] in ".!?,;:":
            phrases.append(phrase)
            phrase = []
    phrases += [phrase] if phrase else []
    groups = []
    for phrase in phrases:
        if groups and groups[-1][-1][0][-1:] not in ".!?" and len(groups[-1]) + len(phrase) <= most:
            groups[-1] = groups[-1] + phrase
            continue
        parts = -(-len(phrase) // most)
        groups += [phrase[i * len(phrase) // parts : (i + 1) * len(phrase) // parts] for i in range(parts)]
    return groups


class Counter(Overlay):
    def layout(self):
        options = self.options
        self.number = Face.named(
            self.font(self.text.font), self.text.size * self.unit, self.text.weight, self.film.root, tabular=True
        )
        widest = max((self.format(options[k]) for k in ("from", "to")), key=self.number.width)
        limit = self.right - self.left
        if self.number.width(widest) > limit:
            smaller = self.number.size * limit / self.number.width(widest)
            self.number = Face.named(self.font(self.text.font), smaller, self.text.weight, self.film.root, tabular=True)
        label = self.face("text", max(self.text.size * 0.17, 28), 480)
        line = Line(self.text.text, label, self.color(self.text.color), 1.3, self.number.size * 0.2)
        block = Block(
            [Line(widest.replace(" ", "\u00a0"), self.number, self.text.color and self.color(self.text.color)), line],
            limit,
            self.align,
        )
        block.measure()
        x, y = self.place(block)
        self.sprites = block.place(x, y)
        self.label = line.sprites
        self.x, self.baseline, self.span = x, y + block.rows[0][3], block.width

    def format(self, value: float) -> str:
        o = self.options
        return f"{o['prefix']}{value:,.{int(o['decimals'])}f}{o['suffix']}"

    def paint(self, picture, t, leave, anchors):
        o = self.options
        amount = 1 - 2 ** (-9 * ramp(t, 0.05, o["count"]))
        value = o["to"] if t >= 0.05 + o["count"] else o["from"] + (o["to"] - o["from"]) * amount / (1 - 2**-9)
        text = self.format(value)
        shift = {"left": 0.0, "center": 0.5, "right": 1.0}[self.align]
        x = self.x + (self.span - self.number.width(text)) * shift
        sprite = typeset.word_sprite(text, self.number, x, self.baseline, bgr(self.color(self.text.color)))
        fade(picture, [sprite], t, leave, 0.0, 0.35, lift=0.18)
        fade(picture, self.label, t, leave, 0.3, 0.6)


class Callout(Overlay):
    """A dot on the point, a line that leaves it at an angle, then runs under the label. The label follows the point."""

    shaded = False
    max_lines = 2

    def layout(self):
        size = self.text.size
        face = self.face(self.text.font, size, self.text.weight or 620)
        detail = self.face("text", size * 0.76, 460)
        color = self.color(self.text.color)
        self.block = Block(
            [
                part
                for part in (
                    Line(self.text.text, face, color, 1.2),
                    Line(self.options["detail"], detail, color, 1.35, face.size * 0.5),
                )
                if part.text
            ],
            min(self.fmt.width * 0.36, self.widest, size * self.unit * 13),
        )
        self.block.measure()
        self.words = self.block.place(0, 0)
        self.sprites = self.words
        self.halo = self._shade() if self.text.shade and not self.text.plate else None
        self.side = {"left": -1, "right": 1}.get(self.options["side"])

    def _place_label(self, anchors):
        """(point, elbow, end of the line, top-left corner of the words, up or down), or None when the point is hidden."""
        if self.options["anchor"]:
            found = anchors(self.options["anchor"])
            if found is None or not found[3]:
                return None
            first = anchors(self.options["anchor"], first=True) or found
        else:
            found = first = self.options["point"]
        x, y = found[0] * self.fmt.width, found[1] * self.fmt.height
        unit = self.unit
        reach = 92 * unit * self.options["reach"]
        span = self.block.width + 16 * unit
        if self.side is None:
            # Decided once, from where the point is when the text starts: a label must not jump sides.
            self.side = self._best_side(first[0] * self.fmt.width, reach + span)
        side = self.side
        up = -1 if first[1] * self.fmt.height - reach - self.block.height > self.top else 1
        elbow = (x + side * reach * 0.8, y + up * reach * 0.8)
        end = (elbow[0] + side * span, elbow[1])
        text_x = elbow[0] + 10 * unit if side > 0 else end[0] + 6 * unit
        text_y = elbow[1] - self.block.height - 24 * unit if up < 0 else elbow[1] + 18 * unit
        return (x, y), elbow, end, (text_x, text_y), up

    def box(self, anchors):
        placed = self._place_label(anchors)
        if placed is None:
            return None
        (dx, dy), (x0, y0, x1, y1) = placed[3], bounds(self.words)
        return x0 + dx, y0 + dy, x1 + dx, y1 + dy

    def paint(self, picture, t, leave, anchors):
        placed = self._place_label(anchors)
        if placed is None:
            return
        (x, y), elbow, end, (text_x, text_y), up = placed
        unit, visible = self.unit, 1 - smooth(leave)
        accent, ink = bgr(self.color("accent")), bgr(self.color(self.text.color))
        shown = ramp(t, 0.4, 0.55)
        if self.text.plate:
            self.plate(picture, self.box(anchors), smooth(shown) * visible)

        pulse = out_cubic(ramp(t, 0, 0.35))
        ring = ramp(t, 0.05, 0.8)
        _disc(picture, x, y, 9 * unit * pulse * visible, ink, visible)
        _disc(picture, x, y, 6 * unit * pulse * visible, accent, visible)
        if 0 < ring < 1:
            _ring(picture, x, y, (8 + 26 * out_cubic(ring)) * unit, 2 * unit, accent, (1 - ring) * 0.8)
        drawn = out_cubic(ramp(t, 0.12, 0.55)) * (1 - in_cubic(leave))
        if self.text.plate:  # a dark edge along a light line, or the reverse
            _path(picture, [(x, y), elbow, end], drawn, 5 * unit, self.opposite, 0.4 * visible, skip=11 * unit)
        _path(picture, [(x, y), elbow, end], drawn, max(1.8 * unit, 1.2), ink, visible, skip=11 * unit)

        if self.halo is not None and shown > 0:
            mask, hx, hy, color = self.halo
            typeset.blend(
                picture, mask, color, int(hx + text_x), int(hy + text_y), self.text.shade * smooth(shown) * visible
            )
        for sprite in self.words:
            lift = (1 - out_cubic(shown)) * 12 * unit * (1 if up < 0 else -1)
            draw(picture, sprite, alpha=smooth(shown) * visible, dx=text_x, dy=text_y + lift)

    def _best_side(self, x: float, length: float) -> int:
        """Outwards, away from the subject, when there is room for the label."""
        outwards = 1 if x >= self.fmt.width / 2 else -1
        edge = 0.025 * self.fmt.width  # a little outside of the safe area is better than over the subject
        fits = {side: edge <= x + side * length <= self.fmt.width - edge for side in (-1, 1)}
        return outwards if fits[outwards] or not fits[-outwards] else -outwards


class EndCard(Overlay):
    """The picture dims, the title rises, a rule opens and the last line appears under it."""

    shaded = False
    max_lines = 2

    def layout(self):
        width = min(self.right - self.left, self.widest, max(self.fmt.width, self.fmt.height) * 0.7)
        face = self.headline(width)
        color = self.color(self.text.color)
        self.main = Line(self.text.text, face, color, 1.02)
        detail = self.face("text", max(self.text.size * 0.34, 28), 480)
        self.detail = Line(self.options["detail"], detail, color, 1.35, face.size * 0.86)
        block = Block([part for part in (self.main, self.detail) if part.text], width, self.align)
        block.measure()
        x, y = self.place(block)
        self.sprites = block.place(x, y)
        last = [r for r in block.rows if r[0] is self.main][-1][3]
        half = 46 * self.unit
        shift = {"left": half, "center": block.width / 2, "right": block.width - half}[self.align]
        self.rule = (x + shift, y + last + face.size * 0.43, half, max(2.5 * self.unit, 1.5))

    def paint(self, picture, t, leave, anchors):
        dim = smooth(ramp(t, 0, 0.8)) * self.text.shade
        if dim > 0:
            picture[:] = cv2.addWeighted(picture, 1 - dim, np.full_like(picture, bgr(self.color("bg"))), dim, 0)
        # The last card of a film stays: it ends with the film's own fade.
        rise(picture, self.main.sprites, t, 0, 0.15)
        x, y, half, thick = self.rule
        grown = half * out_quint(ramp(t, 0.55, 0.8))
        fill(picture, x - grown, y - thick / 2, x + grown, y + thick / 2, bgr(self.color("accent")))
        fade(picture, self.detail.sprites, t, 0, 0.75, 0.7)


STYLES: dict[str, type[Overlay]] = {
    "title": Title, "subtitle": Subtitle, "lower_third": LowerThird, "caption": Caption,
    "counter": Counter, "callout": Callout, "end_card": EndCard,
}  # fmt: skip


# --- vector shapes, anti-aliased with 1/16 pixel positions ------------------------------------------------------------

_SHIFT = 4


def _fixed(value: float) -> int:
    return int(round(value * (1 << _SHIFT)))


def _shape(picture, box, color, alpha, paint) -> None:
    """Draws `paint(mask, offset)` in the box (x0, y0, x1, y1) and blends it."""
    x0, y0, x1, y1 = int(box[0]) - 2, int(box[1]) - 2, int(box[2]) + 3, int(box[3]) + 3
    height, width = picture.shape[:2]
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, width), min(y1, height)
    if x1 <= x0 or y1 <= y0:
        return
    mask = np.zeros((y1 - y0, x1 - x0), np.uint8)
    paint(mask, x0, y0)
    typeset.blend(picture, mask.astype(np.float32) / 255, color, x0, y0, alpha)


def _disc(picture, x, y, radius, color, alpha):
    if radius > 0.3:
        box = (x - radius, y - radius, x + radius, y + radius)
        _shape(picture, box, color, alpha, lambda m, ox, oy: cv2.circle(
            m, (_fixed(x - ox), _fixed(y - oy)), _fixed(radius), 255, -1, cv2.LINE_AA, _SHIFT))  # fmt: skip


def _ring(picture, x, y, radius, thick, color, alpha):
    box = (x - radius - thick, y - radius - thick, x + radius + thick, y + radius + thick)
    _shape(picture, box, color, alpha, lambda m, ox, oy: cv2.circle(
        m, (_fixed(x - ox), _fixed(y - oy)), _fixed(radius), 255, max(int(round(thick)), 1), cv2.LINE_AA, _SHIFT))  # fmt: skip


def _path(picture, points, drawn, thick, color, alpha, skip=0.0):
    """The first `drawn` share of a polyline, as filled quads so that thin lines keep an exact width."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    left = drawn * sum(lengths)
    for i, (a, b, length) in enumerate(zip(points, points[1:], lengths)):
        part = min(left, length)
        left -= part
        begin = skip if i == 0 else 0.0
        if part <= begin or length <= 0:
            continue
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        nx, ny = -uy * thick / 2, ux * thick / 2
        start, stop = (a[0] + ux * begin, a[1] + uy * begin), (a[0] + ux * part, a[1] + uy * part)
        quad = [
            (start[0] + nx, start[1] + ny),
            (stop[0] + nx, stop[1] + ny),
            (stop[0] - nx, stop[1] - ny),
            (start[0] - nx, start[1] - ny),
        ]
        xs, ys = [q[0] for q in quad], [q[1] for q in quad]
        box = (min(xs), min(ys), max(xs), max(ys))
        _shape(picture, box, color, alpha, lambda m, ox, oy: cv2.fillPoly(
            m, [np.int32([[_fixed(px - ox), _fixed(py - oy)] for px, py in quad])], 255, cv2.LINE_AA, _SHIFT))  # fmt: skip
