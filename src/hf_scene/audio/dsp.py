"""Small DSP toolbox: oscillators, filters, envelopes, reverb. numpy + scipy only.

Audio is float64, 48 kHz. Stereo buffers have shape (samples, 2).
"""

from __future__ import annotations

import numpy as np
from scipy import signal

SR = 48_000


def n_samples(seconds: float) -> int:
    return max(1, int(round(seconds * SR)))


def midi_hz(note: float) -> float:
    return 440.0 * 2 ** ((note - 69) / 12)


def db(value: float) -> float:
    """Decibels to linear gain."""
    return 10 ** (value / 20)


# Oscillators ---------------------------------------------------------------


def saw(freq, n: int, phase: float = 0.0) -> np.ndarray:
    """Band-limited (polyBLEP) saw. `freq` is a number or an array of n values."""
    step = np.broadcast_to(np.asarray(freq, dtype=float) / SR, (n,))
    p = (phase + np.cumsum(step) - step) % 1.0
    out = 2 * p - 1
    low = p < step
    x = p[low] / step[low]
    out[low] -= 2 * x - x * x - 1
    high = p > 1 - step
    x = (p[high] - 1) / step[high]
    out[high] -= x * x + 2 * x + 1
    return out


def pulse(freq, n: int, width: float = 0.5, phase: float = 0.0) -> np.ndarray:
    return 0.5 * (saw(freq, n, phase) - saw(freq, n, phase + width))


def sine(freq, n: int, phase: float = 0.0) -> np.ndarray:
    step = np.broadcast_to(np.asarray(freq, dtype=float) / SR, (n,))
    return np.sin(2 * np.pi * (phase + np.cumsum(step) - step))


# Envelopes -----------------------------------------------------------------


def adsr(n: int, attack: float, decay: float, sustain: float, release: float) -> np.ndarray:
    """Envelope of `n` samples whose release ends at the last one."""
    a, r = min(n_samples(attack), n), min(n_samples(release), n)
    t = np.arange(n) / SR
    env = sustain + (1 - sustain) * np.exp(-np.maximum(t - attack, 0) / max(decay, 1e-3))
    env[:a] *= 0.5 - 0.5 * np.cos(np.pi * np.arange(a) / a)
    env[n - r :] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
    return env


def decay_env(n: int, tau: float, attack: float = 0.001, release: float = 0.01) -> np.ndarray:
    return np.exp(-np.arange(n) / SR / tau) * adsr(n, attack, 1, 1, min(release, n / SR / 2))


# Filters -------------------------------------------------------------------


def _biquad_lowpass(cutoff: float, q: float) -> tuple[np.ndarray, np.ndarray]:
    w = 2 * np.pi * min(max(cutoff, 20.0), SR * 0.45) / SR
    alpha, c = np.sin(w) / (2 * q), np.cos(w)
    b = np.array([(1 - c) / 2, 1 - c, (1 - c) / 2]) / (1 + alpha)
    return b, np.array([1.0, -2 * c / (1 + alpha), (1 - alpha) / (1 + alpha)])


