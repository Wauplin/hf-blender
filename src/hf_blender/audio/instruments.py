"""Instruments and drums. Every pitched instrument is `f(midi, seconds, velocity, rng) -> (n, 2)`."""

from __future__ import annotations

import numpy as np
from scipy import signal

from .dsp import (
    SR,
    adsr,
    bandpass,
    decay_env,
    highpass,
    lowpass,
    midi_hz,
    n_samples,
    pan,
    pulse,
    saturate,
    saw,
    sine,
    sweep_lowpass,
)


def _unison(freq, n, rng, voices=7, cents=14.0, spread=0.9):
    out = np.zeros((n, 2))
    for i in range(voices):
        k = 2 * i / (voices - 1) - 1
        detuned = freq * 2 ** ((k * cents + rng.uniform(-1.5, 1.5)) / 1200)
        out += pan(saw(detuned, n, rng.random()), k * spread * (1 if i % 2 else -1))
    return out / np.sqrt(voices)


def _filter_env(n, low, peak, attack, decay, sustain=0.0):
    t = np.arange(n) / SR
    env = np.where(t < attack, t / max(attack, 1e-4), sustain + (1 - sustain) * np.exp(-(t - attack) / decay))
    return low + (peak - low) * env


def pad(m, s, v, rng):
    n = n_samples(s + 0.9)
    f = midi_hz(m)
    x = _unison(f, n, rng, 7, 13) * 0.6 + pan(sine(f, n)) * 0.35
    cutoff = _filter_env(n, 500 + 2 * f, 1200 + 3 * f + 1500 * v, s * 0.55, s * 1.2, 0.3)
    return sweep_lowpass(x, cutoff, 0.7, 256) * adsr(n, min(0.45, s * 0.3), 2, 0.85, 0.9)[:, None] * v


def warm(m, s, v, rng):
    """Dark triangle-like pad for ambient: odd partials that drift against each other."""
    n = n_samples(s + 1.6)
    t = np.arange(n) / SR
    f = midi_hz(m)
    out = np.zeros((n, 2))
    for k, a in ((1, 1.0), (2, 0.28), (3, 0.2), (5, 0.07)):
        for side in (-0.8, 0.8):
            detune = 1 + side * 0.0016 * rng.uniform(0.6, 1.4)
            breathe = 1 + 0.25 * np.sin(2 * np.pi * rng.uniform(0.08, 0.25) * t + rng.uniform(0, 6.28))
            out += pan(sine(f * k * detune, n, rng.random()) * breathe, side) * a * 0.5
    return out * adsr(n, min(1.2, s * 0.4), 3, 0.9, 1.6)[:, None] * v


def strings(m, s, v, rng):
    """A section of eight players: own tuning, own vibrato, and the resonances of a wooden body."""
    n = n_samples(s + 0.35)
    t = np.arange(n) / SR
    x = np.zeros((n, 2))
    for position in np.linspace(-0.8, 0.8, 8):
        depth = rng.uniform(0.0015, 0.0038) * np.minimum(t / rng.uniform(0.4, 0.8), 1)
        vibrato = 1 + depth * np.sin(2 * np.pi * rng.uniform(4.8, 6.1) * t + rng.uniform(0, 6.28))
        x += pan(saw(midi_hz(m) * vibrato * 2 ** (rng.uniform(-10, 10) / 1200), n, rng.random()), position)
    x = x / 2.8 + highpass(rng.standard_normal((n, 2)), 3000) * 0.012  # bow noise
    body = sum(bandpass(x, f * 0.85, f * 1.18, 1) * g for f, g in ((285, 0.5), (470, 0.45), (1150, 0.5), (2600, 0.6)))
    x = 0.6 * x + body
    short = s < 0.45
    peak, attack, decay, sustain = (2200 + 2600 * v, 0.03, 0.12, 0.15) if short else (1900 + 2300 * v, 0.3, 1.5, 0.6)
    x = sweep_lowpass(x, _filter_env(n, 700, peak, attack, decay, sustain), 0.7, 256)
    return x * adsr(n, 0.018 if short else 0.16, 0.3, 0.55 if short else 0.9, 0.3)[:, None] * v


