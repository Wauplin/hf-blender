"""Beat grids: made with the music, or detected in a track the user brings."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from scipy import signal

from .dsp import SR


@dataclass
class BeatGrid:
    """Constant tempo. Beat 0 is at `offset` seconds. Sections and downbeats are explicit."""

    bpm: float
    duration: float
    offset: float = 0.0
    downbeats: list[int] = field(default_factory=list)  # beat indices
    sections: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    info: dict = field(default_factory=dict)

    @property
    def beat_s(self) -> float:
        return 60.0 / self.bpm

    @property
    def beats(self) -> list[float]:
        count = int((self.duration - self.offset) / self.beat_s + 1e-6) + 1
        return [t for i in range(count) if (t := self.time(i)) < self.duration - 1e-6]

    def time(self, beat: float) -> float:
        return self.offset + beat * self.beat_s

    def beat(self, seconds: float) -> float:
        return (seconds - self.offset) / self.beat_s

    def frame(self, beat: float, fps: float) -> int:
        return int(round(self.time(beat) * fps))

    def snap(self, seconds: float, division: float = 1.0) -> float:
        """Nearest grid time; division=0.5 snaps to eighths, 4 to four-beat steps."""
        return self.time(round(self.beat(seconds) / division) * division)

    def to_dict(self) -> dict:
        data = asdict(self)
        data.update(
            version=1,
            beat_s=round(self.beat_s, 6),
            beats=[round(t, 5) for t in self.beats],
            downbeat_times=[round(self.time(b), 5) for b in self.downbeats],
        )
        return data

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=1) + "\n")

    @classmethod
    def load(cls, path: str | Path) -> BeatGrid:
        data = json.loads(Path(path).read_text())
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


def suggest_bpm(
    cuts: list[float], low: float = 80, high: float = 130, fps: float | None = None, top: int = 5
) -> list[dict]:
    """Tempos whose beats fall closest to existing cut times (seconds), best first.

    With `fps`, only tempos with a whole number of frames per beat are proposed, so that beats sit exactly on frames.
    """
    if fps:
        candidates = [60 * fps / k for k in range(1, int(60 * fps / low) + 1) if low <= 60 * fps / k <= high]
    else:
        candidates = list(np.arange(low, high + 0.01, 0.25))
    cuts_a = np.asarray([c for c in cuts if c > 0], dtype=float)
    scored = []
    for bpm in candidates:
        error = np.abs(cuts_a - np.round(cuts_a * bpm / 60) * 60 / bpm) if len(cuts_a) else np.zeros(1)
        scored.append(
            {
                "bpm": round(float(bpm), 4),
                "max_error_ms": round(float(error.max() * 1000), 1),
                "mean_error_ms": round(float(error.mean() * 1000), 1),
            }
        )
    # compare to the error a random grid would give (a quarter of a beat), or fast tempos always win
    return sorted(scored, key=lambda s: s["mean_error_ms"] * s["bpm"])[:top]


# Detection -----------------------------------------------------------------

_HOP = 256
_FFT = 1024


def _spectrogram(mono: np.ndarray) -> np.ndarray:
    pad = np.pad(mono, _FFT // 2)
    frames = np.lib.stride_tricks.sliding_window_view(pad, _FFT)[::_HOP]
    return np.abs(np.fft.rfft(frames * np.hanning(_FFT), axis=1)) / (_FFT / 4)


def onset_strength(mono: np.ndarray) -> tuple[np.ndarray, float]:
    """Spectral flux on log-compressed bands. Returns (envelope, frames per second)."""
    spec = _spectrogram(mono)
    freqs = np.fft.rfftfreq(_FFT, 1 / SR)
    edges = np.geomspace(40, 16000, 33)
    bands = np.stack(
        [spec[:, (freqs >= lo) & (freqs < max(hi, lo + 47))].sum(axis=1) for lo, hi in zip(edges, edges[1:])], axis=1
    )
    log = np.log1p(200 * bands)
    flux = np.maximum(log[2:] - log[:-2], 0).mean(axis=1)
    flux = np.concatenate([[0], flux, [0]])
    flux -= signal.medfilt(flux, 61) if len(flux) > 61 else 0
    return np.maximum(flux, 0) / (flux.std() + 1e-9), SR / _HOP


def onset_times(mono: np.ndarray, threshold: float = 1.0) -> np.ndarray:
    """Onset times in seconds, refined to the steepest energy rise near each flux peak."""
    env, rate = onset_strength(mono)
    peaks, _ = signal.find_peaks(env, height=threshold, distance=int(0.05 * rate))
    out = []
    power = np.convolve(mono**2, np.ones(96) / 96, "same")
    for p in peaks:
        a, b = max(0, int((p / rate - 0.025) * SR)), int((p / rate + 0.025) * SR)
        seg = np.sqrt(power[a:b:16])
        if len(seg) > 8:
            out.append((a + 16 * int(np.argmax(np.diff(seg)))) / SR)
    return np.array(out)


def detect_beats(audio: np.ndarray, low: float = 60, high: float = 180, beats_per_bar: int = 4) -> BeatGrid:
    """Constant-tempo beat grid of a track (stereo or mono, 48 kHz).

    Good for produced music with a pulse. `info.confidence` is the onset strength on the beats relative to the average
    (1 = nothing found). Below about 2.2 do not trust it: pass a narrow `low`..`high` around the tempo you know.
    """
    mono = audio.mean(axis=1) if audio.ndim == 2 else audio
    env, rate = onset_strength(mono)
    size = len(env)
    # autocorrelation picks a tempo region, with a mild preference around 110 bpm
    ac = signal.fftconvolve(env, env[::-1])[size - 1 :]
    lags = np.arange(int(rate * 60 / high), min(int(rate * 60 / low) + 1, size // 2))
    if not len(lags):
        raise ValueError("track too short to detect a tempo")
    prior = np.exp(-0.5 * (np.log2(rate * 60 / lags / 110) / 0.8) ** 2)
    harmonic = ac[lags] + 0.5 * ac[np.minimum(2 * lags, size - 1)] + 0.25 * ac[np.minimum(4 * lags, size - 1)]
    score = harmonic * prior
    peaks, _ = signal.find_peaks(np.pad(score, 1, constant_values=score.min() - 1))
    best_lags = lags[peaks - 1][np.argsort(score[peaks - 1])[::-1][:7]]

    smooth = np.convolve(env, np.hanning(7) / np.hanning(7).sum(), "same")
    times = np.arange(size) / rate

    def comb(bpm: float, offsets: np.ndarray) -> np.ndarray:
        grid = offsets[:, None] + np.arange(0, times[-1] - 60 / bpm, 60 / bpm)[None, :]
        return np.interp(grid, times, smooth).mean(axis=1)

    def fitness(bpm: float, offsets: np.ndarray) -> np.ndarray:
        """Flux on the beats, plus on eighths and sixteenths (tells 90 from 112.5 bpm when sixteenths run)."""
        beats = comb(bpm, offsets)
        return beats + 0.5 * comb(bpm * 2, offsets) + 0.5 * comb(bpm * 4, offsets)

    background = 2 * smooth.mean()

    # a slower grid picks only the strongest beats: weigh by how many beats it explains
    def value(strength, bpm):
        return (strength - background) * bpm**0.6 * np.exp(-0.5 * (np.log2(bpm / 110) / 0.8) ** 2)

    centers = rate * 60 / best_lags
    step = max(0.02, 0.6 / max(times[-1], 1))
    tempos = np.concatenate([np.arange(center * 0.98, center * 1.02, step) for center in centers])
    promising = np.argsort(value(_rough_fitness(smooth, rate, tempos), tempos))[::-1][:80]
    best = (-1.0, 120.0, 0.0)
    for bpm in tempos[np.sort(promising)]:
        offsets = np.arange(0, 60 / bpm, 0.008)
        values = fitness(bpm, offsets)
        if value(values.max(), bpm) > best[0]:
            best = (float(value(values.max(), bpm)), float(bpm), float(offsets[values.argmax()]))
    _, bpm, offset = best
    if abs(bpm - round(bpm)) < 0.12:  # produced music nearly always has a whole tempo
        offsets = np.arange(0, 60 / round(bpm), 0.004)
        values = comb(round(bpm), offsets)
        if values.max() > 0.97 * comb(bpm, np.array([offset]))[0]:
            bpm, offset = float(round(bpm)), float(offsets[values.argmax()])

    # refine the phase on exact onsets
    beat_s = 60 / bpm
    onsets = onset_times(mono)
    if len(onsets):
        error = (onsets - offset + beat_s / 2) % beat_s - beat_s / 2
        near = np.abs(error) < 0.03
        if near.sum() > 4:
            offset += float(np.median(error[near]))
    offset %= beat_s
    if beat_s - offset < 0.02:
        offset -= beat_s

    # downbeat: the phase with the strongest bass hits and harmony changes
    count = int((times[-1] - offset) / beat_s)
    spec = _spectrogram(mono)
    freqs = np.fft.rfftfreq(_FFT, 1 / SR)
    bass = np.log1p(100 * spec[:, (freqs > 30) & (freqs < 160)].sum(axis=1))
    rise = np.maximum(np.concatenate([[0] * 8, bass[8:] - bass[:-8]]), 0)
    chroma = _beat_chroma(mono, offset, beat_s, count)
    novelty = (
        np.concatenate([[0], 1 - (chroma[1:] * chroma[:-1]).sum(axis=1)]) if count > 1 else np.zeros(max(count, 1))
    )
    hits = np.array(
        [
            rise[int(max(0, (offset + i * beat_s) * rate)) : int((offset + i * beat_s) * rate) + 14].max(initial=0)
            for i in range(len(novelty))
        ]
    )
    combined = hits / (hits.std() + 1e-9) * 0.5 + novelty / (novelty.std() + 1e-9)
    phase = int(
        np.argmax(
            [combined[p::beats_per_bar].mean() if len(combined[p::beats_per_bar]) else -9 for p in range(beats_per_bar)]
        )
    )

    duration = len(mono) / SR
    near_grid = comb(bpm, np.array([offset]))[0] / (smooth.mean() + 1e-9)
    grid = BeatGrid(round(bpm, 3), round(duration, 4), round(offset, 4))
    grid.downbeats = list(range(phase, len(grid.beats), beats_per_bar))
    grid.info = {"source": "detected", "confidence": round(float(near_grid), 2)}
    return grid


def _rough_fitness(smooth: np.ndarray, rate: float, tempos: np.ndarray, harmonics: int = 28) -> np.ndarray:
    """What `fitness` of detect_beats gives at the best offset, for many tempos at once. The mean on a regular grid is a sum over the
    harmonics of its tempo in the spectrum; those of the eighths and sixteenths are every second and every fourth one."""
    padded = 2 ** int(np.ceil(np.log2(8 * len(smooth))))
    spectrum = np.fft.rfft(smooth, padded) / len(smooth)
    k = np.arange(harmonics + 1)
    bins = np.round(tempos[:, None] / 60 * k / rate * padded).astype(int)
    weights = 1 + 0.5 * (k % 2 == 0) + 0.5 * (k % 4 == 0)
    found = np.where(bins < len(spectrum), spectrum[np.minimum(bins, len(spectrum) - 1)], 0) * weights
    return np.fft.irfft(found, 64, axis=1, norm="forward").max(axis=1)


def _beat_chroma(mono, offset, beat_s, count):
    size = 8192
    freqs = np.fft.rfftfreq(size, 1 / SR)
    use = (freqs > 60) & (freqs < 2000)
    classes = np.round(12 * np.log2(freqs[use] / 440) + 69).astype(int) % 12
    out = np.zeros((max(count, 1), 12))
    for i in range(count):
        start = int(max(0, (offset + i * beat_s) * SR))
        seg = mono[start : start + size]
        if len(seg) == size:
            np.add.at(out[i], classes, np.abs(np.fft.rfft(seg * np.hanning(size)))[use])
    return out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-9)


_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def detect_key(audio: np.ndarray) -> dict:
    """Krumhansl-Schmuckler key estimate from the average chroma."""
    mono = audio.mean(axis=1) if audio.ndim == 2 else audio
    chroma = _beat_chroma(mono, 0, 8192 / SR, int(len(mono) / 8192)).sum(axis=0)
    scores = {
        (NOTES[k], mode): float(np.corrcoef(chroma, np.roll(profile, k))[0, 1])
        for k in range(12)
        for mode, profile in (("major", _MAJOR), ("minor", _MINOR))
    }
    (tonic, mode), score = max(scores.items(), key=lambda kv: kv[1])
    return {
        "key": f"{tonic} {mode}",
        "score": round(score, 3),
        "chroma": [round(float(c), 3) for c in chroma / chroma.max()],
    }
