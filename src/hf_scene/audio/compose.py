"""Sequencer: moods, form, harmony, parts, and `make_soundtrack`."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import dsp
from . import master as mastering
from .beats import NOTES, BeatGrid
from .dsp import SR, add_at, db, n_samples
from .instruments import DRUMS, INSTRUMENTS
from .sfx import SFX, render_events

SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
}


@dataclass(frozen=True)
class Mood:
    bpm: float  # default tempo
    scale: str
    tonics: tuple[int, ...]  # pitch classes to draw from
    progressions: tuple[tuple[int, ...], ...]  # scale degrees, 0 = tonic
    chord_size: int  # 3 = triads, 4 = sevenths, 5 = ninths
    beats_per_chord: int
    swing: float  # 0.5 straight .. 0.66 triplet, on sixteenths (or eighths for `swing_eighths`)
    parts: tuple[tuple, ...]  # see _PARTS: (role, instrument, min energy, gain dB, reverb send, delay send, sidechain)
    drums: dict  # min energy -> {drum: 16-step pattern}
    drum_gain: float = 0.0
    pump: float = 0.0  # side-chain depth, 0..1
    room: float = 1.6  # reverb seconds
    tail: float = 2.2  # least ring-out after the final hit
    swing_eighths: bool = False
    fill: str = "snare"
    dust: float = 0.0  # vinyl noise and softer highs
    tone: tuple[float, ...] = ()  # target band levels in dB, see master.balance
    accents: tuple[tuple[str, ...], tuple[str, ...], float] = (
        ("riser", "impact"),
        ("sub_drop",),
        0.0,
    )  # auto_sfx: rise, fall, gain dB


# Drum patterns: 16 steps per 4/4 bar. 9 = accent, 5 = normal, 3 = ghost, . = rest.
MOODS: dict[str, Mood] = {
    "ambient": Mood(
        72,
        "lydian",
        (0, 2, 5, 7),
        ((0, 4, 5, 1), (0, 2, 5, 1), (5, 1, 0, 4)),
        5,
        8,
        0.5,
        (
            ("chords", "warm", 0.0, -8, 0.5, 0, 0),
            ("drone", "sub_bass", 0.15, -15, 0.1, 0, 0),
            ("sparse", "bell", 0.2, -17, 0.6, 0.5, 0),
            ("arp_slow", "piano", 0.45, -13, 0.55, 0.35, 0),
            ("chords", "pad", 0.6, -15, 0.5, 0, 0),
            ("melody", "epiano", 0.7, -13, 0.5, 0.4, 0),
        ),
        {0.75: {"soft_kick": "5.........3.....", "shaker": "..3...3...3...3."}},
        drum_gain=-9,
        room=4.2,
        tail=3.5,
        tone=(-22, -10, -6, -4, -8, -19, -27, -34, -40),
        accents=(("shimmer",), (), -3),
    ),
    "upbeat": Mood(
        122,
        "minor",
        (9, 7, 5, 4),
        ((0, 5, 2, 6), (5, 6, 0, 2), (0, 3, 5, 6)),
        4,
        4,
        0.52,
        (
            ("chords", "pad", 0.0, -15, 0.35, 0, 1),
            ("arp", "pluck", 0.2, -13, 0.2, 0.35, 0.4),
            ("bass_eighths", "synth_bass", 0.5, -8, 0, 0, 1),
            ("stabs", "supersaw", 0.7, -15.5, 0.25, 0.15, 0.8),
            ("melody", "lead", 0.85, -14, 0.25, 0.35, 0.4),
            ("bass_long", "sub_bass", 0.3, -12, 0, 0, 0.6),
        ),
        {
            0.35: {"hat": "..5...5...5...5."},
            0.5: {"kick": "9...9...9...9...", "clap": "....7.......7...", "hat": "3.533.533.533.53"},
            0.8: {
                "kick": "9...9...9...9...",
                "clap": "....9.......9..3",
                "hat": "3353335333533353",
                "open_hat": "..6...6...6...6.",
            },
        },
        pump=0.62,
        room=1.7,
        tone=(-8, -5.5, -8.5, -8, -9, -13, -16.5, -18.5, -22),
    ),
    "cinematic": Mood(
        90,
        "minor",
        (2, 0, 4, 9),
        ((0, 5, 2, 6), (0, 3, 5, 4), (0, 5, 3, 6)),
        3,
        4,
        0.5,
        (
            ("chords", "strings", 0.0, -13, 0.45, 0, 0),
            ("drone", "sub_bass", 0.1, -13, 0.1, 0, 0),
            ("arp_slow", "piano", 0.15, -11, 0.45, 0.2, 0),
            ("ostinato", "strings", 0.5, -14, 0.3, 0, 0),
            ("bass_long", "brass", 0.65, -13, 0.3, 0, 0),
            ("melody", "strings", 0.6, -12, 0.45, 0.1, 0),
            ("power", "brass", 0.85, -13, 0.35, 0, 0),
        ),
        {
            0.45: {"taiko": "7.........5....."},
            0.65: {"taiko": "9.....5...7.....", "tom": "............5.35"},
            0.85: {"taiko": "9..5..7.9..5..7.", "tom": "..3.5...3.3.5.57", "snare": "3.3.3.333.3.3.33"},
        },
        drum_gain=1.5,
        room=3.2,
        tail=3.0,
        fill="tom",
        tone=(-9, -6, -8, -7.5, -7.5, -13, -18, -23, -31),
    ),
    "lofi": Mood(
        80,
        "dorian",
        (2, 0, 7, 9),
        ((0, 3, 0, 4), (3, 6, 2, 0), (0, 5, 1, 4), (3, 4, 2, 0)),
        5,
        4,
        0.6,
        (
            ("comp", "epiano", 0.0, -9, 0.25, 0, 0.35),
            ("walk", "round_bass", 0.35, -8, 0.03, 0, 0.2),
            ("melody", "guitar", 0.6, -14, 0.3, 0.4, 0),
            ("sparse", "bell", 0.2, -22, 0.5, 0.4, 0),
            ("chords", "warm", 0.45, -19, 0.4, 0, 0.35),
        ),
        {
            0.35: {"soft_kick": "8......5..7.....", "hat": "5.3.5.3.5.3.5.35"},
            0.5: {
                "soft_kick": "9......5..7.....",
                "dusty_snare": "....8.......8..2",
                "hat": "5.3.5.335.3.5.35",
                "rim": "..........3.....",
            },
        },
        drum_gain=-1.5,
        pump=0.3,
        room=1.3,
        tail=2.6,
        fill="dusty_snare",
        dust=0.4,
        tone=(-10, -5, -6.5, -8, -11, -19, -24, -27, -36),
        accents=((), (), 0),
    ),
    "playful": Mood(
        112,
        "major",
        (0, 5, 7, 10),
        ((0, 3, 4, 0), (0, 5, 3, 4), (0, 1, 4, 0), (0, 4, 5, 3)),
        3,
        4,
        0.58,
        (
            ("oompah", "pizzicato", 0.0, -9, 0.2, 0, 0),
            ("bass_root", "round_bass", 0.15, -8, 0.03, 0, 0),
            ("melody", "marimba", 0.2, -8, 0.25, 0.15, 0),
            ("arp", "marimba", 0.65, -16, 0.25, 0.1, 0),
            ("melody_high", "bell", 0.8, -19, 0.35, 0.15, 0),
            ("chords", "strings", 0.75, -21, 0.35, 0, 0),
        ),
        {
            0.35: {"snap": "....7.......7...", "shaker": "3.5.3.5.3.5.3.5."},
            0.6: {
                "soft_kick": "8.......8..5....",
                "snap": "....8.......8...",
                "clap": "....5.......5...",
                "shaker": "3.533.533.533.53",
            },
        },
        drum_gain=-4,
        room=1.1,
        tail=1.6,
        swing_eighths=False,
        fill="rim",
        tone=(-20, -9.5, -7, -5.5, -6, -14.5, -19.5, -24.5, -30),
        accents=(("shimmer",), (), -1),
    ),
    "corporate": Mood(
        110,
        "major",
        (0, 2, 7, 9),
        ((0, 4, 5, 3), (3, 0, 4, 5), (0, 3, 5, 4)),
        3,
        4,
        0.5,
        (
            ("arp", "guitar", 0.0, -11, 0.2, 0.3, 0),
            ("chords", "pad", 0.1, -16, 0.4, 0, 0.6),
            ("chords", "piano", 0.35, -10, 0.3, 0, 0.3),
            ("bass_eighths", "round_bass", 0.5, -9, 0, 0, 0.6),
            ("melody", "bell", 0.6, -15, 0.35, 0.3, 0),
            ("melody", "piano", 0.6, -13, 0.3, 0.15, 0),
            ("chords", "strings", 0.75, -18, 0.4, 0, 0.3),
        ),
        {
            0.3: {"soft_kick": "7.......7......."},
            0.5: {"kick": "8...8...8...8...", "snap": "....7.......7...", "shaker": "3.5.3.5.3.5.3.5."},
            0.75: {
                "kick": "9...9...9...9...",
                "clap": "....8.......8...",
                "shaker": "3353335333533353",
                "hat": "..5...5...5...5.",
            },
        },
        drum_gain=-5,
        pump=0.3,
        room=1.8,
        tail=2.2,
        tone=(-11, -6, -6, -7.5, -8.5, -15, -19, -23.5, -28),
        accents=(("riser", "impact"), (), -4),
    ),
}

#: Energy of well-known section names; any other name gets 0.6 unless the section gives `energy`.
SECTION_ENERGY = {
    "intro": 0.25,
    "verse": 0.5,
    "build": 0.6,
    "main": 0.75,
    "chorus": 0.85,
    "drop": 1.0,
    "climax": 1.0,
    "break": 0.3,
    "bridge": 0.45,
    "outro": 0.4,
    "logo": 0.4,
}


@dataclass
class Soundtrack:
    audio: np.ndarray  # mastered mix, (samples, 2), 48 kHz
    grid: BeatGrid
    music: np.ndarray  # stems before mastering (music already ducked under the effects)
    sfx: np.ndarray

    def save(self, wav: str | Path, beats: str | Path | None = None, stems: bool = False) -> tuple[Path, Path]:
        import soundfile as sf

        wav = Path(wav)
        wav.parent.mkdir(parents=True, exist_ok=True)
        beats = Path(beats) if beats else wav.with_name("beats.json")
        sf.write(wav, self.audio, SR, subtype="PCM_24" if wav.suffix == ".wav" else None)
        self.grid.save(beats)
        if stems:
            for name in ("music", "sfx"):
                sf.write(wav.with_name(f"{wav.stem}.{name}.wav"), getattr(self, name), SR, subtype="FLOAT")
        return wav, beats


# Form ----------------------------------------------------------------------


def _default_sections(total: int) -> list[dict]:
    """Beats of a balanced form for `total` beats, in whole bars where they fit."""
    if total < 16:
        return [{"name": "main", "beats": total}]
    bars = total // 4
    if bars < 10:
        a, z = max(1, bars // 4), max(1, bars // 5)
        plan = [("intro", a), ("main", bars - a - z), ("outro", z)]
    else:
        intro, build, brk, out = (
            max(2, round(bars * 0.14)),
            max(2, round(bars * 0.12)),
            max(2, round(bars * 0.14)),
            max(2, round(bars * 0.1)),
        )
        rest = bars - intro - build - brk - out
        first = 2 * (rest // 4) or 1
        plan = [
            ("intro", intro),
            ("build", build),
            ("main", first),
            ("break", brk),
            ("climax", rest - first),
            ("outro", out),
        ]
    sections = [{"name": name, "beats": n * 4} for name, n in plan]
    sections[-1]["beats"] += total - bars * 4
    return sections


def resolve_sections(sections: list[dict] | None, grid: BeatGrid) -> list[dict]:
    """Give each section start/length in whole beats. Accepts `beats`, `bars`, `seconds`, `start` or `start_beat`."""
    total = max(1, int(np.floor(grid.duration / grid.beat_s + 1e-6)))
    out: list[dict] = []
    cursor = 0.0  # requested seconds, so that rounding never accumulates
    for raw in [dict(s) for s in (sections or _default_sections(total))]:
        name = str(raw.get("name", "main"))
        if "start" in raw:
            cursor = float(raw["start"])
        elif "start_beat" in raw:
            cursor = raw["start_beat"] * grid.beat_s
        start = int(round(cursor / grid.beat_s))
        out.append(
            {
                "name": name,
                "start_beat": start,
                "requested_start": round(cursor, 4),
                "energy": float(
                    np.clip(raw.get("energy", SECTION_ENERGY.get(name.rstrip("0123456789-_ ").lower(), 0.6)), 0, 1)
                ),
            }
        )
        length = raw.get("beats", raw["bars"] * 4 if "bars" in raw else None)
        if length is not None:
            cursor += length * grid.beat_s
        elif "seconds" in raw:
            cursor += raw["seconds"]
    out = [s for s in out if s["start_beat"] < total]
    if not out:
        raise ValueError("no section starts inside the soundtrack")
    if out[0]["start_beat"] != 0:
        out[0]["start_beat"] = 0
    for i, s in enumerate(out):
        end = out[i + 1]["start_beat"] if i + 1 < len(out) else total
        if end <= s["start_beat"]:
            raise ValueError(f"section {s['name']!r} is shorter than half a beat at {grid.bpm} bpm")
        s["beats"] = end - s["start_beat"]
        s["start"] = round(grid.time(s["start_beat"]), 4)
        s["end"] = round(grid.time(end) if i + 1 < len(out) else grid.duration, 4)
        s["snap_error_ms"] = round((s["start"] - s["requested_start"]) * 1000, 1) if i else 0.0
    return out


@dataclass
class _Bar:
    start: int  # beat
    beats: int
    section: int
    energy: float
    index: int  # within the section
    last: bool  # last of the section
    chords: list[tuple[int, int, list[int]]] = field(default_factory=list)  # (offset beat, beats, scale steps)


def _bars(sections: list[dict], end_beat: int) -> list[_Bar]:
    bars = []
    for si, s in enumerate(sections):
        stop = min(s["start_beat"] + s["beats"], end_beat)
        starts = list(range(s["start_beat"], stop, 4))
        for i, b in enumerate(starts):
            energy = s["energy"]
            if s["name"].lower().startswith("build") and si + 1 < len(sections):  # climb into the next section
                energy += (sections[si + 1]["energy"] - energy) * 0.8 * (i + 1) / len(starts)
            bars.append(_Bar(b, min(4, stop - b), si, energy, i, i == len(starts) - 1))
    return bars


# Parts ---------------------------------------------------------------------


class _Composer:
    def __init__(self, mood: Mood, grid: BeatGrid, sections: list[dict], end_beat: int, seed: int, tonic: int | None):
        self.mood, self.grid, self.sections, self.end_beat = mood, grid, sections, end_beat
        self.seed = seed
        rng = np.random.default_rng([seed, 1])
        self.tonic = int(rng.choice(mood.tonics)) if tonic is None else tonic % 12
        self.scale = SCALES[mood.scale]
        self.bars = _bars(sections, end_beat)
        self.n = n_samples(grid.duration)
        self._harmony(rng)
        self.cache: dict = {}
        self.motifs = self._make_motifs(np.random.default_rng([seed, 2]))

    def step(self, degree: int, octave: int = 0) -> int:
        """Scale step to MIDI note; degree may run over the octave."""
        return 48 + self.tonic - (12 if self.tonic > 6 else 0) + self.scale[degree % 7] + 12 * (degree // 7 + octave)

    def _harmony(self, rng):
        pool = [self.mood.progressions[i] for i in rng.permutation(len(self.mood.progressions))]
        kinds: dict[bool, tuple] = {}
        per = self.mood.beats_per_chord
        for bar in self.bars:
            calm = self.sections[bar.section]["name"].lower().startswith(("break", "bridge"))
            prog = kinds.setdefault(calm, pool[1 if calm and len(pool) > 1 else 0])
            root = prog[(bar.index * 4 // per) % len(prog)]
            bar.chords = [(0, bar.beats, self._stack(root))]
        if len(self.bars) >= 3:  # cadence: subdominant, dominant, then the final tonic hit
            last = self.bars[-1]
            if last.beats == 4:
                last.chords = [(0, 2, self._stack(3)), (2, 2, self._stack(4))]
            else:
                last.chords = [(0, last.beats, self._stack(4))]

    def _stack(self, root: int, size: int | None = None) -> list[int]:
        size = size or self.mood.chord_size
        steps = [root + 2 * i for i in range(size)]
        if size == 3 and self.mood.scale == "major" and root == 4:
            return steps
        if self.mood.scale in ("minor",) and root == 1:  # avoid the diminished triad on the second degree
            return [root + 2, root + 4, root + 6][:size]
        return steps

    def voice(self, steps: list[int], center: int, previous: list[int] | None, count: int | None = None) -> list[int]:
        """Voice a chord near `center`, moving as little as possible from the previous one."""
        classes = [self.step(s) % 12 for s in steps]
        if count and len(classes) > count:
            classes = classes[1:] if count == len(classes) - 1 else classes[:count]
        target = previous or [center]
        middle = float(np.mean(target))
        middle += (center - middle) * 0.4  # do not drift away
        best, cost_best = [], 1e9
        for inversion in range(len(classes)):
            order = classes[inversion:] + classes[:inversion]
            for base in (36, 48, 60, 72):
                notes, low = [], base
                for pc in order:
                    note = low + (pc - low) % 12
                    notes.append(note)
                    low = note + 1
                cost = abs(np.mean(notes) - middle) + (
                    0.35 * np.mean([min(abs(a - b) for b in previous) for a in notes]) if previous else 0
                )
                if min(b - a for a, b in zip(notes, notes[1:])) < 2:
                    cost += 1.5
                if cost < cost_best:
                    best, cost_best = notes, cost
        return best

    def _make_motifs(self, rng):
        """Rhythm cells in sixteenths, (position, length); a phrase is A A' B cadence."""
        slow = self.mood.beats_per_chord == 8 or self.mood.bpm < 95
        cells = (
            [
                [(0, 6), (6, 2), (8, 8)],
                [(0, 4), (6, 2), (8, 4), (12, 4)],
                [(4, 4), (8, 6), (14, 2)],
                [(0, 8), (8, 4), (12, 4)],
            ]
            if slow
            else [
                [(0, 3), (3, 3), (6, 2), (8, 4), (12, 4)],
                [(0, 2), (2, 2), (4, 4), (8, 3), (11, 3), (14, 2)],
                [(0, 4), (4, 2), (6, 4), (10, 2), (12, 4)],
                [(2, 2), (4, 2), (6, 4), (10, 2), (12, 4)],
            ]
        )
        order = rng.permutation(len(cells))
        contours = {name: [int(v) for v in rng.choice([-2, -1, -1, 1, 1, 2, 3], size=8)] for name in "ab"}
        return {"a": (cells[order[0]], contours["a"]), "b": (cells[order[1]], contours["b"])}

    # scheduling

    def when(self, beat: float, swing: bool = True) -> float:
        """Seconds of a beat position, with swing on the off sixteenths (or eighths)."""
        if swing and self.mood.swing != 0.5:
            unit = 1.0 if self.mood.swing_eighths else 0.5
            pos = beat % unit
            if abs(pos - unit / 2) < 1e-6:
                beat += (self.mood.swing - 0.5) * unit
        return self.grid.time(beat)

    def render(self, notes: list[tuple], instrument: str, seed: int) -> np.ndarray:
        """notes: (beat, beats, midi, velocity). Repeated notes reuse one of two rendered takes."""
        out = np.zeros((self.n, 2))
        rng = np.random.default_rng([self.seed, 3, seed])
        beat_s = self.grid.beat_s
        for i, (beat, length, midi, vel) in enumerate(notes):
            vel = float(np.clip(vel * rng.uniform(0.9, 1.06), 0.05, 1))
            level = round(vel * 8) / 8 or 0.125
            key = (instrument, midi, round(length, 2), level, i % 2)
            if key not in self.cache:
                self.cache[key] = INSTRUMENTS[instrument](
                    midi, length * beat_s, level, np.random.default_rng([self.seed, 4, midi, i % 2])
                )
            jitter = abs(rng.normal(0, 0.0035)) if beat % 1 else rng.normal(0, 0.0015)
            add_at(out, self.cache[key], int((self.when(beat) + jitter) * SR), vel / level)
        return out

    # one method per role; each returns [(beat, beats, midi, velocity)]

    def chord_spans(self, threshold):
        """Merged chords of the bars that reach `threshold`, plus the section energy."""
        spans = []
        for bar in self.bars:
            if bar.energy < threshold:
                continue
            for offset, beats, steps in bar.chords:
                start = bar.start + offset
                if (
                    spans
                    and spans[-1][2] == steps
                    and spans[-1][0] + spans[-1][1] == start
                    and spans[-1][4] == bar.section
                    and spans[-1][1] < 8
                ):
                    spans[-1][1] += beats
                else:
                    spans.append([start, beats, steps, bar.energy, bar.section])
        return spans

    def part_chords(self, th, instrument):
        out, previous = [], None
        size = 3 if instrument in ("pad", "strings", "piano") and self.mood.chord_size == 3 else 4
        center = {"strings": 60, "piano": 60, "warm": 57, "pad": 62}.get(instrument, 60)
        for start, beats, steps, energy, _ in self.chord_spans(th):
            previous = self.voice(steps, center, previous, size)
            strum = 0.012 / self.grid.beat_s if instrument == "piano" else 0
            for k, m in enumerate(previous):
                out.append((start + k * strum, beats, m, 0.5 + 0.35 * energy))
            if instrument == "piano":
                out.append((start, beats, self.step(steps[0], -1), 0.55 + 0.3 * energy))
                if energy > 0.7 and beats == 4:
                    out += [(start + 2.5, 1.5, m, 0.45) for m in previous]
        return out

    def part_comp(self, th, _):
        """Lo-fi electric piano: anticipations and ghost chords, never twice the same bar."""
        rng = np.random.default_rng([self.seed, 5])
        rhythms = [
            [(0, 2.4, 0.75), (2.5, 1.4, 0.55)],
            [(0, 1.4, 0.75), (1.5, 0.4, 0.4), (2.75, 1.2, 0.6)],
            [(0, 3.6, 0.7)],
            [(0.0, 1.0, 0.7), (1.75, 2.0, 0.6)],
        ]
        out, previous = [], None
        for start, beats, steps, _energy, _ in self.chord_spans(th):
            previous = self.voice(steps, 61, previous, 4)
            for at, length, vel in rhythms[rng.integers(len(rhythms))]:
                for block in range(0, beats, 4):
                    if at + block < beats:
                        length_in = min(length, beats - at - block)
                        out += [(start + block + at + k * 0.02, length_in, m, vel) for k, m in enumerate(previous)]
        return out

    def part_drone(self, th, _):
        return [
            (b, n, self.step(s[0], -1 if self.step(s[0], -1) < 48 else -2), 0.6 + 0.3 * e)
            for b, n, s, e, _ in self.chord_spans(th)
        ]

    def _root(self, steps, low=28):
        note = self.step(steps[0], -2)
        while note < low:
            note += 12
        while note >= low + 12:
            note -= 12
        return note

    def part_bass_long(self, th, instrument):
        low = 36 if instrument == "brass" else 28
        return [(b, n, self._root(s, low), 0.6 + 0.35 * e) for b, n, s, e, _ in self.chord_spans(th)]

    def part_bass_eighths(self, th, _):
        out = []
        for start, beats, steps, energy, _ in self.chord_spans(th):
            root = self._root(steps, 31)
            for i in range(beats * 2):
                octave = 12 if energy > 0.8 and i % 8 in (3, 7) else 0
                fifth = 7 if i % 16 == 14 and energy > 0.6 else 0
                note = root + (self.step(steps[0] + 4) - self.step(steps[0]) if fifth else octave)
                out.append((start + i / 2, 0.42, note, 0.85 if i % 2 == 0 else 0.68))
        return out

    def part_bass_root(self, th, _):
        """Root and fifth on beats 1 and 3, with a run into the next chord."""
        out = []
        for start, beats, steps, energy, _ in self.chord_spans(th):
            root, fifth = self._root(steps, 33), self._root([steps[0] + 4], 28)
            for i in range(0, beats, 2):
                out.append((start + i, 0.7, root if i % 4 == 0 else fifth, 0.85))
            if energy > 0.5 and beats >= 4:
                out.append((start + beats - 0.5, 0.4, self._root([steps[0] + 6], 33), 0.6))
        return out

    def part_walk(self, th, _):
        rng = np.random.default_rng([self.seed, 6])
        out = []
        for start, beats, steps, _energy, _ in self.chord_spans(th):
            root = self._root(steps, 29)
            out.append((start, 1.6, root, 0.85))
            if beats >= 3:
                out.append(
                    (start + 2.5 if rng.random() < 0.6 else start + 1.75, 0.6, self._root([steps[0] + 4], 29), 0.6)
                )
            if beats >= 4:
                out.append((start + 3.5, 0.45, self._root([steps[0] + int(rng.choice([2, 6, 8]))], 29), 0.55))
        return out

    def _arp(self, th, center, pattern, unit, velocity, instrument_length):
        out, previous = [], None
        for start, beats, steps, energy, _ in self.chord_spans(th):
            previous = self.voice(steps, center, previous, 4)
            tones = previous + [m + 12 for m in previous]
            density = 1 if energy < 0.45 and unit == 0.25 else 0
            for i in range(int(beats / unit)):
                if density and i % 2:
                    continue
                note = tones[pattern[i % len(pattern)] % len(tones)]
                accent = 0.15 if i % 4 == 0 else (0.07 if i % 4 == 3 else 0)
                out.append((start + i * unit, instrument_length, note, velocity + accent + 0.15 * energy))
        return out

    def part_arp(self, th, instrument):
        rng = np.random.default_rng([self.seed, 7])
        pattern = [
            [0, 2, 4, 2, 5, 4, 2, 3],
            [0, 3, 5, 3, 1, 4, 6, 4],
            [4, 2, 0, 2, 5, 2, 3, 2],
            [0, 1, 2, 4, 2, 1, 3, 5],
        ][rng.integers(4)]
        if instrument == "guitar":
            return self._arp(th, 55, [0, 0, 2, 0, 3, 0, 2, 1], 0.5, 0.5, 0.4) + self._arp(
                max(th, 0.65), 67, [2, 1, 3, 1], 0.25, 0.25, 0.25
            )
        if instrument == "marimba":
            return self._arp(th, 72, pattern, 0.5, 0.35, 0.4)
        return self._arp(th, 64, pattern, 0.25, 0.4, 0.22)

    def part_arp_slow(self, th, _):
        return self._arp(
            th,
            60,
            [0, 2, 4, 5, 6, 5, 4, 2] if self.mood.beats_per_chord == 4 else [0, 2, 3, 5, 6, 5, 3, 2],
            0.5 if self.grid.bpm < 100 else 1.0,
            0.35,
            1.8,
        )

    def part_ostinato(self, th, _):
        return self._arp(th, 55, [0, 0, 1, 0, 2, 0, 1, 0], 0.5 if self.grid.bpm > 100 else 0.25, 0.42, 0.22)

    def part_stabs(self, th, _):
        out, previous = [], None
        for start, beats, steps, _energy, _ in self.chord_spans(th):
            previous = self.voice(steps, 65, previous, 4)
            for at, length, vel in (
                (0, 0.6, 0.85),
                (0.75, 0.6, 0.7),
                (1.5, 0.45, 0.75),
                (2.5, 0.6, 0.8),
                (3.25, 0.6, 0.7),
            ):
                for block in range(0, beats, 4):
                    if at + block < beats:
                        out += [(start + block + at, length, m, vel) for m in previous]
        return out

    def part_power(self, th, _):
        out = []
        for start, beats, steps, _energy, _ in self.chord_spans(th):
            root = self._root(steps, 43)
            for at, length in ((0, 1.4), (1.5, 0.4), (2, 1.8)):
                if at < beats:
                    out += [
                        (start + at, length, m, 0.8)
                        for m in (root, root + self.step(steps[0] + 4) - self.step(steps[0]), root + 12)
                    ]
        return out

    def part_oompah(self, th, _):
        out, previous = [], None
        for start, beats, steps, energy, _ in self.chord_spans(th):
            previous = self.voice(steps, 62, previous, 3)
            offs = [1, 3] if energy < 0.6 else [0.5, 1, 1.5, 2.5, 3, 3.5]
            for at in offs:
                for block in range(0, beats, 4):
                    if at + block < beats:
                        out += [(start + block + at, 0.3, m, 0.7 if at % 1 == 0 else 0.45) for m in previous]
        return out

    def part_sparse(self, th, _):
        rng = np.random.default_rng([self.seed, 8])
        out = []
        for start, beats, steps, _energy, _ in self.chord_spans(th):
            for _ in range(max(1, beats // 4)):
                at = start + float(rng.choice(np.arange(0, beats, 0.5)))
                out.append((at, 2, self.step(int(rng.choice(steps[:4])), 2), rng.uniform(0.35, 0.7)))
        return out

    def part_melody(self, th, instrument, octave: int = 0):
        """Motif A, its answer, motif B, cadence. Chord tones on strong beats, steps in between."""
        low, high = {
            "strings": (62, 81),
            "lead": (66, 84),
            "bell": (74, 93),
            "piano": (67, 86),
            "epiano": (64, 81),
            "guitar": (62, 79),
            "marimba": (67, 86),
        }.get(instrument, (64, 84))
        out: list[tuple] = []
        low_step = next(d for d in range(-7, 30) if self.step(d) >= low)
        high_step = next(d for d in range(low_step, 40) if self.step(d) >= high)
        current = low_step + 4
        for bar in self.bars:
            if bar.energy < th:
                continue
            place = bar.index % 4
            cell, contour = self.motifs["b" if place == 2 else "a"]
            if place == 3 or (bar is self.bars[-1]):
                cell = [(0, 4), (4, 8)] if bar.beats == 4 else [(0, 4)]
            if place == 1:
                cell = cell[:-1] + [(cell[-1][0], cell[-1][1] // 2 or 1)]
            for i, (pos, length) in enumerate(cell):
                if pos / 4 >= bar.beats:
                    continue
                chord = next(c for c in reversed(bar.chords) if c[0] <= pos / 4)[2]
                goal = current + (
                    contour[i % len(contour)]
                    if place != 1
                    else -contour[i % len(contour)]
                    if i > 2
                    else contour[i % len(contour)]
                )
                goal = 2 * high_step - goal if goal > high_step else 2 * low_step - goal if goal < low_step else goal
                if pos % 8 == 0 or length >= 4:  # strong or long: nearest chord tone (triad only)
                    goal = min(
                        range(low_step, high_step + 1),
                        key=lambda d: (min((d - c) % 7 for c in chord[:3]) != 0, abs(d - goal)),
                    )
                current = goal
                out.append(
                    (
                        bar.start + pos / 4,
                        length / 4 * 0.95,
                        self.step(goal, octave),
                        0.62 + 0.25 * bar.energy + (0.08 if pos % 8 == 0 else 0),
                    )
                )
        return out

    def part_melody_high(self, th, _):
        return [n for n in self.part_melody(th, "marimba", 1) if n[0] % 1 == 0]

    # drums

    def drums(self) -> tuple[np.ndarray, list[float]]:
        out, kicks = np.zeros((self.n, 2)), []
        rng = np.random.default_rng([self.seed, 9])
        kit = {name: [fn(np.random.default_rng([self.seed, 10, k])) for k in range(3)] for name, fn in DRUMS.items()}
        place = {"hat": 0.25, "open_hat": 0.25, "shaker": -0.35, "rim": 0.4, "tom": -0.25, "snap": -0.1}
        level = {
            "kick": 0,
            "soft_kick": 0,
            "snare": -5,
            "dusty_snare": -5,
            "clap": -6,
            "snap": -7,
            "hat": -14,
            "open_hat": -13,
            "shaker": -15,
            "rim": -11,
            "taiko": -1,
            "tom": -5,
            "crash": -11,
        }

        def hit(name, beat, vel, swing=True):
            tight = "kick" in name or name == "taiko"
            when = self.when(beat, swing and not tight) + (0 if tight else abs(rng.normal(0, 0.003)))
            audio = kit[name][rng.integers(3)]
            p = place.get(name, 0)
            gain = db(level[name]) * vel**1.4
            add_at(out, audio * np.array([1 - max(p, 0), 1 + min(p, 0)]), int(round(when * SR)), gain)
            if "kick" in name:
                kicks.append(when)

        previous = 0.0
        for bar in self.bars:
            active = [e for e in sorted(self.mood.drums) if bar.energy >= e]
            if bar.index == 0 and bar.energy >= 0.6 and bar.energy > previous:
                hit("crash", bar.start, 0.6 + 0.4 * bar.energy)
            previous = bar.energy
            if not active:
                continue
            fill = (bar.last or bar.index % 8 == 7) and bar.beats == 4 and bar.energy > 0.5
            for name, pattern in self.mood.drums[active[-1]].items():
                for i, c in enumerate(pattern[: bar.beats * 4]):
                    if c == "." or (fill and i >= 12 and name not in ("hat", "shaker")):
                        continue
                    vel = int(c) / 9
                    if name in ("hat", "shaker", "snare", "tom") and rng.random() < 0.06:
                        continue  # a human leaves some out
                    hit(name, bar.start + i / 4, vel * rng.uniform(0.9, 1.05))
            if fill:
                steps = [12, 13, 14, 15] if rng.random() < 0.6 else [12, 14, 15]
                for k, i in enumerate(steps):
                    hit(self.mood.fill, bar.start + i / 4, 0.5 + 0.13 * k)
            if bar.last and self.sections[bar.section]["name"].lower().startswith("build"):  # snare roll
                for i in range(bar.beats * 4):
                    hit(self.mood.fill, bar.start + i / 4, 0.2 + 0.5 * i / (bar.beats * 4))
        return out, kicks

    # mix

    def _section_filter(self, x, bars_threshold=0.45):
        """Low-pass opened by the section energy, sweeping up through builds."""
        points_t, points_f = [], []
        for bar in self.bars:
            f = 700 * 2 ** (4.6 * min(1, bar.energy / 0.7))
            points_t += [self.grid.time(bar.start), self.grid.time(bar.start + bar.beats) - 0.02]
            ramp = self.sections[bar.section]["name"].lower().startswith("build")
            points_f += [f * (0.7 if ramp else 1), f]
        points_t.append(self.grid.duration)
        points_f.append(points_f[-1])
        cutoff = np.exp(np.interp(np.arange(self.n) / SR, points_t, np.log(points_f)))
        return dsp.sweep_lowpass(x, np.minimum(cutoff, 17000), 0.7, 256)

    def ending(self) -> list[tuple[str, tuple]]:
        """Tonic chord on the final beat, left to ring."""
        end, mood = self.end_beat, self.mood
        ring = max(1.0, (self.grid.duration - self.grid.time(end)) / self.grid.beat_s)
        chord = self.voice([0, 2, 4] + ([8] if mood.chord_size == 5 else []), 60, None)
        root = self._root([0], 28)
        out = []
        for role, instrument, threshold, *_ in mood.parts:
            if threshold > 0.75 or role in ("sparse",):
                continue
            if role.startswith(("bass", "drone", "walk")):
                out.append(
                    (role + instrument, (end, min(ring * 0.8, 6), root if instrument != "brass" else root + 12, 0.9))
                )
            elif role.startswith("melody"):
                out.append((role + instrument, (end, min(ring * 0.7, 4), 72 + (chord[0] - 72) % 12, 0.75)))
            elif role == "ostinato":
                continue
            else:
                out += [(role + instrument, (end + k * 0.03, min(ring * 0.7, 6), m, 0.75)) for k, m in enumerate(chord)]
        return out

    def music(self) -> np.ndarray:
        mood = self.mood
        drums, kicks = self.drums()
        t = np.arange(self.n) / SR
        pump = np.zeros(self.n)
        for k in kicks:  # side-chain shape: down in 6 ms, back within a beat
            a = int(k * SR)
            length = min(n_samples(self.grid.beat_s * 0.95), self.n - a)
            if length > 0:
                u = np.arange(length) / length
                pump[a : a + length] = np.maximum(
                    pump[a : a + length], (1 - u) ** 1.8 * np.minimum(np.arange(length) / 288, 1)
                )
        final = self.ending()
        dry, wet_in, echo_in = np.zeros((self.n, 2)), np.zeros((self.n, 2)), np.zeros((self.n, 2))
        for i, (role, instrument, threshold, gain, send, echo, side) in enumerate(mood.parts):
            notes = getattr(self, f"part_{role}")(threshold, instrument) + [
                n for name, n in final if name == role + instrument
            ]
            if not notes:
                continue
            x = self.render(notes, instrument, i)
            is_bass = instrument in ("sub_bass", "synth_bass", "round_bass")
            if not is_bass:
                x = dsp.highpass(x, 60 if instrument == "brass" else 130)
                x = self._section_filter(x) if instrument in ("pad", "pluck", "supersaw", "strings") else x
                x = dsp.chorus(x) if instrument in ("epiano", "guitar") else x
            x *= db(gain) * (1 - side * mood.pump * pump)[:, None]
            dry += x
            wet_in += x * send
            echo_in += x * echo
        dry += dsp.lowpass(drums, 9000 if mood.dust else 19000, 1) * db(mood.drum_gain - 4)
        wet_in += dsp.highpass(drums, 350) * db(mood.drum_gain - 4) * 0.13
        echoes = dsp.ping_pong(echo_in, self.grid.beat_s * 0.75)
        wet = dsp.highpass(dsp.reverb(wet_in + echoes * 0.4, mood.room, seed=self.seed), 180)
        x = dry + echoes + wet * 1.0
        if mood.dust:
            x = self._dust(x, t)
        x = mastering.balance(x, mood.tone)
        x = dsp.saturate(x * 0.9 / (np.percentile(np.abs(x), 99.9) + 1e-9), 1.15)  # glue
        # the last beat rings out, then a short fade to digital silence
        fade_from = max(self.grid.time(self.end_beat) + 0.5, self.grid.duration - max(1.0, 0.6 * mood.tail))
        x *= (0.5 + 0.5 * np.cos(np.pi * np.clip((t - fade_from) / (self.grid.duration - fade_from - 0.01), 0, 1)))[
            :, None
        ]
        return x

    def _dust(self, x, t):
        """Tape: slow wow, rolled-off highs, quiet crackle."""
        rng = np.random.default_rng([self.seed, 11])
        amount = self.mood.dust
        position = t * SR + 5 + amount * (3.2 * np.sin(2 * np.pi * 0.55 * t) + 1.0 * np.sin(2 * np.pi * 5.1 * t))
        x = np.stack([np.interp(position, np.arange(self.n), x[:, c]) for c in range(2)], axis=1)
        x = dsp.lowpass(x, 9500, 2)
        crackle = np.zeros((self.n, 2))
        for start in rng.integers(0, self.n, int(9 * self.n / SR)):
            crackle[start : start + 40, rng.integers(2)] += (np.exp(-np.arange(40) / 9) * rng.exponential(0.018))[
                : self.n - start
            ]
        hiss = dsp.bandpass(rng.standard_normal((self.n, 2)), 800, 7000) * 0.0016
        return x + (dsp.bandpass(crackle, 900, 9000) + hiss) * amount


# Public API ----------------------------------------------------------------


def _resolve_events(events, grid: BeatGrid, sections, accents) -> list[dict]:
    out = []
    for raw in events or []:
        event = dict(raw)
        if event.get("type") not in SFX:
            raise ValueError(f"unknown effect {event.get('type')!r}: use one of {', '.join(SFX)}")
        if "t" not in event and "beat" not in event:
            raise ValueError(f"event {raw} needs `t` (seconds) or `beat`")
        requested = float(event["t"]) if "t" in event else grid.time(event["beat"])
        event["t"] = round(grid.snap(requested, float(event["snap"])) if event.get("snap") else requested, 5)
        if event.pop("snap", None):
            event["requested_t"] = round(requested, 5)
        out.append(event)
    if accents:
        for before, after in zip(sections, sections[1:]):
            rise = after["energy"] - before["energy"]
            if any(abs(e["t"] - after["start"]) < 0.3 for e in out):
                continue  # the film already has an effect on this cut
            if rise >= 0.25:
                seconds = min(4 * grid.beat_s, before["beats"] * grid.beat_s, 3.0)
                for kind in accents[0]:
                    extra = {"seconds": round(seconds, 3)} if kind == "riser" else {}
                    out.append({"type": kind, "t": after["start"], "gain_db": accents[2] - 3, **extra, "auto": True})
            elif rise <= -0.35:
                out += [
                    {"type": kind, "t": after["start"], "gain_db": accents[2] - 6, "auto": True} for kind in accents[1]
                ]
    for event in out:
        beat = grid.beat(event["t"])
        event["beat"] = round(beat, 3)
        event["off_beat_ms"] = round((event["t"] - grid.time(round(beat))) * 1000, 1)
    return sorted(out, key=lambda e: e["t"])


def make_soundtrack(
    mood: str = "corporate",
    bpm: float | None = None,
    duration: float = 30.0,
    sections: list[dict] | None = None,
    events: list[dict] | None = None,
    seed: int = 0,
    *,
    key: str | None = None,
    auto_sfx: bool = True,
    out: str | Path | None = None,
    target_lufs: float = -14.0,
) -> Soundtrack:
    """Compose, render and master an original soundtrack of exactly `duration` seconds.

    mood      one of MOODS; bpm defaults to the mood's own tempo
    sections  [{"name": "intro", "beats": 16}, ...]; length as `beats`, `bars` or `seconds`, or a position as `start`
              (seconds) or `start_beat`; `energy` 0..1 chooses how many parts play. Starts move to the nearest beat.
    events    [{"type": "whoosh", "t": 4.0}, {"type": "impact", "beat": 16, "gain_db": -3, "seconds": 2}, ...]
              kept at the exact time; `"snap": 1` moves one to the nearest beat
    auto_sfx  marks big energy changes between sections in the style of the mood (riser and impact, or a shimmer)
    out       also writes this .wav and `beats.json` next to it
    """
    if mood not in MOODS:
        raise ValueError(f"unknown mood {mood!r}: use one of {', '.join(MOODS)}")
    m = MOODS[mood]
    bpm = float(bpm or m.bpm)
    if not 40 <= bpm <= 200:
        raise ValueError("bpm must be between 40 and 200")
    if duration < 3:
        raise ValueError("a soundtrack needs at least 3 seconds")
    tonic = None
    if key is not None:
        names = {**{n: i for i, n in enumerate(NOTES)}, "Db": 1, "Eb": 3, "Gb": 6, "Ab": 8, "Bb": 10}
        if key not in names:
            raise ValueError(f"unknown key {key!r}: use a note name such as C, F# or Bb (the mood sets the scale)")
        tonic = names[key]
    grid = BeatGrid(bpm, float(duration))
    resolved = resolve_sections(sections, grid)

    # final hit: the last beat that leaves room to ring, on a downbeat of the last section when one is close
    tail = min(m.tail, duration * 0.3)
    last = int(np.floor((duration - tail) / grid.beat_s + 1e-6))
    start = resolved[-1]["start_beat"]
    end_beat = max(1, last)
    if last > start:
        aligned = start + (last - start) // 4 * 4
        end_beat = (
            aligned
            if aligned > start and (last - aligned) * grid.beat_s < 1.3
            else start + max(1, (last - start) // 2 * 2)
        )

    composer = _Composer(m, grid, resolved, end_beat, seed, tonic)
    grid.downbeats = [b.start for b in composer.bars] + [end_beat]
    grid.sections = resolved
    grid.events = _resolve_events(events, grid, resolved, m.accents if auto_sfx else None)
    grid.info = {
        "source": "generated",
        "mood": mood,
        "seed": seed,
        "key": f"{NOTES[composer.tonic]} {m.scale}",
        "final_hit_beat": end_beat,
        "final_hit": round(grid.time(end_beat), 4),
        "swing": m.swing,
    }

    music = composer.music()
    sfx, ducking = render_events(grid.events, len(music), composer.tonic, seed)
    music = music * ducking[:, None] * db(-3)
    track = Soundtrack(mastering.master(music + sfx, target_lufs), grid, music, sfx)
    if out:
        track.save(out)
    return track