def brass(m, s, v, rng):
    n = n_samples(s + 0.4)
    f = midi_hz(m)
    x = _unison(f, n, rng, 5, 8, 0.6)
    cutoff = _filter_env(n, 250, 500 + 2300 * v, 0.12, 0.9, 0.35)
    return saturate(sweep_lowpass(x, cutoff, 0.9) * 0.9, 1.6) * adsr(n, 0.05, 0.8, 0.7, 0.4)[:, None] * v


def supersaw(m, s, v, rng):
    n = n_samples(s + 0.12)
    f = midi_hz(m)
    x = _unison(f, n, rng, 7, 18, 1.0)
    cutoff = _filter_env(n, 900, 3000 + 5000 * v, 0.004, 0.22, 0.25)
    return sweep_lowpass(x, cutoff, 0.8) * adsr(n, 0.004, 0.25, 0.6, 0.11)[:, None] * v


def pluck(m, s, v, rng):
    n = n_samples(max(s, 0.25) + 0.25)
    f = midi_hz(m)
    x = pan(0.6 * saw(f * 1.002, n, rng.random()), -0.3) + pan(0.6 * pulse(f * 0.998, n, 0.42, rng.random()), 0.3)
    cutoff = _filter_env(n, 300 + f, 1800 + 5500 * v + f, 0.001, 0.075)
    return sweep_lowpass(x, cutoff, 1.6, 64) * decay_env(n, 0.2, 0.002, 0.08)[:, None] * v


def lead(m, s, v, rng):
    n = n_samples(s + 0.16)
    t = np.arange(n) / SR
    f = midi_hz(m) * (1 + 0.004 * np.minimum(t / 0.35, 1) * np.sin(2 * np.pi * 5.6 * t))
    x = pan(saw(f * 1.003, n), -0.35) + pan(saw(f * 0.997, n, 0.4), 0.35) + pan(pulse(f, n, 0.3), 0) * 0.6
    cutoff = _filter_env(n, 1300, 3500 + 2500 * v, 0.01, 0.3, 0.4)
    return sweep_lowpass(x * 0.5, cutoff, 0.9) * adsr(n, 0.01, 0.4, 0.75, 0.15)[:, None] * v


def _partials(m, seconds, v, partials, rng, spread=0.25):
    """Additive struck tones: (ratio, amplitude, decay in seconds)."""
    n = n_samples(seconds)
    f = midi_hz(m)
    t = np.arange(n) / SR
    out = np.zeros((n, 2))
    for ratio, a, tau in partials:
        if f * ratio < SR * 0.42:
            out += pan(
                np.sin(2 * np.pi * f * ratio * t + rng.uniform(0, 0.4)) * np.exp(-t / tau) * a,
                rng.uniform(-spread, spread),
            )
    return out * adsr(n, 0.0015, 1, 1, min(0.12, seconds / 3))[:, None] * v


def piano(m, s, v, rng):
    b = 0.00035 * 2 ** ((m - 60) / 18)
    base = 2.4 * 2 ** ((60 - m) / 22)
    tones = []
    for k in range(1, 15):
        a = (1 / k**1.15) * np.exp(-k * (1.25 - v) * 0.22) * (0.35 if k == 7 else 1)
        ratio = k * np.sqrt(1 + b * k * k)
        tones += [(ratio * 1.0004, a * 0.6, base / k**0.55), (ratio * 0.9996, a * 0.4, base * 2 / k**0.6)]
    x = _partials(m, min(s + 0.35, 6), v, tones, rng, 0.35)
    k = min(len(x), n_samples(0.03))
    hammer = bandpass(rng.standard_normal(k), 300, 2800) * np.exp(-np.arange(k) / SR / 0.006)
    x[:k] += hammer[:, None] * 0.12 * v
    return x * 0.75


def epiano(m, s, v, rng):
    n = n_samples(s + 0.3)
    t = np.arange(n) / SR
    f = midi_hz(m)
    tine = np.sin(2 * np.pi * f * 14 * t) * np.exp(-t / 0.045) * 0.18 * v if f * 14 < SR * 0.45 else 0
    body = np.sin(2 * np.pi * f * t + (0.35 + 1.5 * v) * np.exp(-t / 0.5) * np.sin(2 * np.pi * f * t) + tine)
    sub = 0.25 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t / 0.25)
    x = (body + sub + tine) * decay_env(n, 1.5 * 2 ** ((60 - m) / 24), 0.003, 0.22) * v
    tremolo = 0.22 * np.sin(2 * np.pi * 4.3 * t + rng.uniform(0, 0.5))
    return np.stack([x * (1 + tremolo), x * (1 - tremolo)], axis=1) * 0.8


