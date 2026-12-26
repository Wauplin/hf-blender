"""Loudness (ITU-R BS.1770-4), true peak, limiting, ducking and quality checks."""

from __future__ import annotations

import numpy as np
from scipy import ndimage, signal

from .dsp import SR, db, highpass, n_samples

# K-weighting at 48 kHz, from the BS.1770 tables.
_SHELF = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
_RLB = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def _block_power(x: np.ndarray, block_s: float, hop_s: float) -> np.ndarray:
    k = signal.lfilter(*_RLB, signal.lfilter(*_SHELF, x, axis=0), axis=0)
    energy = np.concatenate([[0], np.cumsum((k**2).sum(axis=1))])
    size, hop = n_samples(block_s), n_samples(hop_s)
    starts = np.arange(0, max(1, len(x) - size + 1), hop)
    ends = np.minimum(starts + size, len(x))
    return (energy[ends] - energy[starts]) / size


def _lufs(power) -> np.ndarray:
    return -0.691 + 10 * np.log10(np.maximum(power, 1e-12))


def loudness(x: np.ndarray) -> float:
    """Integrated loudness in LUFS of a stereo 48 kHz buffer."""
    power = _block_power(x, 0.4, 0.1)
    power = power[_lufs(power) > -70]
    if not len(power):
        return -120.0
    gated = power[_lufs(power) > _lufs(power.mean()) - 10]
    return float(_lufs(gated.mean()))


def short_term(x: np.ndarray, window_s: float = 3.0, hop_s: float = 0.5) -> np.ndarray:
    return _lufs(_block_power(x, window_s, hop_s))


def true_peak_db(x: np.ndarray) -> float:
    peak = max(np.abs(signal.resample_poly(x[:, c], 4, 1)).max() for c in range(x.shape[1]))
    return float(20 * np.log10(peak + 1e-12))


def limit(x: np.ndarray, ceiling_db: float = -1.3) -> np.ndarray:
    """Look-ahead limiter driven by the 4x oversampled peak."""
    ceiling = db(ceiling_db)
    over = np.max([np.abs(signal.resample_poly(x[:, c], 4, 1)).reshape(-1, 4).max(axis=1) for c in range(2)], axis=0)
    need = np.minimum(1, ceiling / np.maximum(over, 1e-9))
    hold, ramp = n_samples(0.004), n_samples(0.003)
    gain = ndimage.minimum_filter1d(need, 2 * hold + 1)
    # slow release: the gain recovers in about 80 ms, attack is covered by the look-ahead
    down = -np.log(gain)
    k = np.exp(-1 / (0.08 * SR))
    released = _peak_decay(down, k)
    window = np.hanning(2 * ramp + 1)
    gain = np.exp(-np.convolve(np.pad(released, ramp, mode="edge"), window / window.sum(), "same")[ramp:-ramp])
    return x * gain[:, None]


def _peak_decay(x: np.ndarray, k: float) -> np.ndarray:
    """y[i] = max(x[i], k * y[i-1]) without a Python loop over samples."""
    log = np.log(np.maximum(x, 1e-12)) - np.arange(len(x)) * np.log(k)
    return np.exp(np.maximum.accumulate(log) + np.arange(len(x)) * np.log(k)) * (np.maximum.accumulate(x) > 1e-9)


def master(x: np.ndarray, target_lufs: float = -14.0, ceiling_db: float = -1.3) -> np.ndarray:
    """Remove rumble, then gain and limit until the loudness target is met."""
    x = highpass(x, 26)
    gain = db(target_lufs - loudness(x))
    out = x
    for _ in range(6):
        out = limit(x * gain, ceiling_db)
        error = target_lufs - loudness(out)
        if abs(error) < 0.05:
            break
        gain *= db(np.clip(error * 1.2, -6, 6))
    return out


#: Centres (Hz) of the octave bands of `balance`.
BANDS = (45, 90, 180, 355, 710, 1400, 2800, 5600, 11000)


def band_levels(x: np.ndarray) -> np.ndarray:
    """Energy per octave band in dB, relative to their sum."""
    freqs, power = signal.welch(x.mean(axis=1), SR, nperseg=min(8192, len(x)))
    levels = np.array([power[(freqs >= c / 1.414) & (freqs < c * 1.414)].sum() for c in BANDS]) + 1e-15
    return 10 * np.log10(levels / levels.sum())


