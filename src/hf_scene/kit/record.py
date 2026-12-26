"""What a picture is made of: what was given, what was built, what was assumed, and the answers. So that nobody lies by accident.

record.question("Can a wheelchair turn here?")
record.version("A shower and a cabinet instead of the bath")                      # the label of this picture on the sheet
record.given("bath", [0, 0.7, 0.7, 2.4, 0, 0.56], "plans.json", built=bath)       # an object: its sides are measured
record.given("height of the door", 2.04, "tape measure", built=lambda: kit.measure.box(door)[5])
record.assumed("eyes of a seated person", 1.15, "usual height, not that of the person")
record.answer("free circle", lambda: 2 * kit.measure.free_circle(room).radius, at_least=1.50, check=1.08, tolerance=0.05)
record.assumed("room to pass", 0.90, "usual for one person", plus_minus=0.10)
record.answer("beside the table", lambda: kit.measure.distance(table, wall), at_least="room to pass", plus_minus=0.10)   # 0.95 m is "close", not "yes"

`built` and the answers are functions (or objects): they are called once the scene is finished, on the meshes that are rendered. A number is refused,
since it would be a copy. When something built differs from what was given by more than its tolerance, or an answer from its check, nothing is rendered.
`hf scene` prints the table, writes made-of.json next to the pictures and puts the same words in the PNG and the MP4.
"""

import bpy

GIVEN, ASSUMED, ANSWERS, WORDS = [], [], [], {}


class Mismatch(Exception):
    """The scene is not what was asked. The message says where, and by how much."""


def question(text):
    """The title of the sheet: what somebody wants to know."""
    WORDS["question"] = text


def version(text):
    """What this variant is, in the words of the person who chooses."""
    WORDS["version"] = text


def note(text):
    """One sentence under the sheet: the limits, the sources."""
    WORDS["note"] = text


def given(name, value, source, built=None, unit="m", tolerance=0.01):
    """A dimension that somebody gave: a number, or several like (x from, x to, y from, y to, bottom, top). `source`: who, or which file.

    `built`: the object that must have it, or a function that measures it. Without it the table says "not measured"."""
    if built is not None and not callable(built):
        from . import measure

        measure.meshes(built)  # a number or a typing error stops here, on the line that wrote it
        thing = built
        built = lambda: measure.box(thing)  # noqa: E731
    _add(GIVEN, name, {"given": value, "source": str(source), "built": built, "unit": unit, "tolerance": tolerance})


def assumed(name, value, why, unit=None, plus_minus=None):
    """What nobody gave and you chose. `why`: in a few words. Metres, but a whole number alone (24) or a word is a count or a name: 3.0 is 3 metres.

    `plus_minus`: how far the real one may be, for bodies, doors and appliances: 0.45 with 0.05 is said "0.45 ± 0.05 m"."""
    unit = unit if unit is not None else "" if isinstance(value, (int, str)) else "m"
    _add(ASSUMED, name, {"value": value, "why": str(why), "unit": unit} | ({"plus_minus": plus_minus} if plus_minus else {}))


def answer(name, value, unit="m", at_least=None, at_most=None, check=None, tolerance=None, live=False, plus_minus=None):
    """What the scene says, under the picture. `value`: a function that measures.

    `at_least`, `at_most`: what is wanted; the sheet then says if it is reached. A number, or the name of what you wrote with `assumed` or `given`:
    the sheet then says when nobody but you wants it. `plus_minus`: how far the answer may be from reality, because of what was assumed or measured
    by hand. Reached by less than that, it is "close", not a yes. `check`: the same found in another way, a number
    worked out by hand or a function; both must agree within `tolerance`. `live`: it changes along a film, and the film shows it.
    Its check is then {frame: number}, for the frames where you know it."""
    if not callable(value):
        raise TypeError(f"record.answer({name!r}): give a function that measures the finished scene, like lambda: ..., not {value!r}")
    if live and check is not None and not isinstance(check, dict):
        raise TypeError(f"record.answer({name!r}): it changes from one frame to the next, so its check is {{frame: number}}")
    if check is not None and tolerance is None:
        raise TypeError(f"record.answer({name!r}): how far may it be from its check? Add tolerance=")
    _add(ANSWERS, name, {"value": value, "unit": unit, "at_least": at_least, "at_most": at_most, "check": check, "tolerance": tolerance, "live": live, "plus_minus": plus_minus})


def clear():
    """Nothing yet. `hf scene` calls it before each scene."""
    for kept in (GIVEN, ASSUMED, ANSWERS, WORDS):
        kept.clear()