def sweep_lowpass(x: np.ndarray, cutoff: np.ndarray, q: float = 0.8, block: int = 128) -> np.ndarray:
    """Resonant low-pass whose cutoff (one value per sample) moves over time."""
    out = np.empty_like(x)
    zi = np.zeros((2,) + x.shape[1:])
    for i in range(0, len(x), block):
        b, a = _biquad_lowpass(cutoff[min(i + block // 2, len(cutoff) - 1)], q)
        out[i : i + block], zi = signal.lfilter(b, a, x[i : i + block], axis=0, zi=zi)
    return out


def _butter(x, freq, kind, order):
    return signal.sosfilt(signal.butter(order, freq, kind, fs=SR, output="sos"), x, axis=0)


def lowpass(x: np.ndarray, freq: float, order: int = 2) -> np.ndarray:
    return _butter(x, freq, "lowpass", order)


def highpass(x: np.ndarray, freq: float, order: int = 2) -> np.ndarray:
    return _butter(x, freq, "highpass", order)


def bandpass(x: np.ndarray, low: float, high: float, order: int = 2) -> np.ndarray:
    return _butter(x, [low, high], "bandpass", order)


# Stereo and space ----------------------------------------------------------


def pan(mono: np.ndarray, position: float = 0.0) -> np.ndarray:
    """Constant-power pan of a mono signal, position in -1 (left) .. 1 (right)."""
    angle = (position + 1) * np.pi / 4
    return np.stack([mono * np.cos(angle), mono * np.sin(angle)], axis=1) * np.sqrt(2)


def width(x: np.ndarray, amount: float) -> np.ndarray:
    mid, side = x.mean(axis=1), (x[:, 0] - x[:, 1]) / 2 * amount
    return np.stack([mid + side, mid - side], axis=1)


def reverb(x: np.ndarray, seconds: float, damping: float = 5000, predelay: float = 0.018, seed: int = 0) -> np.ndarray:
    """Wet signal only: convolution with a synthetic room whose highs die first."""
    rng = np.random.default_rng(seed)
    n = n_samples(seconds * 1.15)
    t = np.arange(n) / SR
    ir = np.zeros((n, 2))
    edges = [150, 500, 1500, damping, min(damping * 2.6, 16000)]
    for i, (low, high) in enumerate(zip(edges, edges[1:])):
        decay = seconds * (1.0 - 0.2 * i)
        ir += bandpass(rng.standard_normal((n, 2)), low, high) * np.exp(-6.9 * t / decay)[:, None] * 0.8**i
    ir *= np.minimum(t / 0.012, 1)[:, None]  # diffuse build-up instead of a click
    for _ in range(9):  # early reflections
        ir[n_samples(rng.uniform(0.004, 0.05)) % n, rng.integers(2)] += rng.uniform(1, 3) * rng.choice([-1, 1])
    ir *= np.linspace(1, 0, n)[:, None] ** 0.3
    ir /= np.sqrt((ir**2).sum(axis=0))
    wet = signal.fftconvolve(x, ir, axes=0)[: len(x)]
    d = n_samples(predelay)
    return np.vstack([np.zeros((d, 2)), wet[:-d]]) if d < len(x) else wet


def ping_pong(x: np.ndarray, delay_s: float, feedback: float = 0.4, repeats: int = 6) -> np.ndarray:
    """Wet signal only: echoes that alternate left and right and get darker."""
    out = np.zeros_like(x)
    d = n_samples(delay_s)
    echo = highpass(np.repeat(x.mean(axis=1)[:, None], 2, axis=1), 250)
    for i in range(1, repeats + 1):
        if d * i >= len(x):
            break
        echo = lowpass(echo, 5200, 1)
        side = np.array([1.0, 0.25] if i % 2 else [0.25, 1.0])
        out[d * i :] += echo[: len(x) - d * i] * side * feedback**i
    return out


def chorus(x: np.ndarray, depth_ms: float = 2.2, rate: float = 0.6, mix: float = 0.5) -> np.ndarray:
    n = len(x)
    t = np.arange(n)
    out = x.copy()
    for ch in range(2):
        lfo = np.sin(2 * np.pi * rate * t / SR + ch * np.pi / 2)
        pos = np.clip(t - (9 + depth_ms * lfo) * SR / 1000, 0, n - 1)
        out[:, ch] = (1 - mix / 2) * x[:, ch] + mix * np.interp(pos, t, x[:, ch])
    return out


def saturate(x: np.ndarray, drive: float = 1.5) -> np.ndarray:
    return np.tanh(x * drive) / np.tanh(drive)


def add_at(buffer: np.ndarray, x: np.ndarray, start: int, gain=1.0) -> None:
    """Mix x into buffer at sample `start`, cropping whatever falls outside."""
    skip = max(0, -start)
    start = max(0, start)
    end = min(len(buffer), start + len(x) - skip)
    if end > start:
        buffer[start:end] += x[skip : skip + end - start] * gain
