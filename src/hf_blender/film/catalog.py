"""What film.toml can name: palettes, fonts, transitions and text styles, with their options and defaults.

Pure data, read by the validation on the laptop and by the compositor in the job.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Every palette has the same five roles: bg (backdrop), ink (main text), muted (secondary text),
# accent (the one colour that attracts the eye) and accent2 (its counterpart). More names can be added in film.toml.
PALETTES: dict[str, dict[str, str]] = {
    "paper": {"bg": "#F3EFE7", "ink": "#1B1A18", "muted": "#6F6A61", "accent": "#E4572E", "accent2": "#2E6171"},
    "midnight": {"bg": "#0B1020", "ink": "#F4F6FB", "muted": "#9AA6C4", "accent": "#FFB454", "accent2": "#5B8CFF"},
    "forest": {"bg": "#12201A", "ink": "#F1F5EC", "muted": "#9DB3A2", "accent": "#F2C14E", "accent2": "#5FAE7B"},
    "clay": {"bg": "#EAD9CB", "ink": "#2B1D17", "muted": "#7C6457", "accent": "#C2452D", "accent2": "#3F6C6A"},
    "neon": {"bg": "#0A0712", "ink": "#FAF7FF", "muted": "#A79BC2", "accent": "#FF3D81", "accent2": "#28E0D2"},
    "mono": {"bg": "#101010", "ink": "#FAFAFA", "muted": "#9C9C9C", "accent": "#FAFAFA", "accent2": "#5C5C5C"},
}
PALETTE_ROLES = ("bg", "ink", "muted", "accent", "accent2")

# Font families of the package (all under the OFL). `weight` 0 means the family has a single weight.
FONTS: dict[str, dict] = {
    "Inter": {"file": "Inter.ttf", "weight": 700, "tracking": -0.022},
    "Space Grotesk": {"file": "SpaceGrotesk.ttf", "weight": 700, "tracking": -0.025},
    "Bricolage Grotesque": {"file": "BricolageGrotesque.ttf", "weight": 750, "tracking": -0.025},
    "Instrument Serif": {"file": "InstrumentSerif-Regular.ttf", "weight": 0, "tracking": -0.015},
    "Instrument Serif Italic": {"file": "InstrumentSerif-Italic.ttf", "weight": 0, "tracking": -0.01},
    "Anton": {"file": "Anton.ttf", "weight": 0, "tracking": 0.005},
    "JetBrains Mono": {"file": "JetBrainsMono.ttf", "weight": 600, "tracking": 0.0},
}
FONT_ROLES = {"display": "Inter", "text": "Inter", "mono": "JetBrains Mono"}


@dataclass(frozen=True)
class TransitionType:
    """`overlap`: both shots are visible at once, so each renders extra handle frames around the cut."""

    summary: str
    duration: float  # default, in seconds
    overlap: bool  # both shots move during the whole transition, so each renders extra frames
    options: dict = field(default_factory=dict)
    holds: bool = False  # after the cut, the last frame of the outgoing shot is still part of the picture


DIRECTIONS = ("left", "right", "up", "down")
WIPE_SHAPES = ("circle", "linear", "diamond", "clock", "blinds", "luma")

TRANSITIONS: dict[str, TransitionType] = {
    "cut": TransitionType("Straight cut.", 0.0, False),
    "crossfade": TransitionType("One picture dissolves into the next.", 0.6, True),
    "dip": TransitionType("Fades to a colour, then out of it.", 0.7, False, {"color": "bg"}),
    "whip": TransitionType("Fast pan with motion blur.", 0.5, False, {"direction": "left"}),
    "zoom": TransitionType("Rushes through the picture into the next one.", 0.6, False, {"strength": 1.0}, holds=True),
    "push": TransitionType("The next picture pushes the last one out.", 0.7, True, {"direction": "left"}),
    "slide": TransitionType(
        "The next picture slides over the last one, which drifts and darkens.", 0.8, True, {"direction": "left"}
    ),
    "wipe": TransitionType(
        "A shape opens on the next picture: " + ", ".join(WIPE_SHAPES) + ".",
        0.8,
        True,
        {"shape": "circle", "angle": 20.0, "softness": 0.06, "center": [0.5, 0.5], "anchor": "", "color": ""},
    ),
    "leak": TransitionType("Warm light floods the lens and hides the cut.", 0.9, True, {"color": "#FF9A4A"}),
    "flash": TransitionType("The cut lands in a flash of light.", 0.4, False, {"color": "#FFFFFF"}),
    "glitch": TransitionType("Torn blocks and split colours around the cut.", 0.4, False, {"strength": 1.0}),
    "match": TransitionType(
        "Lines up an object of both shots (the same anchor name) while it dissolves.", 0.5, True, {"anchor": ""}
    ),
}


@dataclass(frozen=True)
class TextStyle:
    summary: str
    duration: float | None  # default in seconds, cut at the end of the shot; None: until the shot (or film) ends
    position: str
    size: float  # in thousandths of the short side of the picture, so 100 is 108 px at 1080p
    font: str  # display, text or mono
    color: str  # "auto": `ink`, or `bg` where the picture behind the words makes ink hard to read
    options: dict = field(default_factory=dict)


POSITIONS = tuple("top-left top top-right left center right bottom-left bottom bottom-right".split())

TEXT_STYLES: dict[str, TextStyle] = {
    "title": TextStyle(
        "Large words that rise one after the other, with an optional line above (kicker) and below (detail).",
        None,
        "center",
        118,
        "display",
        "auto",
        {"kicker": "", "detail": ""},
    ),
    "subtitle": TextStyle("A quieter line, for under a title.", None, "center", 48, "text", "auto"),
    "lower_third": TextStyle(
        "Name and role beside an accent bar.", 4.0, "bottom-left", 58, "display", "auto", {"detail": ""}
    ),
    "caption": TextStyle(
        "Spoken words, a few at a time, the current one highlighted.",
        None,
        "bottom",
        66,
        "display",
        "auto",
        {"words": [], "max_words": 5, "highlight": "accent"},
    ),
    "counter": TextStyle(
        "A big number that counts up.",
        3.0,
        "center",
        230,
        "display",
        "auto",
        {"from": 0.0, "to": 100.0, "decimals": 0, "prefix": "", "suffix": "", "count": 1.6},
    ),
    "callout": TextStyle(
        "A label tied by a thin line to a point of the 3D scene, which it follows.",
        None,
        "center",
        46,
        "text",
        "auto",
        {"anchor": "", "point": [], "detail": "", "side": "auto", "reach": 1.0},
    ),
    "end_card": TextStyle(
        "Closing title with a rule and one line under it.", None, "center", 104, "display", "ink", {"detail": ""}
    ),
}
PLATED = ("subtitle", "lower_third", "callout")  # small texts, which get a plate where the picture is too bright or too busy

GRADE: dict[str, float] = {
    "exposure": 0.0,  # stops
    "contrast": 1.0,
    "saturation": 1.0,
    "temperature": 0.0,  # -1 cold .. 1 warm
    "vignette": 0.0,  # 0 .. 1
    "grain": 0.0,  # 0 .. 1; 0.3 is a fine film grain
    "bloom": 0.0,  # 0 .. 1
}
GRADE_LIMITS = {
    "exposure": (-4, 4), "contrast": (0.2, 3), "saturation": (0, 3), "temperature": (-1, 1),
    "vignette": (0, 1), "grain": (0, 1), "bloom": (0, 1),
}  # fmt: skip
SHOT_GRADE = ("exposure", "contrast", "saturation", "temperature")  # the others belong to the whole film

# Moods of the soundtracks that hf_blender.audio composes, with their usual tempo.
MOODS = {"ambient": 72, "upbeat": 122, "cinematic": 90, "lofi": 80, "playful": 112, "corporate": 110}
SOUNDS = ("whoosh", "impact", "riser", "click", "shimmer", "sub_drop")  # hf_blender.audio.SFX, which needs numpy
TRANSITION_SOUNDS = {"whip": "whoosh", "zoom": "whoosh", "push": "whoosh", "slide": "whoosh", "flash": "impact"}

ENGINES = ("cycles", "eevee")
QUALITIES = ("draft", "social", "standard", "high")
