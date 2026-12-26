"""Sound effects for cuts and events, tuned to the key of the music.

Every effect returns `(audio, anchor)`: `anchor` is the sample that must land on the event time. A whoosh is anchored
on its loudest moment (the cut), a riser on its end, an impact on its first sample.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from .dsp import (
    SR,
    adsr,
    db,
    decay_env,
    highpass,
    lowpass,
    midi_hz,
    n_samples,
    pan,
    reverb,
    saturate,
    sine,
    sweep_lowpass,
)
from .instruments import _norm


def whoosh(rng, seconds=0.9, note=48):
    n = n_samples(seconds)
    peak = int(n * 0.58)
    t = np.arange(n)
    env = np.where(t < peak, (t / peak) ** 2.6, np.exp(-(t - peak) / (n * 0.13)))
    noise = lowpass(rng.standard_normal((n, 2)), 9000, 1)
    x = highpass(sweep_lowpass(noise, 300 + 6500 * env, 2.2), 130) * env[:, None]
    position = np.linspace(-0.85, 0.85, n) * rng.choice([-1, 1])  # flies across the picture
    x *= np.stack([np.sqrt(np.clip(1 - position, 0, 2)), np.sqrt(np.clip(1 + position, 0, 2))], axis=1)
    return _norm(x * adsr(n, 0.02, 9, 1, 0.08)[:, None]), peak


def impact(rng, seconds=2.6, note=36):
    n = n_samples(seconds)
    t = np.arange(n) / SR
    f = midi_hz(note)
    while f > 62:
        f /= 2
    boom = sine(f * (1 + 1.6 * np.exp(-t / 0.03)), n) * np.exp(-t / 0.55)
    crack = lowpass(rng.standard_normal((n, 2)), 3200) * np.exp(-t / 0.05)[:, None] * 0.7
    x = pan(saturate(boom, 2.0)) + crack
    x += reverb(crack + pan(boom) * 0.15, 2.0, 3500, seed=5) * 0.35
    return _norm(x * adsr(n, 0.0008, 9, 1, 0.7)[:, None]), 0


def riser(rng, seconds=2.0, note=60):
    n = n_samples(seconds)
    u = np.arange(n) / n
    noise = highpass(sweep_lowpass(rng.standard_normal((n, 2)), 250 * 2 ** (5.2 * u), 2.4), 180)
    f = midi_hz(note) * 2 ** (u**1.6)
    tone = sum(pan(sine(f * r, n) * a, p) for r, a, p in ((1, 0.5, -0.5), (1.006, 0.5, 0.5), (2.003, 0.25, 0)))
    pulse_rate = np.cumsum(4 + 14 * u**2) / SR
    tremolo = 0.72 + 0.28 * np.sin(2 * np.pi * pulse_rate)
    x = (noise * 0.9 + tone * 0.28) * (u**2.1 * tremolo)[:, None]
    return _norm(x * adsr(n, 0.02, 9, 1, 0.018)[:, None]), n


def click(rng, seconds=0.09, note=84):
    n = n_samples(seconds)
    t = np.arange(n) / SR
    x = sine(2100 + 1500 * np.exp(-t / 0.002), n) * np.exp(-t / 0.007) + sine(760, n) * np.exp(-t / 0.012) * 0.5
    x += highpass(rng.standard_normal(n), 3500) * np.exp(-t / 0.0016) * 0.4
    return _norm(x), 0


def shimmer(rng, seconds=2.4, note=72):
    """Upward sprinkle of tuned bells (fifths, octaves, ninths of `note`)."""
    n = n_samples(seconds)
    x = np.zeros((n, 2))
    steps = [0, 7, 12, 14, 19, 24, 26, 31]
    for i, step in enumerate(steps):
        start = n_samples(i * 0.045 + rng.uniform(0, 0.012))
        m = n - start
        f = midi_hz(note + step)
        tone = (sine(f, m) + 0.3 * sine(f * 2.76, m) * np.exp(-np.arange(m) / SR / 0.1)) * decay_env(
            m, 0.35, 0.002, 0.2
        )
        x[start:] += pan(tone, rng.uniform(-0.9, 0.9)) * (0.55 + 0.06 * i)
    return _norm((x + reverb(x, 1.8, 9000, seed=6) * 0.5) * adsr(n, 0.001, 9, 1, 0.5)[:, None]), 0


def sub_drop(rng, seconds=1.8, note=36):
    n = n_samples(seconds)
    t = np.arange(n) / SR
    x = sine(32 + 75 * np.exp(-t / 0.4), n) * adsr(n, 0.006, 9, 1, seconds * 0.6)
    return _norm(saturate(x, 1.8)), 0


SFX = {f.__name__: f for f in (whoosh, impact, riser, click, shimmer, sub_drop)}
#: Default level of each effect in the mix (dB relative to full scale, before mastering).
LEVELS = {"whoosh": -11, "impact": -6, "riser": -12, "click": -13, "shimmer": -14, "sub_drop": -8}
#: How far the music steps back under each effect (dB).
DUCK = {"whoosh": 1.5, "impact": 4.0, "riser": 1.0, "click": 0.0, "shimmer": 0.5, "sub_drop": 4.0}


def render_events(events: list[dict], n: int, tonic: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Place resolved events (`type`, `t`, optional `gain_db`, `seconds`). Returns (sfx, music gain curve)."""
    out, duck = np.zeros((n, 2)), np.ones(n)
    for i, event in enumerate(events):
        kind = event["type"]
        rng = np.random.default_rng([seed, 77, i])
        note = {"riser": 60, "shimmer": 72}.get(kind, 36) + tonic
        kwargs = {"seconds": event["seconds"]} if event.get("seconds") else {}
        audio, anchor = SFX[kind](rng, note=note, **kwargs)
        start = int(round(event["t"] * SR)) - anchor
        audio = audio * db(LEVELS[kind] + event.get("gain_db", 0))
        skip, begin = max(0, -start), max(0, start)
        end = min(n, begin + len(audio) - skip)
        if end <= begin:
            continue
        out[begin:end] += audio[skip : skip + end - begin]
        depth = 1 - db(-DUCK[kind])
        level = np.abs(audio).max(axis=1)[skip : skip + end - begin]
        follow = ndimage.maximum_filter1d(level, n_samples(0.04))
        duck[begin:end] *= 1 - depth * follow / (follow.max() + 1e-9)
    k = n_samples(0.02)
    smooth = np.convolve(np.pad(duck, k, mode="edge"), np.hanning(2 * k + 1) / np.hanning(2 * k + 1).sum(), "same")[
        k:-k
    ]
    return out, smooth
