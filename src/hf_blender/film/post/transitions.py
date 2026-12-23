"""Transitions between two pictures.

Each function takes `(a, b, p, options)`: 8-bit BGR pictures of the outgoing and incoming shot, the progress `p` in 0..1
and a `Context`, and returns a new 8-bit picture. For transitions without overlap (see catalog.py) only one of the two is
given, the other is None: `a` before the cut (p < 0.5), `b` after. The ones that hold (`zoom`) get both after the cut.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

import cv2
import numpy as np

from .easing import clamp, in_out_quint, smooth, smoother


@dataclass
class Context:
    options: dict
    colors: dict[str, tuple[int, int, int]]  # option name -> BGR
    seed: int = 0
    frame: int = 0  # film frame, for effects that change on every frame
    step: float = 0.05  # progress of one frame, which sets the length of motion blur
    anchors: tuple = field(default=(None, None))  # (x, y, radius) in the outgoing and incoming picture, for `match`


def cut(a, b, p, ctx):
    return b if p >= 0.5 else a


def crossfade(a, b, p, ctx):
    w = smooth(p)
    return cv2.addWeighted(a, 1 - w, b, w, 0)


def dip(a, b, p, ctx):
    picture, amount = (a, smooth(p / 0.46)) if b is None else (b, smooth((1 - p) / 0.46))
    return _tint(picture, ctx.colors["color"], amount)


def flash(a, b, p, ctx):
    """Rises in the last third before the cut, then decays: like an over-exposed film frame, not a white slide."""
    picture = a if b is None else b
    light = clamp((p - 0.25) / 0.25) ** 3 if b is None else (1 - clamp((p - 0.5) / 0.5)) ** 2.2
    if light <= 0:
        return picture
    gained = cv2.convertScaleAbs(picture, alpha=1 + 2.5 * light, beta=0)
    return _tint(gained, ctx.colors["color"], light * 0.86)


def whip(a, b, p, ctx):
    """One camera whip: a strip [a, its mirror, the mirror of b, b] runs past, blurred by its own speed."""
    picture = a if b is None else b
    direction = ctx.options["direction"]
    vertical = direction in ("up", "down")
    forward = direction in ("left", "up")
    size = picture.shape[0] if vertical else picture.shape[1]
    here, before = _whip_path(p), _whip_path(p - ctx.step)
    travel = here if b is None else here - 3  # position over the picture, in widths; -3 so that b ends at 0
    speed = abs(here - before) * size
    offset = travel * size * (1 if forward else -1)
    shift = np.float32([[1, 0, 0], [0, 1, -offset]] if vertical else [[1, 0, -offset], [0, 1, 0]])
    height, width = picture.shape[:2]
    length = min(int(speed * 0.6), size)
    if length > 6:  # the blur hides detail: work on half the pixels across the motion
        small = cv2.resize(picture, (width // 2, height // 2), interpolation=cv2.INTER_AREA)
        shift[:, 2] /= 2
        moved = cv2.warpAffine(small, shift, (width // 2, height // 2), borderMode=cv2.BORDER_REFLECT)
        half = length // 4 * 2 + 1
        kernel = (1, half) if vertical else (half, 1)
        moved = cv2.blur(cv2.blur(moved, kernel, borderType=cv2.BORDER_REFLECT), kernel, borderType=cv2.BORDER_REFLECT)
        blurred = cv2.resize(moved, (width, height), interpolation=cv2.INTER_LINEAR)
        if length > 24:
            return blurred
        sharp = cv2.warpAffine(picture, shift * [[1, 1, 2]] * 1.0, (width, height), borderMode=cv2.BORDER_REFLECT)
        weight = (length - 6) / 18
        return cv2.addWeighted(sharp, 1 - weight, blurred, weight, 0)
    return cv2.warpAffine(picture, shift, (width, height), borderMode=cv2.BORDER_REFLECT)


def _whip_path(p: float) -> float:
    return 3 * in_out_quint(p)


def zoom(a, b, p, ctx):
    """Flies through the outgoing picture; the incoming one grows out of its middle, with soft edges. Only the last few
    percent around it are mirrored, so that no frame stays visible while it settles. After the cut `a` is the last
    frame of its shot."""
    reach = 1.15 * ctx.options["strength"]  # in powers of e
    here, before = reach * in_out_quint(p), reach * in_out_quint(p - ctx.step)
    blur = min((here - before) * 0.9, 0.4)
    out = _radial_blur(_scale(a, math.exp(here)), blur)
    if b is None:
        return out
    size = math.exp(here - reach)
    height, width = b.shape[:2]
    small = _scale(_radial_blur(b, blur), size)
    feather = max(0.9 * (1 - size), 1e-4)  # in fractions of the small picture; gone when it fills the frame
    across, down = (
        np.clip((0.5 - np.abs((np.arange(n, dtype=np.float32) + 0.5) / n - 0.5) / size) / feather, 0, 1)
        for n in (width, height)
    )
    mask = np.outer(_smooth(down), _smooth(across)) * smooth((p - 0.48) / 0.14)
    mask = np.maximum(mask, smooth((size - 0.85) / 0.1))
    return _mix(out, small, cv2.convertScaleAbs(mask, alpha=255))


def push(a, b, p, ctx):
    direction = ctx.options["direction"]
    travel = smoother(p)
    out = np.empty_like(a)
    height, width = a.shape[:2]
    if direction in ("left", "right"):
        x = int(round(travel * width))
        if direction == "left":
            out[:, : width - x], out[:, width - x :] = a[:, x:], b[:, :x]
        else:
            out[:, x:], out[:, :x] = a[:, : width - x], b[:, width - x :]
    else:
        y = int(round(travel * height))
        if direction == "up":
            out[: height - y], out[height - y :] = a[y:], b[:y]
        else:
            out[y:], out[:y] = a[: height - y], b[height - y :]
    speed = (smoother(p) - smoother(p - ctx.step)) * (width if direction in ("left", "right") else height)
    return _directional_blur(out, speed * 0.4, direction in ("up", "down"))


def slide(a, b, p, ctx):
    """`b` covers `a`; `a` drifts at a third of the speed and darkens, which gives depth."""
    direction = ctx.options["direction"]
    travel = smoother(p)
    height, width = a.shape[:2]
    dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[direction]
    back = np.float32([[1, 0, dx * travel * width / 3], [0, 1, dy * travel * height / 3]])
    out = cv2.warpAffine(a, back, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    out = cv2.convertScaleAbs(out, alpha=1 - 0.55 * travel)
    x, y = int(round(-dx * (1 - travel) * width)), int(round(-dy * (1 - travel) * height))
    x0, x1, y0, y1 = max(x, 0), min(width + x, width), max(y, 0), min(height + y, height)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = b[y0 - y : y1 - y, x0 - x : x1 - x]
    return out


def wipe(a, b, p, ctx):
    options = ctx.options
    height, width = a.shape[:2]
    if options["shape"] == "clock":
        return _clock(a, b, p, ctx)
    order = _wipe_order(options["shape"], width, height, options["angle"], tuple(options["center"]), ctx.seed)
    soft = max(options["softness"], 1.5 / max(width, height))
    # `order` tells when each pixel changes. The edge travels from -soft to 1 so both ends are clean.
    edge = smooth(p) * (1 + soft)
    alpha = cv2.convertScaleAbs(np.clip((edge - order) / soft, 0, 1), alpha=255)
    out = _mix(a, b, alpha)
    if options.get("color"):  # a coloured rim just ahead of the edge
        rim = np.clip(1 - np.abs(edge - order - soft / 2) / (soft * 0.75), 0, 1)
        color = np.full_like(out, ctx.colors["color"])
        out = _mix(out, color, cv2.convertScaleAbs(rim, alpha=255))
    return out


def _clock(a, b, p, ctx):
    """A hand turns once around the centre. Both sides of the opening have the same soft edge, in pixels: neither the
    first sliver, nor the last one, nor the fixed side at twelve o'clock is a hard line."""
    height, width = a.shape[:2]
    x, up = _around(width, height, tuple(ctx.options["center"]))
    soft = max(ctx.options["softness"], 3 / max(width, height))
    turn = 2 * math.pi * smooth(p)
    from_hand = math.sin(turn) * up - math.cos(turn) * x  # signed distances; positive where the hand has passed
    grow = smooth(min(turn, 2 * math.pi - turn) / 0.5) / 2  # the edge of a thin sliver lies inside of it
    if turn <= math.pi:
        shown = np.clip(np.minimum(x, from_hand) / soft + grow, 0, 1)
    else:
        shown = 1 - np.clip(np.minimum(-x, -from_hand) / soft + grow, 0, 1)
    out = _mix(a, b, cv2.convertScaleAbs(shown, alpha=255))
    if ctx.options.get("color"):
        ahead = math.sin(turn) * x + math.cos(turn) * up > 0
        rim = np.clip(1.5 - np.abs(from_hand) / soft, 0, 1) * ahead * min(grow * 2, 1)
        out = _mix(out, np.full_like(out, ctx.colors["color"]), cv2.convertScaleAbs(rim, alpha=255))
    return out


