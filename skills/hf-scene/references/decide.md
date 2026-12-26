# Pictures to decide with

For a room, a shop, a garden, a street, a hall, a thing that must fit. Read [bpy.md](bpy.md) too before you write the scene.

## 1. The question, and what is known

Ask in one message, with your best guess for each, so that the user can answer "yes, but 2.45":

- What do you hesitate between? What would make you say no to a version?
- The shell: length, width, height, each door and window (place, width, height of the sill). What stays where it is?
- The things that must fit, with three dimensions. Which way do doors and drawers open?
- For bodies, doors and appliances, a range is enough, and more honest than one number: "how far does the open oven door reach, 40 to 50 cm?" How much room do you want to pass, and who says so?
- From where will you look: standing at the door, seated, from the street? For the sun: the address or town, and where north is.

A photo or a hand-drawn plan helps to understand. It gives no dimension by itself, unless one length in it is known: say which one you used.

**No answer for a number? Go on with a usual value, and write it as assumed.** Never put it silently in the code. Two that disagree (the parts of a wall are longer than the wall)? Ask, do not average.

## 2. Place the things first: free, on your machine

The user gives the size of the furniture, seldom its place. **A number measured on one place that you picked compares your picks, not the versions.** So look for the best place of each version before you render anything.
Things are rectangles on the floor, `(x from, x to, y from, y to)`; a table with its chairs pulled out and people on them is one rectangle, about 0.75 m larger on each side where somebody sits (an assumption: write it down).

```python
"""place.py: for each version, the place that leaves the widest way through. python place.py"""
import heapq
from math import hypot

ROOM, STEP = (3.1, 4.2), 0.1


def way(things, start, end):
    """The widest round thing that gets from start to end between the walls and the things, in metres."""
    cells = [round(ROOM[0] / STEP), round(ROOM[1] / STEP)]
    def free(c):
        x, y = (c[0] + 0.5) * STEP, (c[1] + 0.5) * STEP
        gaps = [hypot(max(a - x, x - b, 0), max(c - y, y - d, 0)) for a, b, c, d in things]
        return 2 * min([x, ROOM[0] - x, y, ROOM[1] - y, *gaps])
    first, last = (tuple(int(v / STEP) for v in p) for p in (start, end))
    seen, heap = set(), [(-free(first), first)]
    while heap:
        width, c = heapq.heappop(heap)
        if c == last:
            return -width
        if c in seen:
            continue
        seen.add(c)
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if n not in seen and 0 <= n[0] < cells[0] and 0 <= n[1] < cells[1]:
                heapq.heappush(heap, (max(width, -free(n)), n))


worktop, best = (0, 0.62, 0, 4.2), []
for wide, long in ((1.2, 2.3), (2.3, 1.2)):                            # a table of 1.2 x 0.8 m with people on both long sides, both ways round
    for i in range(32):
        for j in range(43):
            x, y = i * STEP, j * STEP
            if x >= 0.62 and x + wide <= ROOM[0] and y + long <= ROOM[1]:
                best.append((way([worktop, (x, x + wide, y, y + long)], (1.3, 0.7), (1.3, 3.5)), round(x, 1), round(y, 1), wide, long))
print("widest way from the door to the window, then x, y, width, length:", max(best))
```

**A thing in the middle leaves two narrow ways; off the middle, it leaves one good one.** Right to about 10 cm; the picture measures the rest. Both ends must be free spots, half a metre or more from the walls, or they narrow every way: move them if all the places give the same width.
Do it for each version, and for the ways that matter: door to window, door to sofa, behind the chairs. Add the door and its swing as a thing to keep free. **Then draw the best place of each version**, and tell the user the number, even if it does not decide: light, view and the way through may.

## 3. One file of dimensions, one scene

`plan.json` holds what the user gave, in metres; `room.py` reads it and declares it. Each version changes only what the user hesitates about: same camera, same light, same colours. Nicer tiles in one version decide for the user.

