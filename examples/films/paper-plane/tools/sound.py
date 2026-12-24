"""The soundtrack: our composer writes the music on the grid of the film, this file adds what each world sounds like.

    uv run --with numpy --with scipy --with soundfile python examples/films/paper-plane/tools/sound.py
"""

import json
from pathlib import Path

import numpy as np
import soundfile
from scipy import ndimage

from hf_blender.audio import check, make_soundtrack, master
from hf_blender.audio.dsp import (
    SR,
    add_at,
    bandpass,
    db,
    decay_env,
    highpass,
    lowpass,
    n_samples,
    pan,
    reverb,
    sine,
    sweep_lowpass,
)

BEAT, BEATS = 60 / 90, 60
FILM = Path(__file__).resolve().parents[1]
N = n_samples(BEATS * BEAT)
CUTS = {"desk": 0, "city": 12, "canyon": 20, "clockwork": 28, "reef": 36, "aurora": 44, "home": 52}
rng = np.random.default_rng(90)


def at(beat):
    return int(round(beat * BEAT * SR))


def gate(a, b, fade_in=0.25, fade_out=0.25):
    """1 between two beats, with short slopes (in beats)."""
    beat = np.arange(N) / SR / BEAT
    return np.interp(beat, [a - fade_in, a + 0.02, b - 0.02, b + fade_out], [0, 1, 1, 0])


