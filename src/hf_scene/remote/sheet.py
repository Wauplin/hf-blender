"""Versions side by side: one page of pictures, or one film, with the name of each version and its answers under it. The words come from
`kit.record`: question, version, answers, note. Runs in the CPU job."""

import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import made_of
from .finish import FinishContext, make_video

INK, MUTED, PAPER = "#1d2329", "#66707a", "#fbf9f4"
COLORS = {"": INK, "yes": "#0b6e4f", "close": "#9a6200", "no": "#b3361b"}  # by made_of.verdict
ACROSS = 5  # versions in one line of a page
WIDE = 2400  # pixels of a page
FILM = (1920, 1080)


def of_pictures(rows: list[dict], records: dict[str, dict], folder: Path, target: Path) -> bool:
    """One column for each version, its cameras or sizes under each other. False when no scene has a record: there is nothing to say.
    `records`: {name of a picture: its record}."""
    versions: dict[str, list[dict]] = {}
    for row in rows:
        versions.setdefault(json.dumps([row["source"], row["params"]]), []).append(row)
    if len(rows) < 2 or not records:
        return False
    from PIL import Image, ImageDraw

    from .pictures import on_checks

    columns = list(versions.values())
    across = min(ACROSS, len(columns) if len(columns) < 5 or any(len(column) > 1 for column in columns) else math.ceil(len(columns) / 2))
    gap = 32
    width = (WIDE - gap * (across + 1)) // across
    page = Image.new("RGB", (WIDE, 200), PAPER)
    head = _head(page, first(records, "question") or made_of.label({"params": {}, "of": [rows[0]["source"]]}), gap)
    blocks, y = [], head
    for start in range(0, len(columns), across):
        line = [(column, records.get(column[0]["name"]) or {}) for column in columns[start : start + across]]
        tall = max(_label(None, 0, 0, width, _name_of(column[0], record)) for column, record in line)
        pictures = []
        for column, _record in line:
            small = []
            for row in column:
                with Image.open(folder / row["preview"]) as image:
                    image = on_checks(image)
                    small.append(image.resize((width, round(width * image.height / image.width)), Image.LANCZOS))
            pictures.append(small)
        heights = [max((small[k].height for small in pictures if k < len(small)), default=0) + gap // 3 for k in range(max(map(len, pictures)))]
        words = max(_answers(None, 0, 0, width, record.get("answers", [])) for _, record in line)
        blocks.append((line, y, tall, pictures, heights))
        y += tall + sum(heights) + words + gap
    foot = _foot(None, 0, gap, records)
    whole = Image.new("RGB", (WIDE, y + foot + gap), PAPER)
    whole.paste(page.crop((0, 0, WIDE, head)))
    pen = ImageDraw.Draw(whole)
    for line, top, tall, pictures, heights in blocks:
        for place, ((column, record), small) in enumerate(zip(line, pictures)):
            x, down = gap + place * (width + gap), top + tall
            _label(pen, x, top, width, _name_of(column[0], record))
            for image, height in zip(small, heights):
                whole.paste(image, (x, down))
                down += height
            _answers(pen, x, top + tall + sum(heights), width, record.get("answers", []))
    _foot(pen, y, gap, records)
    whole.save(target, quality=90)
    return True


def film(context: FinishContext) -> dict:
    """`--vary` on a video: every version at the same moment, on one page. The first result of the run is that film."""
    shots, asked = context.shots, {shot["name"]: shot for shot in context.job["shots"]}
    records = {shot: record for shot in shots if (record := context.info(shot).get("made_of"))}
    numbers = context.frame_numbers(shots[0])
    folder = context.frames_folder / "side by side"
    folder.mkdir(exist_ok=True)
    labels = [_name_of(asked[shot], records.get(shot) or {}) for shot in shots]
    plate, places = _plate(context.info(shots[0]), labels, [records.get(shot) or {} for shot in shots], records)

    def one(number: int) -> Path:
        from PIL import Image, ImageDraw

        page, target = plate.copy(), folder / f"{number:04d}.png"
        for shot, (x, y, width, height, _) in zip(shots, places):
            with Image.open(context.frame(shot, number)) as image:
                page.paste(image.convert("RGB").resize((width, height), Image.LANCZOS), (x, y))
        _live(ImageDraw.Draw(page), [records.get(shot) or {} for shot in shots], places, number)
        page.save(target, compress_level=1)
        return target

    fps = context.params.get("fps") or context.info(shots[0])["fps"] / context.params.get("step", 1)
    with ThreadPoolExecutor(8) as pool:
        pages = [pool.submit(one, number) for number in numbers]
        audio = context.params.get("audio")
        audio = audio and context.run_folder / audio
        return make_video(lambda: (page.result() for page in pages), context.out, fps, audio, context.params.get("crf", 16))


# ---- the page of a film


def _plate(info: dict, labels: list[str], rows: list[dict], records: dict):
    """What does not change from one frame to the next, and where the pictures go."""
    from PIL import Image, ImageDraw

    gap, (wide, high) = 24, FILM
    plate = Image.new("RGB", FILM, PAPER)
    head = _head(plate, first(records, "question") or "", gap, 0.78) if records else gap
    foot = _foot(None, 0, gap, records, wide) + gap // 2 if records else 0
    fits = []
    for across in range(1, len(labels) + 1):  # the largest pictures that fit
        lines = math.ceil(len(labels) / across)
        width = (wide - gap * (across + 1)) // across
        words = [_label(None, 0, 0, width, label) + _answers(None, 0, 0, width, _still(row), brief=True) + _lives(row, rows, width) for label, row in zip(labels, rows)]
        room = (high - head - foot) / lines - max(words) - gap // 2
        fits.append((min(width, int(room * info["width"] / info["height"])), across, width, max(words)))
    largest = max(fits)[0]  # in one line they are easier to compare: worth a tenth of the size
    size, across, width, words = next(fit for fit in fits[::-1] if fit[0] >= 0.9 * largest)
    height, pen, places = round(size * info["height"] / info["width"]), ImageDraw.Draw(plate), []
    line = (high - head - foot) // math.ceil(len(labels) / across)
    head += max(0, (line - height - words - gap) // 3)
    for index, (label, row) in enumerate(zip(labels, rows)):
        x, y = gap + index % across * (width + gap), head + index // across * line
        down = y + _label(pen, x, y, width, label)
        places.append((x, down, size, height, width))
        _answers(pen, x, down + height + 4, width, _still(row), brief=True)
    if records:
        _foot(pen, high - foot, gap, records, wide)
    return plate, places


def _still(record: dict) -> list[dict]:
    return [one for one in record.get("answers", []) if "live" not in one]


def _shared(rows: list[dict]) -> list[str]:
    """The answers that change along the film in the same way in all versions, like the hour: said once, at the top."""
    first_ones = [one for one in rows[0].get("answers", []) if "live" in one]
    return [one["name"] for one in first_ones if all(any(other["name"] == one["name"] and other.get("live") == one["live"] for other in row.get("answers", [])) for row in rows)]


def _lives(record: dict, rows: list[dict], width: int) -> int:
    own = [one for one in record.get("answers", []) if "live" in one and one["name"] not in _shared(rows)]
    return _answers(None, 0, 0, width, own, brief=True)


def _live(pen, rows: list[dict], places: list[tuple], number: int) -> None:
    together = _shared(rows)
    now = [[{**one, "value": one["live"][str(number)]} for one in row.get("answers", []) if str(number) in one.get("live", {})] for row in rows]
    x = FILM[0] - 24
    for one in [one for one in now[0] if one["name"] in together][::-1]:
        text = made_of.shown(one)
        pen.text((x, 14), text, INK if made_of.verdict(one) != "no" else COLORS["no"], _font(46, 700), anchor="ra")
        pen.text((x, 66), one["name"], MUTED, _font(20), anchor="ra")
        x -= max(pen.textlength(text, _font(46, 700)), pen.textlength(one["name"], _font(20))) + 40
    for row, own, (left, top, _, height, width) in zip(rows, now, places):
        y = top + height + 4 + _answers(None, 0, 0, width, _still(row), brief=True)
        _answers(pen, left, y, width, [one for one in own if one["name"] not in together], brief=True)


# ---- words. Each returns the height that it takes, and draws when it has a pen


def _font(size: int, weight: int = 450):
    from ..film.post.typeset import Face

    return Face.named("Inter", size, weight, tabular=True).font


def _write(pen, x: float, y: float, width: float, text: str, size: int, weight: int = 450, color: str = INK) -> int:
    """Lines that fit in a width."""
    font, lines = _font(size, weight), [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if lines[-1] and font.getlength(longer) > width:
            lines.append(word)
        else:
            lines[-1] = longer
    for number, line in enumerate(lines if pen else []):
        pen.text((x, y + number * 1.3 * size), line, color, font)
    return round(1.3 * size * len(lines)) if text else 0


def _head(page, question: str, gap: int, scale: float = 1.0) -> int:
    from PIL import ImageDraw

    size = round(52 * scale)
    return round(gap + _write(ImageDraw.Draw(page), gap, gap, 0.8 * page.width, question, size, 700) + gap * 0.6)


def _label(pen, x: int, y: int, width: int, text: str) -> int:
    size = _size(width)
    return _write(pen, x, y, width, text, round(1.15 * size), 700) + size // 3


def _answers(pen, x: int, y: int, width: int, answers: list[dict], brief: bool = False) -> int:
    """The number, what it is, what was wanted."""
    size, top = _size(width), y
    for one in answers:
        want = made_of.wanted(one)
        color = COLORS[made_of.verdict(one)]
        value, large = made_of.shown(one), round((1.3 if brief else 1.8) * size)
        along = _font(large, 700).getlength(value) + 0.6 * size
        if pen:
            pen.text((x, y), value, color, _font(large, 700))
        words = one["name"] + (f", {want}" if want and brief else "")
        used = _write(pen, x + along, y + 0.12 * size, width - along, words, round(0.9 * size))
        used += _write(pen, x + along, y + 0.12 * size + used, width - along, want, round(0.75 * size), color=MUTED) if not brief else 0
        y += max(round(1.25 * large), used + size // 4)
    return round(y - top)


def _foot(pen, y: int, gap: int, records: dict, wide: int = WIDE) -> int:
    size, found = 24 if wide == WIDE else 20, list(records.values())
    text = " ".join(dict.fromkeys(record["note"] for record in found if record.get("note")))
    used = _write(pen, gap, y, wide - 2 * gap, text, size, color=MUTED)
    return used + _write(pen, gap, y + used, wide - 2 * gap, made_of.summary(found), size, color=MUTED)


def _size(width: int) -> int:
    return max(17, min(30, width // 22))


def _name_of(row: dict, record: dict) -> str:
    return record.get("version") or made_of.label({"params": {k: v for k, v in row["params"].items()}, "of": [row["name"]]})


def first(records: dict[str, dict], word: str) -> str | None:
    return next((record[word] for record in records.values() if record.get(word)), None)