```python
"""A narrow kitchen: does an island leave room to pass?"""
import json
from pathlib import Path

import bpy
from hf_scene import kit
from hf_scene.kit import measure, record, solid
from mathutils import Vector

PLAN = json.loads((Path(__file__).parent / "plan.json").read_text())   # {"room": [3.1, 4.2, 2.5], "worktop": [0, 0.62, 0, 4.2, 0, 0.92], "island": {"small": [1.55, 2.15, 1.2, 3, 0, 0.92], "large": ...}}


def build(ctx):
    which = ctx.params.get("version", "small")                         # --vary version=none,small,large
    wide, long, high = PLAN["room"]
    paint, wood = kit.material.plastic("#E9E6DF", roughness=0.8), kit.material.wood("#B98A5A")
    # a box by its sides: x from, x to, y from, y to, bottom, top
    solid.box("Floor", (0, wide, 0, long, -0.1, 0), wood)
    walls = [solid.box("West", (-0.1, 0, 0, long, 0, high), paint), solid.box("East", (wide, wide + 0.1, 0, long, 0, high), paint),
             solid.box("North", (0, wide, long, long + 0.1, 0, high), paint)]
    worktop = solid.box("Worktop", PLAN["worktop"], paint)

    record.question("Does an island leave room to pass?")
    record.version({"none": "No island", "small": "Island of 60 cm", "large": "Island of 90 cm"}[which])
    record.note("Not for construction.")
    record.given("room, inside", [wide, long, high], "measured by the user",
                 built=lambda: (measure.box(walls[1])[0] - measure.box(walls[0])[1], measure.box(walls[2])[2], measure.box(walls[1])[5]))
    record.given("worktop", PLAN["worktop"], "measured by the user", built=worktop)
    record.assumed("room to pass", 0.90, "usual for one person")
    if which != "none":
        sides = PLAN["island"][which]
        island = solid.box("Island", sides, wood, bevel=0.004)
        record.given("island", sides, "the user's sketch", built=island)
        record.answer("between worktop and island", lambda: measure.distance(worktop, island), at_least="room to pass",
                      check=sides[0] - PLAN["worktop"][1], tolerance=0.01)

    kit.light.background("#F3F6FA", 0.9)                               # no ceiling in this one: the sky lights the room
    kit.light.area("Window", (wide / 2, 0.2, 2.2), (wide / 2, long, 0.8), 60, 1.5)
    camera("Above", (wide / 2, long / 2, 8), (wide / 2, long / 2, 0), 50, metres=max(wide, long) * 1.6)
    ctx.scene.camera = camera("Door", (wide / 2, -1.2, 1.6), (wide / 2, long, 0.9), 22)     # eyes of somebody who stands


def camera(name, place, target, lens, metres=None):
    data = bpy.data.cameras.new(name)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location, data.lens = place, lens
    obj.rotation_euler = (Vector(target) - Vector(place)).to_track_quat("-Z", "Y").to_euler()
    if metres:                                                         # a plan: how wide the picture is, in metres. 4:3 shows only 3/4 of that upwards
        data.type, data.ortho_scale = "ORTHO", metres
        obj.rotation_euler = (0, 0, 0)
    return obj
```

```bash
hf scene image room.py --assets plan.json --vary version=none,small,large --camera Door,Above --size 1600x1200 --draft --project kitchen
```

The draft is smaller than `--size` on purpose. `contact.jpg` has all versions side by side, with their numbers: send that one. When the sun or a car moves, `hf scene draft room.py --vary ...` makes one video of all versions at the same moment.

- **`record.given(name, value, source, built=...)`**: `built` is the object, or a function that measures it. More than 1 cm apart (`tolerance`), nothing is rendered: correct the scene, not the tolerance.
- **`record.assumed(name, value, why)`**: every number that decides something and that nobody gave. A whole number alone is a count: write `3.0` for 3 metres. **A body, a door, an appliance is a range**: add `plus_minus=0.05`.
- **`record.answer(name, function, at_least=, plus_minus=, check=, tolerance=)`**: the number that settles the question. Is the wish yours, not the user's? Then `at_least` is the name of its `assumed`, as above, and the page says "assumed".
  `plus_minus`: the ranges that the answer rests on, added up. Closer to the limit than that, the number is amber and "close": tell the user that it is not a yes, and what to measure. `check` is the same found **in another way**: by hand from the plan, never by the same function.
- `measure`: `box size distance free_circle clearance seen shade`. The sun of a place and hour: `kit.sunlight.sun(latitude, longitude, "2026-06-21 18:00", "Europe/Paris", north=0)`.
- A wall between the camera and the room: `wall.visible_camera = False`. It still gives light and shade.
- A thing in several pieces (a sofa, a chair): give the list of its pieces to `built` and to `measure`. All the measures: [measure.md](https://raw.githubusercontent.com/Wauplin/hf-scene/main/docs/measure.md).
- A generated or decorative object proves nothing about space. A grey box with the right three dimensions does.
- Things have doors, drawers and people around them: draw what swings, and a person of a stated height for scale.
- **Light the room so that it looks like a day**: a pale background, never black, and a pale glowing pane in each window (`kit.material.glow("#EAF3FF", 3.0)`), else windows are black holes.
- A refused draft still costs the minute of the machines that it woke, a few cents: read your numbers again before you start one.

Complete ones to copy: [examples/places](https://github.com/Wauplin/hf-scene/tree/main/examples/places). `yard/yard.py` is the shortest, with the sun of a day; `kitchen/` has two layouts and assumed ranges; `bathroom/` a person in a wheelchair and a mirror.

## 4. Look, then tell

Read the table that the draft prints. Open every picture. From above, are all the walls in the frame? From the eye, is something close hiding the room: an open door, a head, the back of a sofa? Step aside, or leave the seated people out of that view. Is each door, window and thing where the user said, the right way round (left and right get swapped)? Then correct and draft again; most scenes need two or three rounds. Do not send a picture with a flaw that you can name: a draft costs 1 to 4 cents. When it is right, send:

1. The answer in one sentence, with its number, also when it is "none of them fits".
2. The pictures of all versions side by side, with their link.
3. **What was assumed**, and which of these would change the answer. "The door is 83 cm wide: I took a usual one. Please measure it."
4. What is not in the scene: pipes, sockets, a radiator, structure, rules. Not for construction. For a rule or a person's health, say who should check.
5. The price of the finished pictures, its upper figure, and the question: another version, or these?
