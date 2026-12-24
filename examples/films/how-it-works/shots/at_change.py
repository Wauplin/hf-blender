"""6 Change: the seven shots of a film as a contact sheet. One of them turns to night, the others stay."""

import math

import craft
import frames
import timing

SHOTS, ROWS, CHANGED = 7, 3, 3


def build(world):
    t0, p, kit = timing.STARTS["change"], world.palette, world.kit
    spot = world.place("change", "6 Change", 5.1)
    desk = craft.empty("Sheet", (0.05, 0.25, 0.86), spot)
    desk.rotation_euler = (math.radians(20), 0, 0)
    craft.box(kit, (0, 0, -0.14), (10.7, 3.75, 0.20), p["white"], 0.09, desk)
    craft.box(kit, (0.05, 0.7, 0.36), (8.4, 1.4, 0.7), p["cobalt"], 0.16, spot)
    picked = t0 + 1.0
    lift = lambda t: world.ramp(t, picked, 0.45, "out_back") * (1 - 0.72 * world.ramp(t, picked + 2.75, 0.5))  # noqa: E731
    column = craft.empty("Changed shot", parent=desk)
    world.bake(column, "location", lambda t: ((CHANGED - (SHOTS - 1) / 2) * 1.47, 0, 0.55 * lift(t)))
    craft.box(kit, (0, -0.13, 0.02), (1.42, 3.30, 0.09), p["coral"], 0.04, column)
    for s in range(SHOTS):
        x = (s - (SHOTS - 1) / 2) * 1.47
        parent = column if s == CHANGED else desk
        here = 0 if s == CHANGED else x
        ink = p["white"] if s == CHANGED else p["ink"]
        craft.words(f"shot {s + 1}", 0.25, world.display, ink, (here, 1.22, 0.07 if s == CHANGED else -0.036), parent)
        for r in range(ROWS):
            moment, y = ((s * ROWS + r) * 1.0) / (SHOTS * ROWS - 1), 0.66 - r * 0.86
            card = frames.place_card(f"Frame {s}-{r}", frames.card(p, moment), parent, (here, y, 0.07 if s == CHANGED else -0.038), 0.76)
            if s != CHANGED:
                continue
            new = frames.place_card(f"New {s}-{r}", frames.card(p, moment, night=True), parent, (here, y, 0.07), 0.76)
            at = picked + 1.05 + 0.32 * r
            hop = lambda t, at=at: math.sin(math.pi * min(max((t - at) / 0.5, 0), 1))  # noqa: E731
            for obj, old in ((card, True), (new, False)):
                world.bake(obj, "location", lambda t, y=y, hop=hop: (0, y, 0.07 + 0.75 * hop(t)))
                half = 0 if old else -math.pi
                world.bake(obj, "rotation_euler", lambda t, at=at, half=half: (0, half + math.pi * world.ramp(t, at, 0.5), 0))
                world.visible(obj, lambda t, at=at, old=old: (t < at + 0.25) == old)