def bell(m, s, v, rng):
    return (
        _partials(
            m,
            2.6,
            v,
            [(1, 1, 1.0), (2.0, 0.45, 0.7), (3.01, 0.2, 0.35), (4.17, 0.12, 0.2), (5.43, 0.08, 0.12)],
            rng,
            0.6,
        )
        * 0.8
    )


def marimba(m, s, v, rng):
    x = _partials(m, 0.9, v, [(1, 1, 0.22), (3.93, 0.35 * v, 0.06), (9.6, 0.14 * v, 0.018)], rng, 0.2)
    return x


def pizzicato(m, s, v, rng):
    return _string(m, 0.75, v, rng, 0.988, 2600 + 2600 * v)


def guitar(m, s, v, rng):
    """Palm-muted plucked string."""
    return _string(m, min(s + 0.35, 1.3), v, rng, 0.9935, 3200 + 3000 * v)


def _string(m, seconds, v, rng, feedback, brightness):
    n = n_samples(seconds)
    period = SR / midi_hz(m) - 0.5  # the averaging loop filter adds half a sample
    d, frac = int(period), period % 1
    burst = np.zeros(n)
    k = min(d, n)
    noise = lowpass(rng.uniform(-1, 1, k + 64), brightness)[64:]
    burst[:k] = noise - noise.mean()
    a = np.zeros(d + 3)
    a[0] = 1
    # one-pole average (0.5, 0.5) convolved with a linear fractional delay
    a[d : d + 3] -= feedback * np.array([0.5 * (1 - frac), 0.5, 0.5 * frac])
    x = signal.lfilter([1.0], a, burst)
    x = highpass(x, 90) * adsr(n, 0.0005, 1, 1, min(0.09, seconds / 3))
    x /= np.abs(x).max() + 1e-9
    late = np.concatenate([np.zeros(n_samples(0.009)), x])[:n]
    side = rng.choice([-1, 1]) * 0.25
    return (pan(x, side) * 0.8 + pan(late, -side) * 0.25) * v


# Basses --------------------------------------------------------------------


def sub_bass(m, s, v, rng):
    n = n_samples(s + 0.06)
    f = midi_hz(m)
    x = sine(f, n) + 0.22 * sine(2 * f, n) + 0.07 * sine(3 * f, n)
    return pan(saturate(x * 0.8, 1.3) * adsr(n, 0.012, 1.5, 0.8, 0.06) * v)


def synth_bass(m, s, v, rng):
    n = n_samples(s + 0.05)
    f = midi_hz(m)
    grit = sweep_lowpass(
        saw(f, n) + 0.6 * pulse(f * 1.004, n, 0.5), _filter_env(n, 160 + f, 700 + 1900 * v, 0.002, 0.11), 1.4, 64
    )
    return pan(saturate((grit * 0.55 + sine(f, n) * 0.75) * adsr(n, 0.004, 0.5, 0.65, 0.045), 1.4) * v)


def round_bass(m, s, v, rng):
    """Upright-like: soft pluck, quick decay to a held fundamental."""
    n = n_samples(s + 0.08)
    x = _partials(m, n / SR, 1, [(1, 1, 0.9), (2, 0.42, 0.35), (3, 0.18, 0.16), (4, 0.09, 0.09)], rng, 0)[:n].mean(
        axis=1
    )
    return pan(saturate(x, 1.3) * adsr(n, 0.006, 1, 1, 0.07) * v)


INSTRUMENTS = {
    f.__name__: f
    for f in (
        pad,
        warm,
        strings,
        brass,
        supersaw,
        pluck,
        lead,
        piano,
        epiano,
        bell,
        marimba,
        pizzicato,
        guitar,
        sub_bass,
        synth_bass,
        round_bass,
    )
}


# Drums: f(rng) -> (n, 2), normalised to a peak close to 1 ------------------


def _norm(x):
    x = x / (np.abs(x).max() + 1e-9)
    return pan(x) if x.ndim == 1 else x


def kick(rng, f0=150, f1=47, sweep=0.035, tau=0.17, click=0.35):
    n = n_samples(0.5)
    t = np.arange(n) / SR
    x = sine(f1 + (f0 - f1) * np.exp(-t / sweep), n, 0.12) * decay_env(n, tau, 0.0006, 0.1)
    x += highpass(rng.standard_normal(n), 2500) * np.exp(-t / 0.0025) * click
    return _norm(saturate(x, 1.7))


