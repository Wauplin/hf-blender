"""1 Write: a sentence drops on the board, lines of code appear, and each one makes a part of the scene."""

import math

import craft
import frames
import timing

PROMPT = ("A paper boat", "at sunrise")
CODE = (  # each line makes the part of the theatre that stands beside it
    ("def build(ctx):", None),
    ("  stage(paper)", "stage"),
    ("  waves(rows=3)", "waves"),
    ("  boat('coral')", "boat"),
    ("  sun.rise(0, 120)", "sun"),
)
LINES = 1.72, 0.52  # second of the first line, seconds between two


def build(world):
    t0, p, kit = timing.STARTS["write"], world.palette, world.kit
    spot = world.place("write", "1 Write")
    typed = lambda i: t0 + LINES[0] + i * LINES[1]  # noqa: E731

    # The page, on a small desk that leans back.
    desk = craft.empty("Desk", (-2.55, 0.1, 0.62), spot)
    desk.rotation_euler = (math.radians(24), 0, 0)
    craft.box(kit, (0, 0, -0.10), (4.6, 3.3, 0.16), p["white"], 0.07, desk)
    craft.box(kit, (-2.55, 0.95, 0.34), (3.4, 1.0, 0.68), p["cobalt"], 0.14, spot)
    craft.Sheets().cut(craft.rounded(4.2, 2.95, 0.10), 0, 0.03, p["paper"]).object("Page", desk)
    cursor = craft.box(kit, (0, 0, 0.09), (0.16, 0.34, 0.08), p["coral"], 0.03, desk)
    size, left, top, step = 0.42, -1.92, 1.00, 0.54
    advance = kit.text.width("m" * 21, size, str(world.mono)) / 21
    for i, (line, part) in enumerate(CODE):  # noqa: B007
        y, x, letters = top - i * step, left, 0
        for word in line.replace("(", "( ").split(" "):
            if not word:
                letters += 1
                continue
            color = p["cobalt"] if word.endswith("(") or word == "def" else p["ink"]
            piece = craft.words(word, size, world.mono, color, (x + letters * advance, y, 0.036), desk, "LEFT")
            at = typed(i) + 0.028 * letters
            world.bake(piece, "scale", lambda t, at=at: (max(world.ramp(t, at, 0.12), 0.001),) * 3)
            letters += len(word) + (0 if word.endswith("(") else 1)

    def pen(t):
        i = min(max(int((t - t0 - LINES[0]) / LINES[1]), 0), len(CODE) - 1)
        n = min(max((t - typed(i)) / 0.028, 0), len(CODE[i][0]))
        return (left + n * advance + 0.14, top - i * step + 0.13, 0.09)

    world.bake(cursor, "location", pen)

    # The wish: a bubble of soft plastic. It comes first, large, then makes room for the code.
    bubble = craft.empty("Bubble", parent=spot)
    craft.box(kit, (0, 0, 0), (4.5, 0.42, 1.7), p["coral"], 0.20, bubble, 0.36)
    tail = craft.Sheets().cut([(-0.42, 0), (0.30, 0), (-0.62, -0.62)], -0.16, 0.16, p["coral"], lambda v: (v[0], -v[2], v[1]))
    tail = tail.object("Tail", bubble, (-1.1, 0, -0.80))
    tail.data.materials.clear()
    tail.data.materials.append(craft.plastic(p["coral"], 0.36))
    for i, line in enumerate(PROMPT):
        craft.words(line, 0.60, world.display, p["white"], (0, -0.25, 0.12 - i * 0.66), bubble, lying=False, depth=0.06)

    def there(t):
        drop, aside = world.ramp(t, t0 - 0.22, 0.60, "out_back"), world.ramp(t, t0 + 1.55, 0.6)
        return (-0.75 * aside, -0.6 + 3.1 * aside, 5.5 - 3.6 * drop + 0.15 * aside + 0.03 * math.sin(t * 2))

    world.bake(bubble, "location", there)
    world.bake(bubble, "rotation_euler", lambda t: (-0.62 + 0.02 * math.sin(t * 1.7), 0, 0.05 * math.sin(t * 1.3)))
    world.bake(bubble, "scale", lambda t: (max(world.ramp(t, t0 - 0.5, 0.35), 0.001) * (1.12 - 0.46 * world.ramp(t, t0 + 1.55, 0.6)),) * 3)

    # The scene, one part per line.
    scene = craft.empty("Scene", (2.75, 0.35, 0.02), spot)
    scene.rotation_euler = (0, 0, math.radians(-6))
    parts = {part: typed(i) + 0.28 for i, (_, part) in enumerate(CODE) if part}
    frames.Theatre(
        world, scene,
        grow=lambda part, t: max(world.ramp(t, parts[part], 0.60, "out_back" if part != "sun" else "smoother"), 0),
        play=lambda t: 0.12 + 0.75 * world.ramp(t, parts["sun"], 2.2, "smooth"),
    )  # fmt: skip
    craft.box(kit, (2.75, 0.35, 0.03), (5.0, 1.9, 0.06), p["white"], 0.03, spot).rotation_euler = (0, 0, math.radians(-6))
