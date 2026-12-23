"""The soundtrack: music composed by hf_blender.audio on the cuts of film.toml, plus the sounds of a can and of its juice.

    uv run --with numpy --with scipy --with soundfile python examples/films/social-ad/audio/make_audio.py
"""

from pathlib import Path

import numpy as np
import soundfile

from hf_blender.audio import make_soundtrack, master
from hf_blender.audio.dsp import SR, bandpass, db, highpass, n_samples, pan, reverb, sine, sweep_lowpass
from hf_blender.audio.sfx import impact, shimmer, whoosh
from hf_blender.film import spec, timeline

HERE = Path(__file__).resolve().parent
FILM = timeline.build(spec.load(HERE.parent))
AT = {clip.shot.id: clip.start / FILM.fps for clip in FILM.clips}
frame = lambda shot, n: AT[shot] + n / FILM.fps  # noqa: E731
ENERGY = {"slam": 0.82, "frost": 0.36, "crack": 0.30, "layers": 0.72, "yuzu": 1.0, "lime": 1.0, "mandarin": 1.0,
          "pomelo": 1.0, "swirl": 0.86, "family": 1.0}  # fmt: skip


def bubbles(rng, seconds, rate, low, high):
    """Each bubble is a short sine that rises, as a real one does when it reaches the surface."""
    out = np.zeros((n_samples(seconds + 0.2), 2))
    for _ in range(int(rate * seconds)):
        start = n_samples(seconds * rng.power(0.45))
        f, length = np.exp(rng.uniform(np.log(low), np.log(high))), rng.uniform(0.012, 0.05)
        n = n_samples(length)
        t = np.arange(n) / SR
        tone = sine(f * (1 + 2.5 * t / length * 0.2), n) * np.exp(-t / (length * 0.25)) * rng.uniform(0.2, 1)
        out[start : start + n] += pan(tone, rng.uniform(-0.8, 0.8))
    return out


