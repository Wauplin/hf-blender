"""What pictures and videos are made of: the records of `kit.record` as a file next to them (made-of.json), as words inside of the PNG and the MP4,
and as a table in the terminal. Runs in the jobs and at home: standard library only."""

import json
import math
import re
import struct
import subprocess
import zlib
from pathlib import Path

FILE = "made-of.json"
KEYWORD = "made-of"  # of the text in a PNG. In an MP4 it is the comment
ABOUT = {
    "given": "what a person or a source gave, and what was measured again in the finished scene (built)",
    "assumed": "what nobody gave",
    "answers": "measured in the finished scene, not in reality",
}
ROWS = 40  # of the table
LONGEST = 100_000  # letters in one argument of ffmpeg


def records(shots: dict[str, dict], info: dict[str, dict], images: list | None = None) -> list[dict]:
    """One for each different record. `of`: the files made of it, else the shots. `images`: the result of the finish step."""
    found: list[dict] = []
    for name, shot in shots.items():
        if not (record := (info.get(name) or {}).get("made_of")):
            continue
        files = [row["file"] for row in images or [] if isinstance(row, dict) and row["name"] == name]
        files += [file for file in images or [] if isinstance(file, str) and re.fullmatch(rf"{re.escape(name)}-\d+\.\w+", file)]
        head = {"scene": shot["source"], "params": {} if shot.get("context") else shot["params"]}
        same = next((one for one in found if {**one, "of": 0} == {"of": 0, **head, **record}), None)
        if same:
            same["of"] += files or [name]
        else:
            found.append({"of": files or [name], **head, **record})
    return found


def deliver(out: Path, found: list[dict]) -> None:
    """made-of.json, and the same words in each PNG and MP4 of the folder: a file that travels alone still says what it is made of."""
    (out / FILE).write_text(as_file(found))
    for record in found:
        for name in record["of"]:
            if name.endswith(".png") and (path := out / name).is_file():
                path.write_bytes(with_text(path.read_bytes(), as_text([record])))
    for video in out.glob("*.mp4"):
        tag_video(video, as_text(found))


def as_file(found: list[dict]) -> str:
    return json.dumps({"about": ABOUT, "records": found}, indent=1, ensure_ascii=False) + "\n"


def as_text(found: list[dict]) -> str:
    """For the inside of a file, without the values of each frame."""
    short = [{**one, "answers": [{k: v for k, v in row.items() if k != "live"} for row in one["answers"]]} for one in found]
    text = json.dumps(short, ensure_ascii=False)
    if len(text.encode()) > LONGEST:
        text = json.dumps([{**one, "given": f"{len(one['given'])} dimensions, see {FILE}"} for one in short], ensure_ascii=False)
    return text


def keep(path: Path, found: list[dict], anew: bool = False) -> None:
    """Into the file of a folder that has pictures of several runs: each picture has its latest record. `anew`: nothing stays."""
    try:
        before = [] if anew else json.loads(path.read_text())["records"]
    except (OSError, ValueError, KeyError):
        before = []
    new = {name for one in found for name in one["of"]}
    rest = [{**one, "of": left} for one in before if (left := [name for name in one["of"] if name not in new])]
    path.write_text(as_file(rest + found))


# ---- inside of files


def with_text(png: bytes, text: str) -> bytes:
    """The same picture with a text (iTXt) that any reader of metadata shows."""
    if not png.startswith(b"\x89PNG"):
        return png
    data = KEYWORD.encode() + b"\0\0\0\0\0" + text.encode()
    chunk = struct.pack(">I", len(data)) + b"iTXt" + data + struct.pack(">I", zlib.crc32(b"iTXt" + data))
    return png[:33] + chunk + png[33:]  # after the header


def text_of(png: bytes) -> str | None:
    """What with_text wrote."""
    place = 8
    while place + 8 <= len(png):
        length, kind = struct.unpack(">I4s", png[place : place + 8])
        data = png[place + 8 : place + 8 + length]
        if kind == b"iTXt" and data.startswith(KEYWORD.encode() + b"\0"):
            return data[len(KEYWORD) + 5 :].decode()
        place += 12 + length
    return None


def tag_video(video: Path, text: str) -> None:
    tagged = video.with_suffix(".tagged.mp4")
    command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-map", "0", "-c", "copy", "-movflags", "+faststart"]
    subprocess.run([*command, "-metadata", f"comment={text}", str(tagged)], check=True, capture_output=True)
    tagged.replace(video)


# ---- for people


def said(value, unit: str = "") -> str:
    """2 decimals, and a third one when it matters. A share is a percentage."""
    if isinstance(value, (list, tuple)):
        return " ".join(map(said, value)) + (f" {unit}" if unit else "")
    if unit == "%":
        return f"{value:.0f}%" if abs(value) >= 10 else f"{value:.1f}%"
    if isinstance(value, float):
        value = f"{value:.2f}" if abs(value) >= 10 or abs(value * 100 - round(value * 100)) < 0.05 else f"{value:.3f}"
    return f"{value}{'' if unit == '°' or not unit else ' '}{unit}"


def guess(one: dict) -> str:
    """What was assumed, with how far it may be: `0.45 ± 0.05 m`."""
    return f"{said(one['value'])} ± {said(one['plus_minus'], one['unit'])}" if one.get("plus_minus") else said(one["value"], one["unit"])


