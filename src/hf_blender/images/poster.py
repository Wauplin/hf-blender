"""Words on a finished picture, with the text engine, the palettes, the fonts and the grade of films. `poster.toml`:

palette = "midnight"                 # or a table of colours, like in film.toml

[[text]]
text = "Night market"
position = "top"
size = 150
"""

from dataclasses import replace
from pathlib import Path

from ..film import catalog
from ..film.formats import Format
from ..film.spec import FilmError, _fonts, _palette, _Table, _text, _texts_by_shape, tomllib
from ..spec import UserError

TABLES = ("palette", "fonts", "grade", "text")
TIMED = ("shot", "at", "duration", "leave")  # keys of a film, that a picture does not have
LONG = 10.0  # seconds: every movement of a text has ended
FEW_WORDS = 160  # letters


def read(asked: str) -> tuple[dict, dict[str, Path]]:
    """`--text`: the path of a .toml, or the words themselves (`Title|A line under it`). Returns the tables, and the font files
    to send. Raises with every mistake."""
    path = Path(asked).expanduser()
    if path.suffix != ".toml":
        title, _, detail = asked.partition("|")
        if len(asked) > FEW_WORDS:
            raise UserError("--text: so many words need a poster.toml, see docs/images.md#text.")
        data = {"text": [{"style": "title", "text": title.strip(), "detail": detail.strip()}]}
        return data, {}
    if not path.is_file():
        raise UserError(f"--text {asked}: there is no such file.")
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as error:
        raise UserError(f"{path}: not valid TOML: {error}") from None
    film_of(data, path.parent, [Format("any", 1080, 1080)], path)
    fonts = {
        name: path.parent / name for name in data.get("fonts", {}).values() if str(name).endswith((".ttf", ".otf"))
    }
    return data, fonts


def film_of(data: dict, root: Path, formats: list[Format], path: Path | None = None):
    """The part of a Film that its texts need, and for each text whether nobody chose its colour."""
    from ..film.spec import Film, Voice

    problems: list[str] = []
    top = _Table(data, "", problems)
    palette, fonts = _palette(top, problems), _fonts(top, root, problems)
    grade_table = _Table(top.take("grade", dict, {}), "[grade]", problems)
    grade = {k: grade_table.number(k, v, *catalog.GRADE_LIMITS[k]) for k, v in catalog.GRADE.items()}
    grade_table.close()
    raw = top.take("text", list, [])
    if not raw:
        problems.append('there is no text: [[text]] with text = "..."')
    texts, free = [], []
    for where, one in _texts_by_shape(raw, formats):
        if isinstance(one, dict):
            free.append("color" not in one and "shade" not in one)
            if one.get("style", "title") == "title":  # a film has its titles in the middle: here the object is there
                one = {"style": "title", "position": "top", **one}
        table = _Table(one, f"[[text]] {where}", problems)
        for key in TIMED:
            if key in table.data:
                table.fail(f"{key!r}: a picture has no time, leave it out")
        texts.append(_text(table, [], palette, fonts, [fmt.name for fmt in formats]))
    top.close()
    if problems:
        raise FilmError(path or root / "poster.toml", problems)
    known = {"root": root, "title": "", "fps": 24, "seed": 0, "quality": "standard", "engine": "cycles"}
    known |= {"formats": formats, "sources": {}, "palette": palette, "fonts": fonts, "shots": [], "texts": texts}
    known |= {
        "grade": grade,
        "fade_in": 0.0,
        "fade_out": 0.0,
        "fade_color": "#000000",
        "audio": None,
        "audio_fit": None,
    }
    known |= {"sounds": [], "mood": None, "bpm": None, "beats": None, "thumbnail": None, "outputs": []}
    return Film(**known, narration=Voice(), words=[]), free


def draw(master: Path, data: dict, picture: dict, root: Path):
    """In the job: the picture with its grade and its words."""
    import cv2
    from PIL import Image

    from ..film.post import legibility
    from ..film.post.grade import Grade
    from ..film.post.text import STYLES

    pixels = cv2.imread(str(master), cv2.IMREAD_COLOR)
    height, width = pixels.shape[:2]
    fmt = Format(picture.get("size") or "scene", width, height)
    film, free = film_of(data, root, [fmt])
    pixels = Grade(film.grade, width, height).apply(pixels, 0).copy()
    for text, nobody_chose in zip(film.texts, free):
        if text.only and fmt.name not in text.only:
            continue
        text = replace(text, leave=0.0)

        def look(version, pixels=pixels):
            overlay = STYLES[version.style](film, version, fmt, LONG)
            box = overlay.box(_nowhere)
            shade = 0.0 if version.plate else version.shade
            found = legibility.measure(pixels, box, overlay.opposite, shade) if box else None
            return [found] if found else []

        if nobody_chose and (plain := without_shade(film, text, look)):
            text = plain
        elif text.color == "auto" or text.plate is None:
            text = legibility.choose(film, text, look)
        STYLES[text.style](film, text, fmt, LONG).draw(pixels, LONG * 0.98, _nowhere)
    return Image.fromarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB))


def without_shade(film, text, look):
    """Dark or light words, whichever one reads better, with nothing behind them: how a poster looks where its picture is calm.
    None where it is not: the text then gets a soft shadow or a plate, like in films."""
    from ..film.post.legibility import BUSY, READABLE, contrast

    found = []
    for color in ("ink", "bg"):
        version = replace(text, color=color, plate=0.0, shade=0.0)
        if (behind := look(version)) and max(one.busy for one in behind) <= BUSY:
            found.append((contrast(film.color(color), behind), color, version))
    best = max(found, default=(0, "", None))
    return best[2] if best[0] >= READABLE else None


def _nowhere(name: str, first: bool = False) -> None:
    """The place of an anchor: only films have them."""
