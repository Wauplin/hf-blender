"""2 Price: a rack holds the 120 frames of the measured run. Five of them are rendered, and a ticket gives the price."""

import math

import craft
import frames
import timing

SCALE, STEP = 0.86, 0.080


def build(world):
    t0, p, kit = timing.STARTS["price"], world.palette, world.kit
    spot = world.place("price", "2 Estimate", 4.6, -6.0)
    craft.box(kit, (0, -0.70, 0.16), (10.3, 1.25, 0.32), p["cobalt"], 0.12, spot)
    craft.box(kit, (0, -0.70, 0.33), (9.9, 0.86, 0.06), p["cobalt_dark"], 0.02, spot)
    # Frames wait on edge, like slides in a tray. The five are drawn out, turn to us and get their picture.
    blank = frames.card(p)
    out = {k: t0 + 1.55 + 0.24 * i for i, k in enumerate(timing.SAMPLED)}
    for k in range(timing.FRAMES):
        x = (k - (timing.FRAMES - 1) / 2) * STEP
        edge = (math.pi / 2, 0, math.pi / 2)
        if k not in out:
            card = frames.place_card(f"Slide {k}", blank, spot, (x, -0.70, 0.62), 0.56)
            card.rotation_euler = edge
            continue
        i, at = timing.SAMPLED.index(k), out[k]
        goal = ((i - 2) * 1.92, -0.72, 1.30)
        waiting = frames.place_card(f"Slide {k}", blank, spot, scale=0.56)
        done = frames.place_card(f"Sample {k}", frames.card(p, k / 119), spot)

        def way(t, x=x, at=at, goal=goal):
            up = world.ramp(t, at, 0.75, "out_back")
            return (x + (goal[0] - x) * min(max(up, 0), 1), -0.70 + (goal[1] + 0.70) * up, 0.62 + (goal[2] - 0.62) * up)

        def turn(t, at=at):
            u = world.ramp(t, at + 0.05, 0.60)
            return (math.pi / 2 - 0.42 * u, 0, math.pi / 2 * (1 - u))

        for obj, first in ((waiting, True), (done, False)):
            world.bake(obj, "location", way)
            world.bake(obj, "rotation_euler", turn)
            world.bake(obj, "scale", lambda t, at=at: (0.56 + (SCALE + 0.18 - 0.56) * world.ramp(t, at, 0.6),) * 3)
            world.visible(obj, lambda t, at=at, first=first: (t < at + 0.30) == first)

    # The till: a ticket comes out of it when the fifth frame is measured.
    till = craft.empty("Till", (0, 2.0, 0), spot)
    craft.box(kit, (0, 0, 0.62), (5.4, 1.5, 1.24), p["white"], 0.20, till)
    craft.box(kit, (0, -0.15, 1.25), (4.7, 0.26, 0.05), p["ink"], 0.02, till)
    for i in range(5):  # one lamp per measured frame
        at = out[timing.SAMPLED[i]] + 0.45
        craft.round_block(kit, (1.45 + i * 0.22, -0.76, 0.95), 0.07, 0.05, p["dots"], 0.01, till).rotation_euler = (math.pi / 2, 0, 0)
        lamp = craft.round_block(kit, (1.45 + i * 0.22, -0.79, 0.95), 0.075, 0.06, p["jade"], 0.01, till)
        lamp.rotation_euler = (math.pi / 2, 0, 0)
        world.bake(lamp, "scale", lambda t, at=at: (max(world.ramp(t, at, 0.2, "out_back"), 0.001),) * 3)
    ticket = craft.empty("Ticket", parent=till)
    upright = lambda v: (v[0], -v[2], v[1])  # noqa: E731
    teeth = [(2.2 - i * 0.22, 2.62 + (0.10 if i % 2 else 0)) for i in range(21)]
    paper = craft.Sheets().cut([(-2.2, 0), (2.2, 0), *teeth], -0.02, 0.02, p["paper"], upright)
    paper.cut(craft.rounded(3.7, 0.025, 0.01, 0, 0.98), 0.02, 0.024, p["ink"], upright)
    paper.object("Ticket paper", ticket)
    craft.words("$0.92", 1.42, world.display, p["coral"], (0, -0.03, 1.28), ticket, lying=False, depth=0.05)
    craft.words("120 frames in 3 min 35 s", 0.35, world.display, p["ink"], (0, -0.026, 0.58), ticket, lying=False)
    craft.words("estimate, 5 x RTX PRO 6000", 0.30, world.display, p["muted"], (0, -0.026, 0.18), ticket, lying=False)
    printed = t0 + 3.55

    def feed(t):  # printed in three short pulls
        u = (t - printed) / 0.85
        u = sum(world.ease("out_cubic", u * 3 - i) for i in range(3)) / 3
        return (0, -0.15, -1.62 + 3.02 * u)

    world.bake(ticket, "location", feed)
    ticket.rotation_euler = (-0.10, 0, 0)