def read(frames=None):
    """Measures everything, now. Returns the record as JSON, None when nothing was written. Raises Mismatch. `hf scene` calls it on the finished scene.

    `frames`: where the live answers are read, each in turn; the rest is measured at the first of them."""
    if not (GIVEN or ASSUMED or ANSWERS or WORDS):
        return None
    scene, frames = bpy.context.scene, list(frames or [bpy.context.scene.frame_current])
    before = scene.frame_current
    _go(scene, frames[0])
    wrong, found = [], {**WORDS, "given": [], "assumed": [], "answers": []}
    for one in GIVEN:
        value = _plain(one["given"])
        row = {"name": one["name"], "unit": one["unit"], "given": value, "built": None, "off": None, "tolerance": one["tolerance"], "source": one["source"]}
        if one["built"]:
            row["built"] = _plain(one["built"]())
            row["off"] = _apart(value, row["built"], one["unit"])
            if row["off"] is None or row["off"] > one["tolerance"] + 1e-9:
                gap = "" if row["off"] is None else f", {row['off']:g} {one['unit']} apart (tolerance {one['tolerance']:g})"
                wrong.append(f"{one['name']}: given {said(value)} {one['unit']}, built {said(row['built'])}{gap}".rstrip())
        found["given"].append(row)
    found["assumed"] = [{**one, "value": _plain(one["value"])} for one in ASSUMED]
    for one in ANSWERS:
        row = {"name": one["name"], "unit": one["unit"], "value": _plain(one["value"]())}
        if one["at_least"] is not None or one["at_most"] is not None:
            low, high = _limit(one["at_least"], one), _limit(one["at_most"], one)
            row |= {"at_least": low, "at_most": high, "reached": (low is None or row["value"] >= low - 1e-9) and (high is None or row["value"] <= high + 1e-9)}
            if any(isinstance(one[end], str) and any(other["name"] == one[end] for other in ASSUMED) for end in ("at_least", "at_most")):
                row["wanted"] = "assumed"
        if one["plus_minus"]:
            row["plus_minus"] = one["plus_minus"]
        if one["check"] is not None and not one["live"]:
            row |= {"check": _plain(one["check"]), "tolerance": one["tolerance"]}
            wrong += _against(one, row["value"], row["check"])
        found["answers"].append(row)
    if any(one["live"] for one in ANSWERS):
        seen = {one["name"]: {} for one in ANSWERS if one["live"]}
        for frame in frames:
            _go(scene, frame)
            for one in ANSWERS:
                if one["live"]:
                    seen[one["name"]][str(frame)] = _plain(one["value"]())
        for one, row in zip(ANSWERS, found["answers"]):
            if one["live"]:
                known = {frame: number for frame, number in (one["check"] or {}).items() if str(frame) in seen[one["name"]]}
                row |= {"live": seen[one["name"]]} | ({"check": known, "tolerance": one["tolerance"]} if known else {})
                wrong += [line for frame, number in known.items() for line in _against(one, row["live"][str(frame)], number, f" at frame {frame}")]
    _go(scene, before)
    if wrong:
        raise Mismatch("The scene is not what was given. Nothing was rendered.\n  " + "\n  ".join(wrong) + "\nCorrect the scene, or the tolerance if it is really enough.")
    return found


def said(value):
    """For people: 2 decimals, and a third one when it matters."""
    if isinstance(value, (list, tuple)):
        return " ".join(map(said, value))
    if isinstance(value, float):
        return f"{value:.2f}" if abs(value * 100 - round(value * 100)) < 0.05 or abs(value) >= 10 else f"{value:.3f}"
    return str(value)


def _limit(end, one):
    """A number, or the one that the record has under that name."""
    if not isinstance(end, str):
        return end
    for other in GIVEN + ASSUMED:
        if other["name"] == end:
            value = _plain(other.get("given", other.get("value")))
            if isinstance(value, (int, float)):
                return value
    raise ValueError(f"record.answer({one['name']!r}): no number is given or assumed under the name {end!r}")


def _add(rows, name, row):
    if any(one["name"] == name for one in rows):
        raise ValueError(f"the record has {name!r} already: give each thing its own name")
    rows.append({"name": name, **row})


def _against(one, value, check, when=""):
    apart = _apart(value, check, one["unit"])
    if apart is not None and apart <= one["tolerance"] + 1e-9:
        return []
    return [f"{one['name']}{when}: the scene says {said(value)} {one['unit']}, its check {said(check)} (tolerance {one['tolerance']:g})"]


def _go(scene, frame):
    scene.frame_set(frame)  # also for the current one: a script that has just written keyframes stands at its last value
    bpy.context.view_layer.update()


def _plain(value):
    """Numbers, words and lists of them."""
    value = value() if callable(value) else value
    if isinstance(value, (str, bool, int)) or value is None:
        return value
    try:
        return round(float(value), 4)
    except TypeError:
        return [_plain(part) for part in value]


def _apart(one, other, unit):
    """The largest difference. None: they cannot be compared. Angles meet again at 360."""
    ones, others = (list(x) if isinstance(x, (list, tuple)) else [x] for x in (one, other))
    if len(ones) != len(others) or any(isinstance(x, str) or x is None for x in ones + others):
        return 0.0 if ones == others else None
    gaps = [abs(a - b) for a, b in zip(ones, others)]
    return round(max(min(gap, 360 - gap) if unit == "°" and gap <= 360 else gap for gap in gaps), 4)
