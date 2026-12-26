"""Easing curves of the compositor, from 0 to 1. Inputs outside 0..1 are clamped."""

from __future__ import annotations

import math


def clamp(x: float) -> float:
    return min(max(x, 0.0), 1.0)


def smooth(x: float) -> float:
    x = clamp(x)
    return x * x * (3 - 2 * x)


def smoother(x: float) -> float:
    x = clamp(x)
    return x**3 * (x * (6 * x - 15) + 10)


def out_cubic(x: float) -> float:
    return 1 - (1 - clamp(x)) ** 3


def out_quint(x: float) -> float:
    return 1 - (1 - clamp(x)) ** 5


def in_cubic(x: float) -> float:
    return clamp(x) ** 3


def in_out_quint(x: float) -> float:
    x = clamp(x)
    return 16 * x**5 if x < 0.5 else 1 - (2 - 2 * x) ** 5 / 2


def in_out_sine(x: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * clamp(x))


def ramp(t: float, start: float, length: float) -> float:
    """Linear progress of an animation that starts at `start` and lasts `length`."""
    return clamp((t - start) / length) if length > 0 else float(t >= start)
