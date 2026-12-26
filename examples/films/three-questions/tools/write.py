"""Writes film.toml. Every number on screen comes from assets/data, none is typed here.

    python tools/write.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "shots"))
import layout  # noqa: E402

NAME = "hf scene"
FPS = 30
data = {name: json.loads((ROOT / f"assets/data/{name}.json").read_text()) for name in ("plans", "bathroom", "street", "masks.out", "shade-lines", "check")}


def metres(far):
    return f"{far:.1f} m" if far < 10 else f"{far:.0f} m"


rooms, street, masks, check = data["bathroom"]["layouts"], data["street"], data["masks.out"], data["check"]
shade = data["shade-lines"]["share of the zone in the shade, %"]
film = json.loads((ROOT / "assets/data/seen.json").read_text())  # the same question asked to the street of this film, by tools/seen.py
seen = {version: layout.first_seen(masks, version) for version in layout.VERSIONS}
brake = {speed: layout.brake_here(street, speed) for speed in ("30", "50")}
wide, long, _ = data["plans"]["room"]
for version, far in seen.items():
    pairs = list(zip(film[version]["distances"], film[version]["seen"]))
    near = next(a + (b - a) * (p - 0.5) / (p - q) for (a, p), (b, q) in zip(pairs, pairs[1:]) if p >= 0.5 > q)
    assert metres(near) == metres(far), f"{version}: the film's street says {near:.2f} m, the count of pixels {far:.2f} m"

PAPER = "#D2D0CC"  # what the page under the plans and under the five streets looks like once rendered
GRID = "\n".join(
    [
        '[film]\ntitle = "See it before you build it"', f"fps = {FPS}", 'resolution = "1080p"\nformats = ["16:9"]\nquality = "standard"\nengine = "cycles"',
        f'outputs = ["youtube", "social"]\nfade_in = 0.4\nfade_out = 0.5\nfade_color = "{PAPER}"\nthumbnail = THUMB\nseed = 5\n',
        f'[palette]\nbg = "{PAPER}"\nink = "#1D2329"\nmuted = "#565F69"\naccent = "#1E8A5B"\naccent2 = "#D2452B"\ngood = "#0F6A43"\nbad = "#B5321B"\nlight = "#FCFBF8"\n',
        '[fonts]\ndisplay = "Inter"\ntext = "Inter"\nmono = "Inter"\n', '[audio]\nfile = "audio/bed.ogg"\nbpm = 60\n',
    ]
)  # fmt: skip

shots, texts = [], []
MARGIN, SMALL = 44, 38  # pixels of a 1080p picture: around every card, and the smallest letters of the film
LINE, ROUND = 1.35, 1.32  # heights in sizes: from line to line, and of the card of one line
CROSS = 0.3  # half of a crossfade: words may come and go with it


def shot(name, script, seconds, comes=None, **params):
    """`comes`: the transition into this shot. film.toml writes it at the end of the shot before."""
    if shots:
        shots[-1]["transition"] = comes
    shots.append({"id": name, "script": f"shots/{script}.py", "duration": seconds, "transition": None, "params": params})


def text(where, words, x, y, size, color="ink", weight=560, at=0.0, seconds=None, through=None, **more):
    """At (x, y), pixels of a 1080p picture, from the top left corner. `size` in pixels too. It stays until the end of the shot, or of the shot `through`.
    at = -CROSS: it comes with the crossfade and is complete when that ends."""
    texts.append({"shot": where, "text": words, "x": x, "y": y, "size": size, "color": color, "weight": weight, "at": at, "duration": seconds, "through": through or where, "plate": 0.0, "shade": 0.0, "width": 0.9, **more})


def card(where, words, size, color="ink", weight=600, left=MARGIN, top=None, bottom=None, **more):
    """Words on a pale card. `left` and `top` or `bottom`: where the edges of the card are, pixels from the edges of the picture."""
    if top is None:
        top = 1080 - (MARGIN if bottom is None else bottom) - size * (ROUND + LINE * words.count("\n"))
    text(where, words, left + 0.525 * size, top + 0.294 * size, size, color, weight, plate=0.88, **more)


def question(where, words, size=76, **more):
    card(where, words, size, weight=680, top=MARGIN, **more)


def fade(seconds=2 * CROSS):
    return {"type": "crossfade", "duration": seconds}


# ---- 1. the bathroom
shot("room", "room_door", 3.2, layout="today")
question("room", "Can a wheelchair turn in here?", at=0.2)
card("room", f"An invented bathroom, {wide:.2f} × {long:.2f} m", SMALL, at=0.5)

side = 1010
# what differs from the plan before: the cabinet counts, without it the circle of the second plan would be 1.5 m
PLANS = {"today": "Today: a bath", "swap": "A shower and a cabinet\ninstead of the bath", "open": "No bath, no cabinet, no step,\na wider sliding door"}
for name, layout_name, seconds, turns in (("plan-today", "today", 3.3, False), ("plan-swap", "swap", 2.8, False), ("plan-open", "open", 4.7, True)):
    room = rooms[layout_name]
    enough = room["free circle"] >= room["wanted"]
    shot(name, "room_above", seconds, fade(), layout=layout_name, turns=turns)
    text(name, PLANS[layout_name], side, 262 - 70 * PLANS[layout_name].count("\n"), 52, weight=640, at=-0.1)
    text(name, f"{room['free circle']:.1f} m", side - 8, 350, 210, "good" if enough else "bad", 700, at=0.2)
text("plan-today", "the largest free circle on the floor", side, 610, 42, at=0.3, through="plan-open")
text("plan-today", f"dashes: {room['wanted']:.1f} m, wanted in new French homes", side, 676, SMALL, at=0.3, through="plan-open")

for name, layout_name, seconds in (("mirror-today", "today", 3.1), ("mirror-open", "open", 2.9)):
    room = rooms[layout_name]
    face = room["lowest point in the mirror"] < room["eyes"] - 0.12
    shot(name, "room_seat", seconds, fade() if face else None, layout=layout_name)
    if not face:
        question(name, "And do you see your face?", through="mirror-open")
        card(name, f"Of you, it shows what is above {room['lowest point in the mirror']:.2f} m.\nYour eyes are at {room['eyes']:.2f} m.", 44, "bad", at=0.4)
    else:
        card(name, f"Now: what is above {room['lowest point in the mirror']:.2f} m.", 44, "good", at=-CROSS)
shot("home", "room_door", 2.3, None, layout="open", home=True)

# ---- 2. the crossing
shot("street", "street_corner", 3.2, None, version="today", move=[[8.6, 9.7, 3.0], [7.4, 9.5, 2.7], [-1.6, 0.6, 1.05]], lens=32)
question("street", "When does the driver see\nthe child behind the van?", at=0.1)
card("street", "An invented street", SMALL, at=0.4)

stop_at, up = layout.moment(brake["30"]), layout.IN
five = round(stop_at + 5.8, 1)
shot("five", "five", five, None)
question("five", "What the driver sees", 64, seconds=layout.OUT - 0.1, leave=0.3)
text("five", "Same street, same van, same place: five layouts", 48, 40, 50, weight=660, at=up - 0.2)
for index, (version, words) in enumerate(layout.VERSIONS.items()):
    x, y = layout.corner(index)
    y += layout.PANEL[1] + 12
    text("five", words, x, y, 38, weight=640, at=up - 0.1 + 0.06 * index)
    good = seen[version] >= brake["30"]
    text("five", f"child seen from {metres(seen[version])}" + ("" if good else ": too late"), x, y + 46, 38, "good" if good else "bad", 600, at=round(max(layout.moment(seen[version]), up + 0.1) if good else stop_at + 0.4, 2))
x, y = layout.corner(5)
text("five", "from the driver's eye\nto the crossing", x, y + 170, 40, at=up, seconds=stop_at + 0.55 - up, leave=0.3)
text("five", "At 30 km/h, the driver\nmust brake here.", x, y + 170, 44, weight=660, at=round(stop_at + 0.6, 2))
text("five", f"{street['reaction_s']:.0f} s to react, dry road.\nSeen: half of the child.", x, y + 318, SMALL, at=round(stop_at + 0.9, 2))
shot("street-new", "street_corner", 3.1, fade(), version="built", move=[[7.6, 10.6, 2.7], [6.7, 10.1, 2.5], [-1.2, 1.4, 0.95]], lens=32, settle=1.5)
card("street-new", f"5 m free and a wider pavement:\nseen from {metres(seen['built'])}, in time to stop", 52, "good", at=-CROSS)

# ---- 3. the square
shot("sun", "square_shot", 5.2, None, camera="Air", clock=[9, 15], hold=0.8)
question("sun", "Who is in the shade in July?", at=0.1, seconds=4.85)
card("sun", "Place de la République, Paris. Model\nfrom open data: IGN, Ville de Paris", SMALL, at=0.4, seconds=4.55)
NUMBER = 150  # its card is as high as the two at its right with a gap of 12
steps = (("shade-today", "today", "Today", 2.6), ("shade-planted", "planted", "24 trees, the summer they are planted", 2.8), ("shade-grown", "grown", "The same trees at 8 m, about ten years later", 2.9), ("shade-old", "old", "Decades later, at 20 m", 3.0))
for name, plan, words, seconds in steps:
    shot(name, "square_shot", seconds, fade(), camera="Walk", plan=plan, clock=[15, 15])
    percent = shade[plan]
    card(name, f"{percent:.1f}%" if percent < 10 else f"{percent:.0f}%", NUMBER, weight=700, top=MARGIN, at=-CROSS)
    card(name, words, 56, weight=640, left=580, top=MARGIN, at=-CROSS)
card("shade-today", "of the open middle in the shade, 21 July, 15:00", 42, weight=560, left=580, top=MARGIN + NUMBER * ROUND - 42 * ROUND, at=-CROSS, through="shade-old")
card("shade-planted", "The plan is invented", SMALL, at=-CROSS, through="shade-old")

shot("check", "check", 8.6, None)
question("check", "Do the shadows fall in the right place?", seconds=2.1, leave=0.3)
card("check", "The model, seen from above", SMALL, seconds=2.1, leave=0.3)
card("check", "Aerial photo, 27 August 2024 (IGN).\nRed: the edges of the computed shadows.", 48, top=MARGIN, at=2.5)
low = MARGIN + SMALL * (ROUND + 2 * LINE) + 14
card("check", f"{100 * check['same answer, share']:.0f}%", NUMBER, weight=700, bottom=low, at=3.9)
card("check", "of the open ground: model and photo agree", 48, weight=640, left=528, bottom=low + NUMBER * ROUND - 48 * ROUND, at=3.9)
card("check", f"A map without any shadow would score {100 * check['a map without shadows, share']:.0f}%.", 42, weight=560, left=528, bottom=low, at=4.1)
card("check", "Fitted to this photo: the hour,\nthe tree widths, the monument.\nNot counted: roofs, trees, monument.", SMALL, weight=540, at=4.3)

shot("name", "name", 4.3, None)
for words, height, size, weight, at in ((NAME, -0.13, 190, 720, 0.2), ("See it before you build it.", 0.02, 62, 560, 0.5), ("3D scenes written by your coding agent,\nrendered on Hugging Face Jobs", 0.155, 44, 500, 0.8), ("github.com/Wauplin/hf-scene", 0.27, 44, 640, 0.8)):
    texts.append({"shot": "name", "through": "name", "text": words, "center": height, "size": size, "color": "ink", "weight": weight, "at": at, "plate": 0.0, "shade": 0.0, "width": 0.95})


# ---- the file
def value(v):
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {value(x)}" for k, x in v.items()) + " }"
    return json.dumps(v, ensure_ascii=False)


total = sum(s["duration"] for s in shots)
begin = {s["id"]: sum(t["duration"] for t in shots[:i]) for i, s in enumerate(shots)}
LEFT, TOP = 0.06, 0.07  # the safe area of the tool
out = [f"# {total:.1f} s. Three questions, each answered by a number that can be checked. Written by tools/write.py, which reads the numbers in assets/data: change that file, not this one.\n",
       GRID.replace("THUMB", f"{begin['five'] + stop_at + 3:.2f}")]  # fmt: skip
for s in shots:
    out.append("[[shot]]\n" + "\n".join(f"{k} = {value(v)}" for k, v in s.items() if v not in (None, {})) + "\n")
fades = {s["id"]: bool(s["transition"]) for s in shots}
length = {s["id"]: s["duration"] for s in shots}
for t in texts:
    start = begin[t["shot"]] + t["at"]
    if t.get("duration"):
        end, leave = start + t["duration"], t.get("leave", 0.3)
    else:  # it goes with the picture: in the crossfade, or at the cut
        crossed = fades[t["through"]]
        behind = CROSS / 2 if t["plate"] else 0  # a card covers the one before it, bare words would mix
        end, leave = begin[t["through"]] + length[t["through"]] + (behind if crossed else 0), CROSS if crossed else 0.0
    lines = {"style": "subtitle", "text": t["text"], "at": round(start, 3), "duration": round(end - start, 3), "leave": leave}
    if "center" in t:
        lines |= {"position": "center", "offset": [0.0, t["center"]]}
    else:
        lines |= {"position": "top-left", "offset": [round(t["x"] / 1920 - LEFT, 5), round(t["y"] / 1080 - TOP, 5)]}
    lines |= {"size": round(t["size"] / 1.08, 1), "weight": t["weight"], "color": t["color"]}
    lines |= {k: t[k] for k in ("width", "shade", "plate")}
    out.append(f"# {t['shot']}\n[[text]]\n" + "\n".join(f"{k} = {value(v)}" for k, v in lines.items()) + "\n")
(ROOT / "film.toml").write_text("\n".join(out))
print(f"{total:.1f} s, {len(shots)} shots. Seen from:", {k: round(v, 1) for k, v in seen.items()}, "| brake at", brake)
