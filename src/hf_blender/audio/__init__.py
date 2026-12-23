"""Original soundtracks locked to the cuts of a film. Needs numpy, scipy and soundfile (`docs/audio.md`)."""

from .beats import BeatGrid, detect_beats, detect_key, suggest_bpm
from .compose import MOODS, SECTION_ENERGY, Soundtrack, make_soundtrack
from .master import check, duck, loudness, master, mix, true_peak_db
from .sfx import SFX

__all__ = [
    "BeatGrid",
    "MOODS",
    "SECTION_ENERGY",
    "SFX",
    "Soundtrack",
    "check",
    "detect_beats",
    "detect_key",
    "duck",
    "loudness",
    "make_soundtrack",
    "master",
    "mix",
    "suggest_bpm",
    "true_peak_db",
]