def soft_kick(rng):
    return kick(rng, 105, 50, 0.03, 0.13, 0.05)


def snare(rng, tone=195, tau=0.11, bright=1400):
    n = n_samples(0.35)
    t = np.arange(n) / SR
    body = (sine(tone + 60 * np.exp(-t / 0.01), n) + 0.5 * sine(tone * 1.62, n)) * np.exp(-t / 0.055)
    noise = highpass(rng.standard_normal(n), bright) * np.exp(-t / tau)
    return _norm(saturate((body * 0.7 + noise * 0.4) * adsr(n, 0.0005, 1, 1, 0.05), 1.4))


def dusty_snare(rng):
    return _norm(lowpass(snare(rng, 175, 0.075, 900), 5200))


def clap(rng):
    n = n_samples(0.4)
    t = np.arange(n) / SR
    env = np.zeros(n)
    for start in (0, 0.011, 0.021):
        env += np.where(t >= start, np.exp(-np.maximum(t - start, 0) / 0.005), 0)
    env += np.where(t >= 0.03, np.exp(-np.maximum(t - 0.03, 0) / 0.085), 0) * 0.8
    noise = np.stack([bandpass(rng.standard_normal(n), 900, 6500) for _ in range(2)], axis=1) * 0.6
    noise += bandpass(rng.standard_normal(n), 900, 4500)[:, None]
    return _norm(noise * (env * adsr(n, 0.0003, 1, 1, 0.06))[:, None])


def snap(rng):
    n = n_samples(0.18)
    t = np.arange(n) / SR
    x = bandpass(rng.standard_normal(n), 1700, 3600) * np.exp(-t / 0.018) + sine(2300, n) * np.exp(-t / 0.009) * 0.6
    return _norm(x)


def hat(rng, tau=0.028, low=7500):
    n = n_samples(min(0.5, tau * 9))
    t = np.arange(n) / SR
    metal = sum(np.sign(np.sin(2 * np.pi * f * t + rng.uniform(0, 6))) for f in (3170, 4210, 5347, 6833, 8011, 9241))
    x = highpass(metal * 0.12 + rng.standard_normal(n) * 0.6, low, 3)
    return _norm(x * np.exp(-t / tau) * adsr(n, 0.0004, 1, 1, 0.01))


def open_hat(rng):
    return hat(rng, 0.13, 6800)


def shaker(rng):
    n = n_samples(0.13)
    t = np.arange(n) / SR
    return _norm(bandpass(rng.standard_normal(n), 5200, 12000) * np.sin(np.pi * np.minimum(t / 0.1, 1)) ** 2)


def rim(rng):
    n = n_samples(0.12)
    t = np.arange(n) / SR
    return _norm(
        sine(1720, n) * np.exp(-t / 0.012)
        + 0.5 * sine(910, n) * np.exp(-t / 0.018)
        + rng.standard_normal(n) * np.exp(-t / 0.002) * 0.3
    )


def taiko(rng, f=62):
    n = n_samples(1.3)
    t = np.arange(n) / SR
    x = sine(f * (1 + 0.55 * np.exp(-t / 0.028)), n) * np.exp(-t / 0.3)
    x += 0.4 * sine(f * 1.59, n) * np.exp(-t / 0.16) + 0.2 * sine(f * 2.4, n) * np.exp(-t / 0.09)
    x += lowpass(rng.standard_normal(n), 1500) * np.exp(-t / 0.022) * 0.8
    return _norm(saturate(x * adsr(n, 0.001, 1, 1, 0.3), 1.6))


def tom(rng):
    return taiko(rng, 105)


def crash(rng):
    n = n_samples(2.4)
    t = np.arange(n) / SR
    noise = rng.standard_normal((n, 2))
    x = (
        highpass(noise, 4500) * np.exp(-t / 0.55)[:, None]
        + bandpass(noise, 1800, 5000) * np.exp(-t / 0.25)[:, None] * 0.4
    )
    return _norm(x * adsr(n, 0.001, 1, 1, 0.6)[:, None])


DRUMS = {
    f.__name__: f
    for f in (kick, soft_kick, snare, dusty_snare, clap, snap, hat, open_hat, shaker, rim, taiko, tom, crash)
}