def shown(answer: dict) -> str:
    """An answer with 2 decimals, as far as one can trust it. With more when it would look like the limit that it misses."""
    value, unit = answer["value"], answer["unit"]
    limits = [answer.get("at_least"), answer.get("at_most")]
    return said(value if unit == "%" or not isinstance(value, float) or round(value, 2) in limits else round(value, 2), unit)


def verdict(answer: dict) -> str:
    """"yes", "close" (reached, but by less than its uncertainty), "no", or nothing when nothing was wanted."""
    low, high, value = answer.get("at_least"), answer.get("at_most"), answer["value"]
    if low is None and high is None:
        return ""
    room = min(value - low if low is not None else math.inf, high - value if high is not None else math.inf)
    return "no" if room < -1e-9 else "close" if room < answer.get("plus_minus", 0) - 1e-9 else "yes"


def wanted(answer: dict) -> str:
    """`wanted 1.50 m or more`, or nothing. It says when the wish is an assumption, and when it is reached too closely to be sure."""
    text = _wish(answer)
    text += ", assumed" if answer.get("wanted") == "assumed" else ""
    return text + (f": close, ± {said(answer['plus_minus'], answer['unit'])}" if verdict(answer) == "close" else "")


def _wish(answer: dict) -> str:
    low, high, unit = answer.get("at_least"), answer.get("at_most"), answer["unit"]
    if low is not None and high is not None:
        return f"wanted {said(low)} to {said(high, unit)}"
    return f"wanted {said(low, unit)} or more" if low is not None else f"wanted {said(high, unit)} or less" if high is not None else ""


def label(record: dict) -> str:
    return record.get("version") or ", ".join(f"{k} {v}" for k, v in record["params"].items()) or record["of"][0]


def table(found: list[dict]) -> list[str]:
    """The answers of each version, then each dimension once."""
    lines = []
    for record in found:
        parts = []
        for one in record["answers"]:
            notes = [wanted(one) + (": NO" if verdict(one) == "no" else "")] if wanted(one) else []
            notes += _checks(one)
            parts.append(f"{one['name']} {along(one)}" + (f" ({'; '.join(notes)})" if notes else ""))
        lines += [f"  {label(record)}: {'; '.join(parts)}"] if parts else []
    rows = [("", "given", "built", "source")]
    rows += _once(found, "given", lambda one: (said(one["given"], one["unit"]), "NOT MEASURED" if one["built"] is None else said(one["built"], one["unit"]), one["source"]))
    if len(rows) > 1:
        widths = [max(len(row[k]) for row in rows[: ROWS + 1]) for k in range(3)]
        lines += ["  " + "  ".join([*(cell.ljust(width) for cell, width in zip(row, widths)), row[3]]).rstrip() for row in rows[: ROWS + 1]]
        lines += [f"  ... and {len(rows) - 1 - ROWS} more in {FILE}"] if len(rows) > ROWS + 1 else []
    lines += [f"  assumed  {name}: {value} ({why})" for name, value, why in _once(found, "assumed", lambda one: (guess(one), one["why"]))]
    return lines


def along(answer: dict) -> str:
    """An answer that changes along a film: from its least to its most."""
    values = list(dict.fromkeys(answer.get("live", {}).values()))
    if len(values) < 2:
        return shown(answer)
    ends = (min(values), max(values)) if all(isinstance(value, (int, float)) for value in values) else (values[0], values[-1])
    return " to ".join(shown({**answer, "value": value}) for value in ends)


def _checks(answer: dict) -> list[str]:
    known = answer.get("check")
    if known is None:
        return []
    if not isinstance(known, dict):
        return [f"check: {shown({**answer, 'value': known})}"]
    many = len(answer["live"]) > 1
    return [f"{shown({**answer, 'value': answer['live'][str(frame)]}) + f' at frame {frame}, ' if many else ''}check: {shown({**answer, 'value': value})}" for frame, value in known.items()]


def _once(found: list[dict], kind: str, cells) -> list[tuple]:
    """Each row once, with the versions it belongs to when it is not all of them."""
    seen: dict[tuple, list[str]] = {}
    for record in found:
        for one in record[kind]:
            seen.setdefault((one["name"], *cells(one)), []).append(label(record))
    return [(name if len(who) == len(found) else f"{name} [{', '.join(who)}]", *rest) for (name, *rest), who in seen.items()]


def summary(found: list[dict]) -> str:
    """For the foot of a sheet: how far the scene is from what was given, and what was assumed."""
    given = [one for record in found for one in record["given"]]
    built = [one for one in given if one["built"] is not None]
    names = {one["name"] for one in given}
    text = ""
    if built:
        worst = max((one["off"] for one in built if one["unit"] == "m"), default=0)
        text = f"{len({one['name'] for one in built})} given dimensions measured again in the scene" + (f", at most {max(1, round(worst * 1000))} mm off. " if worst else ", exact. ")
    if left := len(names - {one["name"] for one in built}):
        text += f"{left} given but not measured. "
    assumed = dict.fromkeys(f"{one['name']} {guess(one)}" for record in found for one in record["assumed"])
    return text + (f"Assumed: {'; '.join(assumed)}." if assumed else "")