def hiss(low, high, smooth=0.0, spread=2):
    x = bandpass(rng.standard_normal((N, spread)), low, high)
    if smooth:
        sway = ndimage.gaussian_filter1d(rng.standard_normal(N // 480 + 1), smooth * 100)
        sway = np.interp(np.arange(N), np.arange(len(sway)) * 480, sway / np.abs(sway).max())
        x = x * (0.62 + 0.38 * sway)[:, None]
    return x / np.sqrt((x**2).mean())


def crease(seconds, bright=1.0):
    """A fold being pressed: a swish made of many tiny cracks."""
    n = n_samples(seconds)
    t = np.linspace(0, 1, n)
    cracks = np.zeros(n)
    where = (rng.beta(2.2, 1.6, 170) * (n - 1)).astype(int)
    cracks[where] = rng.normal(0, 1, 170) * rng.random(170) ** 2
    cracks = bandpass(cracks, 1500, 9500 * bright) * 7
    swish = bandpass(rng.standard_normal(n), 1800, 7000 * bright) * np.sin(np.pi * t**1.5) ** 2 * 0.35
    return pan((cracks * np.sin(np.pi * t) + swish) * 0.5, rng.uniform(-0.3, 0.3))


def tick(high):
    n = n_samples(0.12)
    x = sine(3900 if high else 2900, n) * decay_env(n, 0.006) + 0.7 * sine(1240 if high else 930, n) * decay_env(n, 0.018)
    return pan(x + 0.3 * highpass(rng.standard_normal(n), 3000) * decay_env(n, 0.002), 0.35 if high else -0.35)


def bubble():
    n = n_samples(rng.uniform(0.05, 0.14))
    f = rng.uniform(380, 1100)
    return pan(sine(f * np.linspace(1, 1.7, n), n) * np.hanning(n), rng.uniform(-0.8, 0.8))


def music():
    sections = [
        {"name": "intro", "beats": 4, "energy": 0.12}, {"name": "lift", "beats": 4, "energy": 0.3}, {"name": "build", "beats": 4, "energy": 0.45},
        {"name": "city", "beats": 8, "energy": 0.72}, {"name": "canyon", "beats": 8, "energy": 0.85}, {"name": "clockwork", "beats": 8, "energy": 0.6},
        {"name": "reef", "beats": 8, "energy": 0.4}, {"name": "aurora", "beats": 8, "energy": 1.0}, {"name": "home", "beats": 8, "energy": 0.15},
    ]  # fmt: skip
    events = [
        {"type": "whoosh", "beat": 6.1, "gain_db": 1}, {"type": "riser", "beat": 12, "seconds": 2.2}, {"type": "impact", "beat": 12},
        {"type": "whoosh", "beat": 15.0, "gain_db": -2}, {"type": "whoosh", "beat": 17.4, "gain_db": -2}, {"type": "whoosh", "beat": 19.9, "gain_db": 2},
        {"type": "impact", "beat": 20, "gain_db": -2}, {"type": "whoosh", "beat": 24.3, "gain_db": 2}, {"type": "whoosh", "beat": 28, "gain_db": 3},
        {"type": "whoosh", "beat": 33.7, "gain_db": 1}, {"type": "sub_drop", "beat": 36, "gain_db": -6}, {"type": "riser", "beat": 44, "seconds": 2.6},
        {"type": "impact", "beat": 44, "gain_db": 1}, {"type": "shimmer", "beat": 44.2}, {"type": "whoosh", "beat": 48, "gain_db": 2},
        {"type": "shimmer", "beat": 52.2, "gain_db": -3},
    ]  # fmt: skip
    return make_soundtrack("cinematic", 90, BEATS * BEAT, sections, events, seed=SEED, key="D", auto_sfx=False)


SEED = 5


def build():
    score = music()
    x = np.array(score.audio, float)
    beat = np.arange(N) / SR / BEAT
    # under water the high notes stay above the surface
    cutoff = np.interp(beat, [35.9, 36.15, 41.5, 43.6, 44.0], [19000, 520, 900, 2400, 19000])
    wet = sweep_lowpass(x, cutoff, 0.75) * 1.25
    inside = gate(36, 44, 0.08, 0.05)[:, None]
    x = x * (1 - inside) + wet * inside

    world = np.zeros((N, 2))
    world += hiss(2500, 11000) * gate(12, 20)[:, None] * db(-37)  # rain, far and near
    world += lowpass(hiss(60, 400, 0.6), 300) * gate(12, 20)[:, None] * db(-34)
    for _ in range(420):
        n = n_samples(0.02)
        add_at(world, pan(sine(rng.uniform(1800, 5200), n) * decay_env(n, 0.004), rng.uniform(-1, 1)), at(rng.uniform(12, 20)), db(rng.uniform(-46, -32)))
    world += hiss(180, 1100, 0.5) * gate(20, 28, 0.2, 0.2)[:, None] * db(-32)
    world += hiss(300, 1700, 0.8) * gate(44, 52, 0.1, 1.0)[:, None] * db(-34)
    world += hiss(40, 260, 0.4) * gate(36, 44, 0.1, 0.05)[:, None] * db(-25)
    for _ in range(120):
        add_at(world, bubble(), at(36 + 8 * rng.random() ** 1.3), db(rng.uniform(-38, -26)))
    clock = np.zeros((N, 2))
    for k in range(17):
        add_at(clock, tick(k % 2 == 0), at(28 + k / 2), db(-13 if k % 2 == 0 else -16))
    world += clock + reverb(clock, 1.4, 6000, seed=3) * db(-8)

    # the paper: folds, launch, the air on its edges, and the folds coming undone
    paper = np.zeros((N, 2))
    for b, length, level in ((0.62, 0.55, -13), (0.88, 0.5, -14), (1.9, 0.5, -13), (2.15, 0.5, -14), (3.1, 0.65, -12), (4.15, 0.45, -10),
                             (56.7, 0.4, -15), (57.1, 0.5, -15), (57.6, 0.5, -15), (57.85, 0.5, -16), (58.3, 0.45, -16), (58.55, 0.4, -17)):  # fmt: skip
        add_at(paper, crease(length), at(b), db(level))
    flutter = 0.5 + 0.5 * np.sin(2 * np.pi * np.cumsum(17 + 6 * np.sin(beat * 1.7)) / SR)
    speed = np.interp(beat, [5.6, 6.6, 12, 20, 28, 35.9, 36.2, 43.9, 44.1, 48, 52, 55, 56.5], [0, 0.8, 1, 1.1, 0.7, 0.7, 0.05, 0.1, 1, 1.2, 0.8, 0.35, 0])
    paper += hiss(700, 3800) * (speed * (0.55 + 0.45 * flutter))[:, None] * db(-37)
    paper += reverb(paper, 0.8, 7000, seed=8) * db(-12)

    out = x + world + paper
    out[-at(0.6) :] *= np.linspace(1, 0, at(0.6))[:, None] ** 1.5  # silence meets silence when the film loops
    return score, master(out)


if __name__ == "__main__":
    score, out = build()
    (FILM / "audio").mkdir(exist_ok=True)
    soundfile.write(FILM / "audio/flight.ogg", out[:N], SR, format="OGG", subtype="VORBIS", compression_level=0.3)
    print(json.dumps(check(out), indent=1, default=str))