def balance(x: np.ndarray, target: tuple[float, ...], amount: float = 0.8, most_db: float = 7.0) -> np.ndarray:
    """Move the average spectrum towards `target` (dB per band of BANDS) with a smooth linear-phase EQ."""
    if not target:
        return x
    goal = np.array(target) - 10 * np.log10((10 ** (np.array(target) / 10)).sum())
    change = np.clip((goal - band_levels(x)) * amount, -most_db, most_db)
    size = 4097
    freqs = np.fft.rfftfreq(size - 1, 1 / SR)
    gains = np.interp(np.log(np.maximum(freqs, 10)), np.log(BANDS), change)
    kernel = np.roll(np.fft.irfft(10 ** (gains / 20)), size // 2)[: size - 1] * np.hanning(size - 1)
    return signal.fftconvolve(x, kernel[:, None], mode="full", axes=0)[size // 2 : size // 2 + len(x)]


def duck(
    music: np.ndarray, voice: np.ndarray, depth_db: float = 10.0, attack_s: float = 0.12, release_s: float = 0.45
) -> np.ndarray:
    """Lower `music` while `voice` (same length) speaks; pauses under ~0.4 s do not pump."""
    level = np.sqrt(ndimage.uniform_filter1d((voice**2).mean(axis=1), n_samples(0.03)).clip(0))
    speaking = ndimage.maximum_filter1d((level > db(-45)).astype(float), n_samples(0.4))
    ahead = np.concatenate([speaking[n_samples(attack_s) :], np.zeros(min(n_samples(attack_s), len(speaking)))])[
        : len(speaking)
    ]
    size = n_samples(attack_s + release_s) | 1
    curve = np.convolve(np.pad(ahead, size // 2, mode="edge"), np.hanning(size) / np.hanning(size).sum(), "same")
    curve = curve[size // 2 : -(size // 2)]
    return music * db(0) * (10 ** (-depth_db * curve / 20))[:, None]


def mix(
    music: np.ndarray,
    voice: np.ndarray | None = None,
    voice_at: float = 0.0,
    *,
    duck_db: float = 10.0,
    voice_lufs: float = -16.0,
    music_lufs: float = -18.0,
    target_lufs: float = -14.0,
) -> np.ndarray:
    """Final mix of a film: music, an optional narration placed at `voice_at` seconds, ducking, mastering."""
    if voice is None:
        return master(music, target_lufs)
    track = np.zeros_like(music)
    start = n_samples(voice_at) if voice_at > 0 else 0
    voice = highpass(voice, 80)[: len(music) - start]
    track[start : start + len(voice)] = voice * db(voice_lufs - loudness(voice))
    return master(duck(music * db(music_lufs - loudness(music)), track, duck_db) + track, target_lufs)


def check(x: np.ndarray) -> dict:
    """Objective defects a listener would notice. Says nothing about taste."""
    window = n_samples(0.05)
    rms = np.sqrt(np.add.reduceat((x**2).mean(axis=1), np.arange(0, len(x), window)) / window)
    silent = rms < db(-60)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], silent.view(np.int8), [0]])))
    runs = (edges[1::2] - edges[::2]) * 0.05 if len(edges) else np.array([0.0])
    mid, side = x.mean(axis=1), (x[:, 0] - x[:, 1]) / 2
    st = short_term(x)
    flat = np.abs(np.diff(x, axis=0)) < 1e-9
    clipped = int((flat & (np.abs(x[1:]) > 0.985)).sum())
    return {
        "seconds": round(len(x) / SR, 4),
        "lufs": round(loudness(x), 2),
        "true_peak_db": round(true_peak_db(x), 2),
        "clipped_samples": clipped,
        "longest_silence_s": round(float(runs.max()), 2),
        "dc_offset": round(float(np.abs(x.mean(axis=0)).max()), 5),
        "side_to_mid_db": round(float(10 * np.log10((side**2).mean() / ((mid**2).mean() + 1e-12) + 1e-12)), 1),
        "loudness_range_db": round(float(np.percentile(st, 95) - np.percentile(st, 10)), 1),
        "last_50ms_db": round(float(20 * np.log10(np.abs(x[-n_samples(0.05) :]).max() + 1e-9)), 1),
    }