@lru_cache(maxsize=4)
def _around(width, height, center):
    """Position of each pixel around the centre, to the right and upwards, in fractions of the long side."""
    y, x = np.mgrid[0:height, 0:width].astype(np.float32) + 0.5
    unit = max(width, height)
    return (x - center[0] * width) / unit, (center[1] * height - y) / unit


def leak(a, b, p, ctx):
    """Three soft blobs of light drift across; the pictures dissolve under the brightest moment."""
    height, width = a.shape[:2]
    under = cv2.addWeighted(a, 1 - smooth((p - 0.3) / 0.4), b, smooth((p - 0.3) / 0.4), 0)
    light = _leak_light(width, height, p, ctx.colors["color"], ctx.seed)
    return _screen(under, light)


def glitch(a, b, p, ctx):
    """Digital damage: held for two frames at a time, strongest at the cut."""
    picture = a if b is None else b
    power = (1 - abs(p - 0.5) * 2) * ctx.options["strength"]
    rng = np.random.default_rng((ctx.seed, ctx.frame // 2))
    if power <= 0 or rng.random() > 0.35 + power:
        return picture
    height, width = picture.shape[:2]
    out = picture.copy()
    split = int(width * 0.012 * power * (1 + rng.random()))
    if split:
        out[:, split:, 2] = picture[:, :-split, 2]
        out[:, :-split, 0] = picture[:, split:, 0]
    unit = max(height // 72, 2)
    for _ in range(int(3 + 9 * power)):
        top = int(rng.integers(0, height - unit))
        size = unit * int(rng.integers(1, 7))
        shift = int(rng.normal(0, 0.07) * power * width)
        out[top : top + size] = np.roll(out[top : top + size], shift, axis=1)
    for _ in range(int(5 * power)):
        w, h = int(width * rng.uniform(0.04, 0.22)), unit * int(rng.integers(1, 4))
        x, y = int(rng.integers(0, width - w)), int(rng.integers(0, height - h))
        out[y : y + h, x : x + w] = (
            255 - out[y : y + h, x : x + w] if rng.random() < 0.3 else out[y : y + h, x : x + w][:, :, ::-1]
        )
    out[::3] = cv2.convertScaleAbs(out[::3], alpha=1 - 0.25 * min(power, 1))
    return out


def match(a, b, p, ctx):
    """Moves and scales both pictures so that their shared object overlaps, with a short dissolve in the middle."""
    start, end = ctx.anchors
    if start is None or end is None or min(start[2], end[2]) <= 0:
        return crossfade(a, b, p, ctx)
    # A shrunk picture would show its borders. So the object grows to the size at which both pictures fill the frame,
    # stays there for the dissolve, then takes its size in the incoming picture.
    shared = max(_filling_radius(anchor, _between(start, end, t)) for t in (0.4, 0.5, 0.6) for anchor in (start, end))
    if p < 0.5:
        radius = start[2] * (shared / start[2]) ** smooth(p / 0.4)
    else:
        radius = shared * (end[2] / shared) ** smooth((p - 0.6) / 0.4)
    x, y = _between(start, end, p)
    height, width = a.shape[:2]
    layers = []
    for picture, (ax, ay, ar), visible in ((a, start, p < 0.6), (b, end, p > 0.4)):
        if visible:
            scale = min(max(radius, _filling_radius((ax, ay, ar), (x, y))) / ar, 6.0)
            matrix = np.float32([[scale, 0, (x - ax * scale) * width], [0, scale, (y - ay * scale) * height]])
            layers.append(cv2.warpAffine(picture, matrix, (width, height), borderMode=cv2.BORDER_REFLECT))
    if len(layers) == 1:
        return layers[0]
    weight = smooth((p - 0.4) / 0.2)
    return cv2.addWeighted(layers[0], 1 - weight, layers[1], weight, 0)


def _between(start, end, p):
    travel = smoother(p)
    return tuple(start[i] + (end[i] - start[i]) * travel for i in (0, 1))


def _filling_radius(anchor, position):
    """The smallest size of the object, once moved to `position`, with which its picture still fills the frame."""
    scale = 1.0
    for at, to in zip(anchor[:2], position):
        at = min(max(at, 0.02), 0.98)
        scale = max(scale, to / at, (1 - to) / (1 - at))
    return anchor[2] * scale


TRANSITIONS = {
    "cut": cut, "crossfade": crossfade, "dip": dip, "flash": flash, "whip": whip, "zoom": zoom, "push": push,
    "slide": slide, "wipe": wipe, "leak": leak, "glitch": glitch, "match": match,
}  # fmt: skip


# --- helpers -------------------------------------------------------------------------------------------------------


def _tint(picture, color, amount):
    return cv2.addWeighted(picture, 1 - amount, np.full_like(picture, color), amount, 0)


def _mix(a, b, alpha):
    """Per-pixel blend with an 8-bit mask."""
    weight = cv2.merge([alpha, alpha, alpha])
    return cv2.add(cv2.multiply(a, 255 - weight, scale=1 / 255), cv2.multiply(b, weight, scale=1 / 255))


def _screen(picture, light):
    return 255 - cv2.multiply(255 - picture, 255 - light, scale=1 / 255)


def _scale(picture, scale):
    height, width = picture.shape[:2]
    matrix = np.float32([[scale, 0, (1 - scale) * width / 2], [0, scale, (1 - scale) * height / 2]])
    return cv2.warpAffine(picture, matrix, (width, height), borderMode=cv2.BORDER_REFLECT)


def _radial_blur(picture, amount):
    """Averages 32 zooms between 1 and exp(amount), in 5 doubling passes. It only zooms in: no border comes into view."""
    if amount < 0.004:
        return picture
    height, width = picture.shape[:2]
    small = cv2.resize(picture, (width // 2, height // 2), interpolation=cv2.INTER_AREA) if amount > 0.03 else picture
    for step in (amount / 2 ** (i + 1) for i in range(5)):
        small = cv2.addWeighted(small, 0.5, _scale(small, math.exp(step)), 0.5, 0)
    return small if small.shape == picture.shape else cv2.resize(small, (width, height))


def _smooth(x):
    return x * x * (3 - 2 * x)


def _directional_blur(picture, length, vertical):
    size = int(length) // 2 * 2 + 1
    if size < 3:
        return picture
    return cv2.blur(picture, (1, size) if vertical else (size, 1), borderType=cv2.BORDER_REFLECT)


@lru_cache(maxsize=8)
def _wipe_order(shape, width, height, angle, center, seed):
    """For each pixel, the moment (0..1) at which a wipe reaches it."""
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    unit = max(width, height)
    x, y = (x - center[0] * width) / unit, (y - center[1] * height) / unit
    turn = math.radians(angle)
    along = x * math.cos(turn) + y * math.sin(turn)
    if shape == "circle":
        order = np.hypot(x, y)
    elif shape == "diamond":
        order = np.abs(x) + np.abs(y)
    elif shape == "blinds":
        order = (along * 9) % 1 + (along - along.min()) * 0.9
    elif shape == "luma":  # organic, like ink in water
        rng = np.random.default_rng(seed)
        order = along * 0.9
        for cells, weight in ((3, 0.5), (7, 0.25), (16, 0.1), (40, 0.03)):
            grid = rng.random((max(int(cells * height / unit), 2), max(int(cells * width / unit), 2)), dtype=np.float32)
            order = order + weight * cv2.resize(grid, (width, height), interpolation=cv2.INTER_CUBIC)
    else:
        order = along
    return ((order - order.min()) / (order.max() - order.min())).astype(np.float32)


def _leak_light(width, height, p, color, seed):
    rng = np.random.default_rng(seed)
    scale = 160 / max(width, height)
    w, h = max(int(width * scale), 2), max(int(height * scale), 2)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = x / max(w, h), y / max(w, h)
    side = 1 if rng.random() < 0.5 else -1
    envelope = math.sin(math.pi * clamp(p)) ** 1.6
    light = np.zeros((h, w, 3), np.float32)
    base = np.float32(color)
    for i in range(3):
        travel = (p - 0.5) * rng.uniform(0.7, 1.3) * side
        cx = 0.5 + travel + rng.uniform(-0.2, 0.2)
        cy = h / max(w, h) * rng.uniform(0.1, 0.9)
        rx, ry = rng.uniform(0.22, 0.42), rng.uniform(0.35, 0.7)
        blob = np.exp(-(((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2))
        warm = base * (1, 1, 1) if i else base * 0.35 + np.float32((190, 225, 255)) * 0.65  # one white-hot core
        light += blob[..., None] * warm * (1.15 if i == 0 else 0.8)
    light = 1 - np.exp(-light / 255 * envelope * 1.1)  # rolls off like film instead of clipping
    return np.clip(cv2.resize(light, (width, height), interpolation=cv2.INTER_CUBIC) * 255, 0, 255).astype(np.uint8)
