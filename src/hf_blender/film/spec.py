"""Reads film.toml into dataclasses and reports every mistake at once, each with its place and a hint.

Runs on the laptop: standard library only.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..spec import UserError
from . import catalog
from .formats import RESOLUTIONS, Format, plan_sources
from .units import BeatGrid, Time

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
CAPTIONS = {"color": "#FFFFFF", "plate": 0.85}  # one look for the whole film: chosen for each line, the box would go from black to white
WORDS_FILE = "audio/captions.json"  # what `film narrate` writes: ctx.words and ctx.word() read it
NARRATED = ("audio/narration.flac", WORDS_FILE, "audio/captions.srt")
FIRST_FRAME = 101  # scene frame of the first visible frame of a script: handle frames before it stay positive
_REQUIRED = object()


class FilmError(UserError):
    """All the problems of a film.toml, one per line."""

    def __init__(self, path: Path, problems: list[str]):
        self.problems = problems
        count = f"{len(problems)} problem" + ("s" if len(problems) > 1 else "")
        super().__init__(f"{path}: {count}\n" + "\n".join(f"  - {p}" for p in problems))


@dataclass(frozen=True)
class Transition:
    type: str = "cut"
    duration: Time = Time(0)
    options: dict[str, Any] = field(default_factory=dict)

    @property
    def overlap(self) -> bool:
        return catalog.TRANSITIONS[self.type].overlap

    @property
    def holds(self) -> bool:
        return catalog.TRANSITIONS[self.type].holds


@dataclass(frozen=True)
class Shot:
    id: str
    duration: Time
    script: Path | None  # shots/<id>.py
    blend: Path | None  # a .blend, relative to the film folder: rendered as it is, or first opened for `script`
    camera: str | None
    first: int  # scene frame that is the first visible one: 101 for a script, blend_start of a .blend
    assets: tuple[Path, ...]  # files and folders that the scene needs, beyond those that a script names
    transition: Transition  # to the next shot
    focus: tuple[float, float]  # what a crop to another aspect ratio keeps in view
    params: dict[str, Any]  # free values for the shot script
    grade: dict[str, float]
    quality: str | None
    energy: float | None  # 0..1, how full the composed music is during the shot


@dataclass(frozen=True)
class Text:
    style: str
    text: str
    shot: str | None  # `at` counts from the start of this shot, or of the film
    at: Time
    duration: Time | None  # None: until the end of the shot
    position: str
    offset: tuple[float, float]  # in fractions of the picture
    size: float
    font: str
    weight: int | None
    color: str
    align: str
    width: float | None  # widest line, as a fraction of the picture
    shade: float  # strength of the soft shadow which keeps text readable (of the veil, for an end card)
    plate: float | None  # opacity of the panel behind the words; None: only where they would be hard to read
    leave: float  # seconds of the exit; 0: the words stay until the cut
    only: tuple[str, ...]  # formats that show it; empty: all
    options: dict[str, Any]


@dataclass(frozen=True)
class Sound:
    """A sound effect: made by hf_blender.audio (`type`), or a file of the film."""

    type: str | None
    file: Path | None
    shot: str | None  # `at` counts from the start of this shot, or of the film
    at: Time  # the hit of an effect: the loudest moment of a whoosh, the end of a riser; the start of a file
    gain: float  # dB
    seconds: float | None  # length of an effect


@dataclass(frozen=True)
class Voice:
    """The `[narration]` table, see film/narrate.py."""

    file: str = "audio/narration.txt"
    voice: str = "af_heart"
    speed: float = 1.0


@dataclass(frozen=True)
class Film:
    root: Path
    title: str
    fps: int
    seed: int
    quality: str
    engine: str  # cycles, or eevee: faster and cheaper, see ctx.engine
    formats: list[Format]
    sources: dict[str, str]  # format name -> the format whose rendered frames it uses
    palette: dict[str, str]
    fonts: dict[str, str]
    shots: list[Shot]
    texts: list[Text]
    grade: dict[str, float]
    fade_in: float
    fade_out: float
    fade_color: str
    audio: Path | None
    audio_fit: str | None  # what to do when `audio` is not as long as the film: bars, cut, or refuse
    sounds: list[Sound]
    mood: str | None  # composes an original soundtrack instead of reading `audio`
    bpm: float | None
    beats: BeatGrid | None
    thumbnail: Time | None
    outputs: list[str]
    narration: Voice
    words: list[dict]  # spoken words: text, start and end in seconds of the film

    def format(self, name: str) -> Format:
        return next(f for f in self.formats if f.name == name)

    def color(self, name: str) -> str:
        return self.palette.get(name, name)


class _Table:
    """One TOML table being read: takes typed keys, then reports the keys nobody took."""

    def __init__(self, data: Any, where: str, problems: list[str]):
        self.where, self.problems = where, problems
        self.data = data if isinstance(data, dict) else {}
        self.known: list[str] = []
        if not isinstance(data, dict):
            self.fail(f"expected a table, got {data!r}")

    def fail(self, message: str) -> None:
        self.problems.append(f"{self.where}: {message}" if self.where else message)

    def take(self, key: str, kind: type | tuple[type, ...], default: Any = _REQUIRED) -> Any:
        self.known.append(key)
        if key not in self.data:
            if default is _REQUIRED:
                self.fail(f"{key!r} is missing")
                return None
            return default
        value = self.data[key]
        kinds = kind if isinstance(kind, tuple) else (kind,)
        if float in kinds and isinstance(value, int) and not isinstance(value, bool):
            value = float(value) if int not in kinds else value
        if not isinstance(value, kinds) or (isinstance(value, bool) and bool not in kinds):
            names = " or ".join(k.__name__ for k in kinds)
            self.fail(f"{key!r} must be {names}, got {value!r}")
            return None if default is _REQUIRED else default
        return value

    def choice(self, key: str, choices, default: Any = _REQUIRED) -> Any:
        value = self.take(key, str, default)
        if value is not None and value is not default and value not in choices:
            self.fail(f"{key!r} {_unknown(value, choices)}")
            return None if default is _REQUIRED else default
        return value

    def number(self, key: str, default: float, low: float, high: float) -> float:
        value = float(self.take(key, float, default))
        if not low <= value <= high:
            self.fail(f"{key!r} must be between {low:g} and {high:g}, got {value:g}")
            return default
        return value

    def time(self, key: str, default: Any = _REQUIRED, positive: bool = False) -> Time | None:
        raw = self.take(key, (str, int, float), default)
        if raw is None:
            return None
        try:
            time = Time.parse(raw)
        except ValueError as error:
            self.fail(f"{key!r}: {error}")
            return None if default is _REQUIRED else Time.parse(default) if default is not None else None
        if positive and time.value <= 0:
            self.fail(f"{key!r} must be more than 0, got {time}")
        return time

    def pair(self, key: str, default: tuple[float, float]) -> tuple[float, float]:
        value = self.take(key, list, None)
        if value is None:
            return default
        if len(value) != 2 or not all(isinstance(v, (int, float)) for v in value):
            self.fail(f"{key!r} must be two numbers like [0.5, 0.5], got {value!r}")
            return default
        return float(value[0]), float(value[1])

    def file(self, key: str, root: Path) -> Path | None:
        value = self.take(key, str, None)
        if value is None:
            return None
        if Path(value).is_absolute() or ".." in Path(value).parts:
            self.fail(f"{key!r} must be inside the film folder (it is copied to the job), got {value!r}")
        elif not (root / value).is_file():
            hint = ", `hf blender film narrate` makes it" if value in NARRATED else ""
            self.fail(f"{key!r}: there is no file {value!r} in the film folder{hint}")
        return Path(value)

    def files(self, key: str, root: Path) -> tuple[Path, ...]:
        """A list of files or folders of the film."""
        found = []
        for value in self.take(key, list, []):
            path = Path(str(value))
            if path.is_absolute() or ".." in path.parts or not (root / path).exists():
                self.fail(f"{key!r}: there is no {str(value)!r} in the film folder")
            else:
                found.append(path)
        return tuple(found)

    def options(self, defaults: dict[str, Any]) -> dict[str, Any]:
        """Takes the options of a transition or text style, typed like their defaults."""
        values = {}
        for key, default in defaults.items():
            kind = (int, float) if isinstance(default, (int, float)) else type(default)
            values[key] = self.take(key, kind, default)
        return values

    def close(self) -> None:
        for key in self.data:
            if key not in self.known:
                self.fail(f"key {_unknown(key, self.known)}")


def _unknown(value: str, choices) -> str:
    choices = list(choices)
    close = difflib.get_close_matches(str(value), choices, n=1, cutoff=0.6)
    hint = f'did you mean "{close[0]}"?' if close else "use one of: " + ", ".join(choices)
    return f'"{value}" is unknown, {hint}'


def load(root: str | Path, *, narrating: bool = False, **overrides: Any) -> Film:
    """Reads `<root>/film.toml`. Raises FilmError with every problem found.

    `overrides` replace keys of its [film] table, for example `resolution="360p"` for a preview.
    `narrating`: the film may already use the files of its narration, which are about to be made.
    """
    root = Path(root)
    path = root if root.suffix == ".toml" else root / "film.toml"
    if not path.is_file():
        raise FilmError(path, ["there is no such file; `hf blender init <name> --film` creates a film"])
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as error:
        raise FilmError(path, [f"not valid TOML: {error}"]) from None
    if "film" in data:
        data["film"].update(overrides)
    if narrating:
        data.pop("captions", None)
        if isinstance(sounds := data.get("sound"), list):
            data["sound"] = [s for s in sounds if not (isinstance(s, dict) and s.get("file") in NARRATED)]
    return parse(data, path.parent, path)


def parse(data: dict[str, Any], root: Path, path: Path | None = None) -> Film:
    problems: list[str] = []
    top = _Table(data, "", problems)
    head = _Table(top.take("film", dict, {}), "[film]", problems)
    if "film" not in data:
        problems.append('the [film] table is missing; it holds at least title = "..."')

    palette = _palette(top, problems)
    fonts = _fonts(top, root, problems)
    formats, sources = _formats(head, problems)
    sound = _audio(top, root, problems)
    shots = [
        _shot(_Table(raw, f'[[shot]] {i} "{_name(raw)}"', problems), root, palette)
        for i, raw in enumerate(top.take("shot", list, []), 1)
    ]
    if not shots:
        problems.append("a film needs at least one [[shot]] with an id and a duration")
    ids = [s.id for s in shots]
    for duplicate in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f'two shots have the id "{duplicate}"; give each its own')
    texts = [
        _text(_Table(raw, f"[[text]] {where}", problems), ids, palette, fonts, [f.name for f in formats])
        for where, raw in _texts_by_shape(top.take("text", list, []) + _captions(top, root, problems), formats)
    ]
    grade_table = _Table(top.take("grade", dict, {}), "[grade]", problems)
    grade = {k: grade_table.number(k, v, *catalog.GRADE_LIMITS[k]) for k, v in catalog.GRADE.items()}
    grade_table.close()

    fps = head.take("fps", int, 30)
    if not 1 <= fps <= 120:
        head.fail(f"'fps' must be between 1 and 120, got {fps}")
    from .encode_presets import PRESETS

    film = Film(
        root=root,
        title=head.take("title", str) or "",
        fps=fps,
        seed=head.take("seed", int, 0),
        quality=head.choice("quality", catalog.QUALITIES, "standard"),
        engine=head.choice("engine", catalog.ENGINES, "cycles"),
        formats=formats,
        sources=sources,
        palette=palette,
        fonts=fonts,
        shots=shots,
        texts=texts,
        grade=grade,
        fade_in=head.number("fade_in", 0.0, 0, 10),
        fade_out=head.number("fade_out", 0.0, 0, 10),
        fade_color=_color(head, "fade_color", "#000000", palette),
        **sound,
        sounds=[
            _sound(_Table(raw, f"[[sound]] {i}", problems), ids, root) for i, raw in enumerate(top.take("sound", list, []), 1)
        ],
        thumbnail=head.time("thumbnail", None),
        outputs=head.take("outputs", list, ["youtube"]),
        narration=_voice(top, problems),
        words=_words(root, data),
    )
    for name in film.outputs:
        if name not in PRESETS:
            head.fail(f"'outputs' {_unknown(name, PRESETS)}")
    if film.beats is None and _uses_beats(film):
        problems.append('times in beats ("8b") need a tempo: set mood, bpm, or beats = "<file>.json", in [audio]')
    head.close()
    top.close()
    if problems:
        raise FilmError(path or root / "film.toml", problems)
    return film


def _name(raw: Any) -> str:
    return str(raw.get("id", "?")) if isinstance(raw, dict) else "?"


def _color(table: _Table, key: str, default: str, palette: dict[str, str]) -> str:
    value = table.take(key, str, default)
    if value and not HEX.match(value) and value not in palette:
        table.fail(f'{key!r} must be "#RRGGBB" or a name of the palette ({", ".join(palette)}), got "{value}"')
        return default
    return value


def _palette(top: _Table, problems: list[str]) -> dict[str, str]:
    raw = top.take("palette", (str, dict), "midnight")
    if isinstance(raw, str):
        if raw not in catalog.PALETTES:
            problems.append(f"palette {_unknown(raw, catalog.PALETTES)}, or give a table of #RRGGBB colours")
            raw = "midnight"
        return dict(catalog.PALETTES[raw])
    raw = dict(raw)
    base = raw.pop("base", "midnight")
    if base not in catalog.PALETTES:
        problems.append(f"[palette]: 'base' {_unknown(base, catalog.PALETTES)}")
        base = "midnight"
    palette = dict(catalog.PALETTES[base])
    for name, value in raw.items():
        if not isinstance(value, str) or not HEX.match(value):
            problems.append(f'[palette]: {name!r} must be a colour like "#FFB454", got {value!r}')
        else:
            palette[name] = value
    return palette


def _fonts(top: _Table, root: Path, problems: list[str]) -> dict[str, str]:
    table = _Table(top.take("fonts", dict, {}), "[fonts]", problems)
    fonts = {}
    for role, default in catalog.FONT_ROLES.items():
        value = table.take(role, str, default)
        if Path(value).suffix.lower() in (".ttf", ".otf"):
            if not (root / value).is_file():
                table.fail(f"{role!r}: there is no font file {value!r} in the film folder")
        elif value not in catalog.FONTS:
            table.fail(f"{role!r} {_unknown(value, catalog.FONTS)}, or the path of a .ttf file of the film")
            value = default
        fonts[role] = value
    table.close()
    return fonts


def _formats(head: _Table, problems: list[str]) -> tuple[list[Format], dict[str, str]]:
    resolution = head.choice("resolution", RESOLUTIONS, "1080p")
    names = head.take("formats", list, ["16:9"]) or ["16:9"]
    formats = []
    for name in names:
        try:
            formats.append(Format.make(str(name), RESOLUTIONS[resolution]))
        except ValueError as error:
            head.fail(f"'formats': {error}")
    render = head.take("render_formats", list, [])
    for name in render:
        if name not in names:
            head.fail(f"'render_formats' {_unknown(name, names)}")
    crop = head.take("crop", dict, {})
    sizes = {f.name: f for f in formats}
    for name, parent in crop.items():
        if name not in names or parent not in names or name == parent:
            head.fail(f"'crop' must name two different formats of the film like {{ \"1:1\" = \"16:9\" }}, got {name} = {parent}")
        elif name in render or parent in crop:
            head.fail(f"'crop': {name if name in render else parent} cannot be both cut out and rendered")
        elif not sizes[name].can_reuse(sizes[parent]):
            head.fail(f"'crop': {name} is larger than what {parent} can give at this resolution")
    if problems:
        crop = {}
    return formats, plan_sources(formats, set(render), crop)


def _captions(top: _Table, root: Path, problems: list[str]) -> list[dict[str, Any]]:
    """`[captions]` names the captions.json of a narration: one caption per spoken line, with the look of the other keys."""
    raw = top.take("captions", dict, None)
    if raw is None:
        return []
    table = _Table({"file": raw.get("file", WORDS_FILE)}, "[captions]", problems)
    if not (file := table.file("file", root)) or not (root / file).is_file():
        return []
    look = {key: value for key, value in raw.items() if key != "file"}
    for key in ("text", "at", "shot", "duration", "words", "style"):
        if key in look:
            table.fail(f"{key!r} comes from the narration, leave it out")
    lines: dict[int, list[dict]] = {}
    try:
        said = json.loads((root / file).read_text())
        for word in said["words"]:
            lines.setdefault(word["line"], []).append(word)
        usual = CAPTIONS | ({"max_words": 0} if said.get("voice") == "sung" else {})  # a sung line is short, and read as one
        texts = []
        for words in lines.values():
            at = max(0.0, round(words[0]["start"] - 0.1, 3))  # on screen just before the voice
            timed = [[w["text"], round(w["start"] - at, 3)] for w in words]
            said = {"text": " ".join(w["text"] for w in words), "at": at, "words": timed}
            texts.append(usual | look | said | {"style": "caption", "duration": round(words[-1]["end"] - at + 0.35, 3)})
        texts.sort(key=lambda text: text["at"])
        for text, following in zip(texts, texts[1:]):  # never two at once
            text["duration"] = max(0.1, round(min(text["duration"], following["at"] - text["at"]), 3))
        return texts
    except (ValueError, KeyError, TypeError) as error:
        table.fail(f"{str(file)!r} is not the captions.json of narrate.py: {error!r}")
        return []


def _voice(top: _Table, problems: list[str]) -> Voice:
    table, usual = _Table(top.take("narration", dict, {}), "[narration]", problems), Voice()
    voice = Voice(
        file=table.take("file", str, usual.file),
        voice=table.take("voice", str, usual.voice),
        speed=table.number("speed", usual.speed, 0.5, 2),
    )
    table.close()
    return voice


def _words(root: Path, data: dict) -> list[dict]:
    captions = data.get("captions")
    file = captions.get("file") if isinstance(captions, dict) else None
    try:
        return json.loads((root / (file or WORDS_FILE)).read_text())["words"]
    except (OSError, ValueError, KeyError, TypeError):  # no narration, or [captions] says what is wrong
        return []


def _audio(top: _Table, root: Path, problems: list[str]) -> dict[str, Any]:
    table = _Table(top.take("audio", dict, {}), "[audio]", problems)
    audio, beats_file = table.file("file", root), table.file("beats", root)
    bpm = table.take("bpm", float, None)
    offset = table.take("offset", float, 0.0)
    mood = table.choice("mood", catalog.MOODS, None)
    fit = table.choice("fit", ("bars", "cut"), None)
    table.close()
    if mood and (audio or beats_file or offset or fit):
        table.fail("'mood' composes the music and its beats: leave out file, beats, offset and fit")
    if mood:
        bpm = bpm or catalog.MOODS[mood]
    if bpm is not None and not 40 <= bpm <= 200:
        table.fail(f"'bpm' must be between 40 and 200, got {bpm:g}")
        bpm = None
    beats = None
    if beats_file and (root / beats_file).is_file():
        try:
            beats = BeatGrid.load(root / beats_file)
        except (ValueError, KeyError, TypeError) as error:
            table.fail(f"'beats': {error}")
    elif bpm:
        beats = BeatGrid.constant(bpm, offset)
    return {"audio": audio, "audio_fit": fit, "mood": mood, "bpm": bpm, "beats": beats}


def _sound(table: _Table, shots: list[str], root: Path) -> Sound:
    kind, file = table.choice("type", catalog.SOUNDS, None), table.file("file", root)
    if ("type" in table.data) == ("file" in table.data):
        table.fail(f"a sound needs either type = one of {', '.join(catalog.SOUNDS)}, or file = \"audio/<name>.wav\"")
    shot = table.take("shot", str, None)
    if shot is not None and shot not in shots:
        table.fail(f"'shot' {_unknown(shot, shots)}")
    seconds = table.number("seconds", 1.0, 0.05, 20) if "seconds" in table.data else table.take("seconds", float, None)
    if seconds and "file" in table.data:
        table.fail("'seconds' is for a 'type'; a file is played whole")
    sound = Sound(kind, file, shot, table.time("at", 0.0) or Time(0), table.number("gain", 0.0, -60, 24), seconds)
    table.close()
    return sound


def _shot(table: _Table, root: Path, palette: dict[str, str]) -> Shot:
    shot_id = table.take("id", str) or "?"
    if shot_id != "?" and not ID.match(shot_id):
        table.fail(f"'id' must look like 'rising-sun' (a-z, 0-9 and single -), got {shot_id!r}")
    blend = table.file("blend", root)
    script = table.file("script", root)
    if blend is None and script is None:
        script = Path("shots") / f"{shot_id}.py"
        if shot_id != "?" and not (root / script).is_file():
            table.fail(f"there is no {script}; write it, or set blend = or script =")
    camera, first = table.take("camera", str, None), table.take("blend_start", int, None)
    if not blend and "blend_start" in table.data:
        table.fail("'blend_start' is a frame of a .blend: set blend = \"assets/<name>.blend\"")
    grade_table = _Table(table.take("grade", dict, {}), f"{table.where} grade", table.problems)
    grade = {k: grade_table.number(k, catalog.GRADE[k], *catalog.GRADE_LIMITS[k]) for k in catalog.SHOT_GRADE}
    grade_table.close()
    shot = Shot(
        id=shot_id,
        duration=table.time("duration", positive=True) or Time(1),
        script=script,
        blend=blend,
        camera=camera,
        first=first if first is not None else FIRST_FRAME if script else 1,
        assets=table.files("assets", root),
        transition=_transition(table, palette),
        focus=table.pair("focus", (0.5, 0.5)),
        params=table.take("params", dict, {}),
        grade={k: v for k, v in grade.items() if v != catalog.GRADE[k]},
        quality=table.choice("quality", catalog.QUALITIES, None),
        energy=table.number("energy", 0.5, 0, 1) if "energy" in table.data else table.take("energy", float, None),
    )
    table.close()
    return shot


def _transition(shot: _Table, palette: dict[str, str]) -> Transition:
    raw = shot.take("transition", (str, dict), "cut")
    if isinstance(raw, str):
        raw = {"type": raw}
    table = _Table(raw, f"{shot.where} transition", shot.problems)
    kind = table.choice("type", catalog.TRANSITIONS)
    if kind is None:
        return Transition()
    known = catalog.TRANSITIONS[kind]
    duration = table.time("duration", known.duration) or Time(known.duration)
    options = table.options(known.options)
    if options.get("color"):
        options["color"] = _color(table, "color", options["color"], palette)
    if options.get("direction", "left") not in catalog.DIRECTIONS:
        table.fail(f"'direction' {_unknown(options['direction'], catalog.DIRECTIONS)}")
    if options.get("shape", "circle") not in catalog.WIPE_SHAPES:
        table.fail(f"'shape' {_unknown(options['shape'], catalog.WIPE_SHAPES)}")
    if kind == "match" and not options["anchor"]:
        table.fail("'match' needs anchor = \"<name>\", exported by both shots with ctx.anchor()")
    table.close()
    return Transition(kind, duration, options)


def _texts_by_shape(texts: list, formats: list[Format]) -> list[tuple[str, Any]]:
    """`portrait = {...}` in a text holds other values for vertical films: it becomes a text of its own."""
    result = []
    for number, raw in enumerate(texts, 1):
        if not isinstance(raw, dict) or not isinstance(raw.get("portrait"), dict):
            result.append((str(number), raw))
            continue
        shown = raw.get("only") or [f.name for f in formats]
        tall = [f.name for f in formats if f.aspect < 0.9 and f.name in shown]
        wide = [name for name in shown if name not in tall]
        base = {k: v for k, v in raw.items() if k != "portrait"}
        if wide:
            result.append((str(number), base | {"only": wide}))
        if tall:
            result.append((f"{number} portrait", base | raw["portrait"] | {"only": tall}))
    return result


def _text(table: _Table, shots: list[str], palette: dict, fonts: dict, formats: list[str]) -> Text:
    name = table.choice("style", catalog.TEXT_STYLES) or "title"
    style = catalog.TEXT_STYLES[name]
    shot = table.take("shot", str, None)
    if shot is not None and shot not in shots:
        table.fail(f"'shot' {_unknown(shot, shots)}")
    font = table.take("font", str, style.font)
    if font not in fonts and font not in catalog.FONTS:
        table.fail(f"'font' {_unknown(font, [*fonts, *catalog.FONTS])}")
        font = style.font
    only = table.take("only", list, [])
    for fmt in only:
        if fmt not in formats:
            table.fail(f"'only' {_unknown(fmt, formats)}")
    options = table.options(style.options)
    text = Text(
        style=name,
        text=table.take("text", str, "" if name == "counter" else _REQUIRED) or "",
        shot=shot,
        at=table.time("at", 0.0) or Time(0),
        duration=table.time("duration", None, positive=True),
        position=table.choice("position", catalog.POSITIONS, style.position),
        offset=table.pair("offset", (0.0, 0.0)),
        size=table.number("size", style.size, 8, 900),
        font=font,
        weight=table.take("weight", int, None),
        color=_color(table, "color", style.color, {**palette, "auto": ""}),
        align=table.choice("align", ("auto", "left", "center", "right"), "auto"),
        width=table.number("width", 0.0, 0, 1) or None,
        shade=table.number("shade", 0.88 if name == "end_card" else 0.5, 0, 1),
        plate=table.number("plate", 0.0, 0, 1) if "plate" in table.data else None if name in catalog.PLATED else 0.0,
        leave=table.number("leave", 0.35, 0, 5),
        only=tuple(only),
        options=options,
    )
    if name == "caption":
        _check_words(table, options["words"])
        options["highlight"] = _color(table, "highlight", options["highlight"], palette)
        if "highlight" not in table.data and text.color not in ("", "auto") and not _readable(options["highlight"], text.color, palette):
            options["highlight"] = "#FFD35A" if _light(text.color, palette) > 0.35 else "#B3261E"
    if name == "callout":
        if bool(options["anchor"]) == bool(options["point"]):
            table.fail('a callout needs either anchor = "<name>" (exported by ctx.anchor()) or point = [x, y]')
        elif options["anchor"] and not shot:
            table.fail('a callout with an anchor needs shot = "<id>", the shot which exports it')
        if options["side"] not in ("auto", "left", "right"):
            table.fail(f"'side' {_unknown(options['side'], ('auto', 'left', 'right'))}")
    table.close()
    return text


def _light(color: str, palette: dict[str, str]) -> float:
    """Relative luminance, 0 to 1."""
    code = palette.get(color, color).lstrip("#")
    red, green, blue = (int(code[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return sum(w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), (red, green, blue)))


def _readable(highlight: str, words: str, palette: dict[str, str]) -> bool:
    """On what is put behind the words: nearly black for light ones, else nearly white."""
    behind = 0.004 if _light(words, palette) > 0.35 else 0.95
    low, high = sorted((behind, _light(highlight, palette)))
    return (high + 0.05) / (low + 0.05) >= 5


def _check_words(table: _Table, words: list) -> None:
    for word in words:
        if not (
            isinstance(word, list) and len(word) == 2 and isinstance(word[0], str) and isinstance(word[1], (int, float))
        ):
            table.fail(f"'words' must hold [\"word\", seconds] pairs, got {word!r}")
            return


def _uses_beats(film: Film) -> bool:
    times = [film.thumbnail]
    times += [t for s in film.shots for t in (s.duration, s.transition.duration)]
    times += [t for text in film.texts for t in (text.at, text.duration)]
    times += [sound.at for sound in film.sounds]
    return any(t is not None and t.unit == "b" for t in times)
