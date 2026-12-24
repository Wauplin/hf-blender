"""The soundtrack: quiet music composed by hf_blender.audio, small sounds of paper and plastic on what moves, and the narration on top.

    uv run --with numpy --with scipy --with soundfile python examples/films/how-it-works/audio/make_audio.py
"""

import sys
from pathlib import Path

import numpy as np
import soundfile

from hf_blender.audio import make_soundtrack, mix
from hf_blender.audio.dsp import SR, bandpass, db, highpass, n_samples, pan, sine
from hf_blender.audio.master import loudness
from hf_blender.audio.sfx import shimmer, whoosh

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "shots"))
import timing  # noqa: E402  the same clock as the picture

ENERGY = {"write": 0.30, "price": 0.42, "fleet": 0.62, "film": 0.55, "bill": 0.45, "change": 0.50, "loop": 0.75}


def unit(x):
    return x / np.abs(x).max()


def tap(rng, pitch=520, seconds=0.16):
    """A small piece of soft plastic put down on the board."""
    n = n_samples(seconds)
    t = np.arange(n) / SR
    body = sine(pitch, n) * np.exp(-t / 0.020) + 0.5 * sine(pitch * 2.41, n) * np.exp(-t / 0.009)
    return unit(pan(body, rng.uniform(-0.3, 0.3)) + bandpass(rng.standard_normal((n, 2)), 900, 4200) * np.exp(-t / 0.005)[:, None] * 0.35)


def flick(rng, seconds=0.09):
    """A sheet of paper that slides past."""
    n = n_samples(seconds)
    u = np.arange(n) / n
    return unit(bandpass(rng.standard_normal(n), rng.uniform(1500, 2600), 7500)[:, None] * (np.sin(np.pi * u) ** 1.5 * (1 - u))[:, None] * np.array([[1, 1]]))


def printer(rng, seconds=0.85):
    """Three pulls of the ticket."""
    n = n_samples(seconds)
    t = np.arange(n) / SR
    gate = np.exp(-((t * 3 / seconds) % 1) * 3.0)
    motor = np.sign(sine(96, n)) * 0.3 + sine(192, n) * 0.4
    return unit(highpass(pan(motor * gate), 120) * 0.5 + bandpass(rng.standard_normal((n, 2)), 1800, 6000) * gate[:, None] * 0.35)


def main():
    rng, at = np.random.default_rng(8), timing.STARTS
    cuts = [*at.values(), timing.END]
    sections = [{"name": s, "start": a, "energy": ENERGY[s]} for s, a in at.items()]
    track = make_soundtrack("lofi", 100, timing.END, sections, seed=4, key="D", auto_sfx=False)
    music = track.music
    effects = np.zeros_like(music)

    def put(sound, when, level, anchor=0):
        start = max(round(when * SR) - anchor, 0)
        piece = sound[: max(len(effects) - start, 0)] * db(level)
        effects[start : start + len(piece)] += piece

    for cut in cuts[1:-1]:  # the camera travels
        sound, peak = whoosh(rng, 1.1)
        put(sound, cut + 0.1, -17, peak)
    put(tap(rng, 330), 0.22, -8)  # the wish lands
    for i in range(5):  # a line of code, then its part of the scene
        for k in range(6):
            put(tap(rng, 1900 + 200 * (k % 3), 0.05), 1.72 + 0.52 * i + 0.075 * k, -24)
        put(tap(rng, 440 + 60 * i), 1.72 + 0.52 * i + 0.50, -13)
    for i in range(5):  # sampled frames
        put(tap(rng, 523 * 2 ** ((0, 2, 4, 7, 9)[i] / 12)), 5.4 + 1.55 + 0.24 * i + 0.4, -9)
    put(printer(rng), 5.4 + 3.55, -15)
    for k in range(115):  # every frame of the fleet has its sound
        put(flick(rng), timing.made(k)[1], -21 + rng.uniform(-2, 2))
        if k % 5 == 0:
            put(tap(rng, 620, 0.08), timing.made(k)[1] + timing.FLIGHT + 0.2, -22)
    for i, when in enumerate((21.45, 22.25)):
        put(tap(rng, 440 * (1 + 0.5 * i)), when, -10)
    for i in range(10):
        put(tap(rng, 700 - 26 * i, 0.1), 24.5 + 0.09 * abs(i - 2), -17)
    put(tap(rng, 392), 28.75, -9)
    for r in range(3):
        put(flick(rng, 0.2), 28.6 + 1.05 + 0.32 * r, -12)
        put(tap(rng, 523 + 90 * r), 28.6 + 1.5 + 0.32 * r, -12)
    for i in range(10):
        put(tap(rng, 262 * 2 ** ((0, 2, 4, 7, 9, 12, 14, 16, 19, 21)[i] / 12)), 33.55 + 0.055 * i + 0.2, -13)
    glow, anchor = shimmer(rng, 2.4, 74)
    put(glow, 34.2, -22, anchor)

    voice, rate = soundfile.read(HERE / "narration.flac", always_2d=True)
    assert rate == SR, rate
    voice = np.repeat(voice, 2, axis=1) if voice.shape[1] == 1 else voice
    bed = music * db(-18 - loudness(music)) + effects * db(-2)
    final = mix(bed, voice, duck_db=7, music_lufs=-21, voice_lufs=-16, target_lufs=-14)
    t = np.arange(len(final)) / SR
    final *= np.clip((timing.END - t) / 0.5, 0, 1)[:, None] ** 0.6
    soundfile.write(HERE / "film.flac", final, SR, subtype="PCM_16")
    print(f"{len(final) / SR:.2f} s, {loudness(final):.1f} LUFS, music {track.grid.info['key']}, last chord {track.grid.info['final_hit']} s")


if __name__ == "__main__":
    main()