def splash(rng, seconds=1.7):
    """A slap, a dark body of water, then a bright rain of drops."""
    n = n_samples(seconds)
    t = np.arange(n) / SR
    noise = rng.standard_normal((n, 2))
    body = sweep_lowpass(noise, 500 + 6500 * np.exp(-t / 0.16), 0.9) * (np.exp(-t / 0.22) * np.minimum(t / 0.006, 1))[:, None]
    rain = highpass(noise, 3200) * (np.exp(-t / 0.42) * np.minimum(t / 0.10, 1) * 0.30)[:, None]
    grains = np.repeat(rng.uniform(0, 1, n // 400 + 1) ** 3, 400)[:n, None]
    plop = pan(sine(170 * np.exp(-t / 0.18) + 62, n) * np.exp(-t / 0.13)) * 1.1
    out = body + rain * (0.4 + grains) + plop
    drops = bubbles(rng, seconds - 0.3, 70, 700, 3800)[:n] * 0.22
    out[: len(drops)] += drops
    return unit(out + reverb(out, 0.9, 6000, seed=2) * 0.18)


def can_open(rng, seconds=1.6):
    """Tick of the tab, crack of the metal, then the gas."""
    n = n_samples(seconds)
    t = np.arange(n) / SR
    ring = sum(sine(f, n) * np.exp(-t / d) * a for f, d, a in ((1870, 0.030, 1), (3150, 0.022, 0.8), (4420, 0.016, 0.6), (690, 0.028, 0.9)))
    crack = highpass(rng.standard_normal(n), 1500) * np.exp(-t / 0.011) * 1.4
    gas = bandpass(rng.standard_normal((n, 2)), 3400, 13000) * (np.minimum(t / 0.012, 1) * (0.95 * np.exp(-t / 0.10) + 0.30 * np.exp(-t / 0.55)))[:, None]
    fizz = highpass(bubbles(rng, seconds - 0.25, 420, 4000, 11000), 3000)[:n] * 0.30
    out = pan(ring * 0.55 + crack) + gas * 1.1
    out[: len(fizz)] += fizz
    return unit(out)


def slosh(rng, seconds=1.0):
    n = n_samples(seconds)
    u = np.arange(n) / n
    swell = np.sin(np.pi * u) ** 1.4
    x = sweep_lowpass(rng.standard_normal((n, 2)), 260 + 1500 * swell * (1 + 0.35 * np.sin(u * 34)), 2.6) * swell[:, None]
    gulps = bubbles(rng, seconds * 0.85, 34, 260, 900)[:n] * 0.45
    x[: len(gulps)] += gulps
    return unit(x)


def tick(rng):
    n = n_samples(0.12)
    t = np.arange(n) / SR
    return unit(pan(sine(2300, n) * np.exp(-t / 0.010) + sine(3700, n) * np.exp(-t / 0.006) * 0.6))


def unit(x):
    return x / np.abs(x).max()


def main():
    seconds = FILM.seconds
    sections = [{"name": shot, "start": at, "energy": ENERGY[shot]} for shot, at in AT.items()]
    track = make_soundtrack("upbeat", 120, seconds, sections, seed=11, key="A", auto_sfx=False)
    music = track.music.copy()
    t = np.arange(len(music)) / SR
    # The music holds its breath before the can opens, and before the flavours.
    for start, end, floor in ((AT["crack"] + 0.02, frame("crack", 11), -26), (frame("layers", 74), AT["yuzu"], -20)):
        gap = np.clip((t - start) / 0.03, 0, 1) * np.clip((end - t) / 0.004, 0, 1)
        music *= (1 + (db(floor) - 1) * gap)[:, None]
    rng = np.random.default_rng(5)
    events = [  # sound, time of its anchor, level in dB
        (whoosh(rng, 0.5), frame("slam", 3), -12),
        ((splash(rng), 0), frame("slam", 4), -3),
        (impact(rng, 1.4, 45), frame("slam", 4), -5),
        (whoosh(rng, 0.7), AT["frost"], -14),
        (shimmer(rng, 1.6, 81), AT["frost"] + 0.1, -20),
        ((tick(rng), 0), frame("crack", 2), -12),
        ((can_open(rng), 0), frame("crack", 10), -3),
        (whoosh(rng, 0.6), frame("layers", 8), -10),
        *(((tick(rng), 0), AT["layers"] + s, -15) for s in (0.5, 1.0, 1.5)),
        ((slosh(rng, 0.9)[::-1], n_samples(0.6)), frame("layers", 78), -13),
        ((can_open(rng, 0.5)[: n_samples(0.09)], 0), frame("layers", 85), -9),
        *((whoosh(rng, 0.42), AT[s], -11) for s in ("yuzu", "lime", "mandarin", "pomelo")),
        (impact(rng, 0.8, 45), AT["yuzu"], -7),
        ((slosh(rng, 1.4), n_samples(0.45)), AT["swirl"] + 0.25, -8),
        (whoosh(rng, 0.7), AT["family"], -11),
        ((splash(rng, 1.2), 0), AT["family"] + 0.1, -13),
        *(((tick(rng), 0), frame("family", 9 + 2 * i), -17) for i in range(4)),
        (shimmer(rng, 2.0, 81), AT["family"] + 0.5, -18),
    ]
    effects, duck = np.zeros_like(music), np.ones(len(music))
    for (sound, anchor), at, level in events:
        start = round(at * SR) - anchor
        skip, begin = max(0, -start), max(0, start)
        piece = sound[skip : skip + len(music) - begin] * db(level)
        effects[begin : begin + len(piece)] += piece
        if level > -6:  # the loud ones push the music back
            duck[begin : begin + len(piece)] *= 1 - 0.5 * np.exp(-np.arange(len(piece)) / SR / 0.22)
    final = master(music * duck[:, None] + effects, -14.0)
    final *= np.clip((seconds - t) / 0.35, 0, 1)[:, None] ** 0.6
    soundfile.write(HERE / "solzu.flac", final, SR, subtype="PCM_16")
    print(f"{seconds:.2f} s, {track.grid.info['key']}, last chord at {track.grid.info['final_hit']} s")


if __name__ == "__main__":
    main()
