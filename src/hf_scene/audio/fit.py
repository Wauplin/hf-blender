"""Fit any track (generated or brought by the user) to the exact length of a film, on its own beats."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy import signal

from .beats import BeatGrid, detect_beats
from .dsp import SR, n_samples


def read_audio(path: str | Path) -> np.ndarray:
    """Any wav, flac, ogg or mp3 as stereo float at 48 kHz (convert m4a with ffmpeg first)."""
    import soundfile as sf

    x, rate = sf.read(path, always_2d=True)
    x = np.repeat(x, 2, axis=1) if x.shape[1] == 1 else x[:, :2]
    if rate != SR:
        g = np.gcd(rate, SR)
        x = signal.resample_poly(x, SR // g, rate // g, axis=0)
    return x


def _join(a: np.ndarray, b: np.ndarray, at: int, fade: int) -> np.ndarray:
    """a until sample `at`, then b (whose first `fade` samples overlap the end of a)."""
    fade = min(fade, at, len(b))
    u = np.linspace(0, np.pi / 2, fade)[:, None]
    return np.vstack([a[: at - fade], a[at - fade : at] * np.cos(u) + b[:fade] * np.sin(u), b[fade:]])


def fit_to_duration(
    x: np.ndarray,
    duration: float,
    grid: BeatGrid | None = None,
    *,
    start_on_downbeat: bool = True,
    keep_ending: bool = True,
    fade_out: float = 1.5,
) -> tuple[np.ndarray, BeatGrid]:
    """Trim or loop on downbeats so that the track lasts exactly `duration` seconds.

    The first downbeat moves to 0. With `keep_ending`, a whole number of bars is cut from (or repeated in) the middle, so
    the real ending of the track is kept; the piece that remains is at most one bar, hidden in the fade-out.
    Returns the audio and its new grid. The tempo never changes.
    """
    grid = grid or detect_beats(x)
    beat = grid.beat_s
    if start_on_downbeat and grid.downbeats:
        first = grid.time(grid.downbeats[0])
        x = x[max(0, n_samples(first) if first > 0 else 0) :]
        offset = 0.0 if first >= 0 else first
    else:
        offset = grid.offset
    # drop digital silence at the end, or loops would contain it
    loud = np.flatnonzero(np.abs(x).max(axis=1) > 10 ** (-50 / 20))
    x = x[: loud[-1] + 1] if len(loud) else x
    want, bar, fade = n_samples(duration), 4 * beat, n_samples(0.03)

    def at(bars: float) -> int:
        return max(0, int(round((offset + bars * bar) * SR)))

    joins = []
    bars = int((len(x) / SR - offset) / bar)
    if len(x) > want and keep_ending and bars >= 8:
        cut = int((len(x) - want) / SR / bar)
        first = max(4, (bars - cut) // 2 // 4 * 4)
        if cut and first + cut < bars:
            joins.append(round(offset + first * bar, 4))
            x = _join(x, x[at(first + cut) - fade :], at(first), fade)
            bars -= cut
    guard = 0
    while len(x) < want and bars >= 4 and guard < 64:
        missing = int(np.ceil((want - len(x)) / SR / bar - 1e-6))
        body = max(1, min(missing, max(4, (bars - 2) // 4 * 4)))
        first = max(0, bars - 2 - body) if keep_ending else max(0, bars - body)
        joins.append(round(offset + (first + body) * bar, 4))
        x = _join(x, x[max(0, at(first) - fade) :], at(first + body), fade)
        bars += body
        guard += 1
    if len(x) < want:
        x = np.vstack([x, np.zeros((want - len(x), 2))])
    x = x[:want].copy()
    k = min(n_samples(fade_out), want)
    x[-k:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, k)))[:, None]
    head = min(n_samples(0.004), want)
    x[:head] *= np.linspace(0, 1, head)[:, None]
    out = BeatGrid(grid.bpm, duration, round(offset, 4), info={**grid.info, "joins": joins})
    out.downbeats = list(range(0 if start_on_downbeat else (grid.downbeats or [0])[0], len(out.beats), 4))
    return x, out
