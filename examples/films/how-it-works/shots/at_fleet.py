"""3 Render: five machines pull the other 115 frames, 23 each as in the measured run. A board counts them."""

import math

import craft
import frames
import timing
from mathutils import Vector

LEAD = 1.7  # seconds that a blank frame flies to its machine


def flight(world, k):
    """Position of the k-th finished frame at a time: out of its machine, over the board, into the bucket."""
    machine, done = timing.made(k)
    a = Vector((timing.PLACES["fleet"][0] + (machine - 2) * 2.12, 0.55 - 1.30, 0.62))
    b = Vector((timing.PLACES["film"][0] + 3.0 + 0.35 * math.sin(k * 2.4), timing.PLACES["film"][1] + 0.35 + 0.3 * math.cos(k * 1.7), 2.7))
    side = 0.9 * math.sin(k * 1.31)

    def at(t):
        u = (t - done) / timing.FLIGHT
        if u >= 1:  # drops in the bucket
            return b + Vector((0, 0, -9.0 * ((u - 1) * timing.FLIGHT) ** 2 - 2.2 * (u - 1)))
        x = max(u, 0) ** 1.25
        point = a.lerp(b, x)
        point.z += 10.5 * x * (1 - x) * (1 - 0.35 * x)
        point.x += side * math.sin(math.pi * x)
        return point

    return at, done


def flying(world):
    """The finished frames on their way, for the shots that see the machines or the bucket."""
    p, ends = world.palette, (world.second(world.span[0]), world.second(world.span[-1]))
    for k in range(115):
        at, done = flight(world, k)
        gone = done + timing.FLIGHT + 0.42
        if done > ends[1] or gone < ends[0]:
            continue
        obj = frames.place_card(f"Flying {k}", frames.card(p, ((k * 1.043) % 120) / 119), scale=0.60)
        world.bake(obj, "location", at)
        spin = 0.35 * math.sin(k * 3.1)
        world.bake(
            obj, "rotation_euler",
            lambda t, d=done, s=spin: (0.95 - 0.75 * min(max((t - d) / timing.FLIGHT, 0), 1), s * (t - d), s * 0.6 * (t - d)),
        )  # fmt: skip
        world.visible(obj, lambda t, d=done, g=gone: d <= t < g)


def build(world, waiting=True):
    p, kit = world.palette, world.kit
    spot = world.place("fleet", "3 Render", 5.6)
    blank, pace = frames.card(p), (timing.WORK[1] - timing.WORK[0]) / 23
    for m in range(5):
        machine = craft.empty(f"Machine {m}", ((m - 2) * 2.12, 0.55, 0), spot)
        craft.box(kit, (0, 0, 0.80), (1.84, 1.9, 1.5), p["white"], 0.20, machine)
        craft.box(kit, (0, 0, 0.14), (1.92, 2.0, 0.22), p["cobalt"], 0.09, machine)
        craft.box(kit, (0, 0.30, 1.56), (1.30, 0.20, 0.06), p["ink"], 0.02, machine)  # where the blank frames go in
        craft.box(kit, (0, -0.96, 0.66), (1.30, 0.08, 0.20), p["ink"], 0.03, machine)  # where the pictures come out
        craft.words("RTX PRO 6000", 0.20, world.display, p["muted"], (0, -0.956, 1.12), machine, lying=False)
        # The fan on top turns while there is work.
        craft.round_block(kit, (0, -0.42, 1.56), 0.46, 0.05, p["ink"], 0.02, machine)
        fan = craft.empty("Fan", (0, -0.42, 1.60), machine)
        for i in range(5):
            blade = craft.Sheets().cut([(0.06, -0.05), (0.40, -0.13), (0.42, 0.10), (0.06, 0.05)], 0, 0.025, p["coral"])
            blade.object("Blade", fan).rotation_euler = (0.25, 0, i * 2 * math.pi / 5)
        craft.round_block(kit, (0, -0.42, 1.62), 0.10, 0.06, p["white"], 0.02, machine)
        world.bake(
            fan, "rotation_euler",
            lambda t, m=m: (0, 0, 9 * (min(max(t, timing.WORK[0] - 0.5), timing.WORK[1] + 0.3) - timing.WORK[0]) + m),
        )  # fmt: skip
        first = timing.made(m)[1]

        def beat(t, first=first):
            if not timing.WORK[0] < t < timing.WORK[1] + 0.2:
                return (1, 1, 1)
            u = ((t - first) / pace) % 1
            press = 0.030 * math.exp(-u * 3.2)
            return (1 + press * 0.5, 1 + press * 0.5, 1 - press)

        world.bake(machine, "scale", beat)

    if waiting:  # blank frames come from the rack of `price`, one ahead of each machine
        ends = world.second(world.span[0]), world.second(world.span[-1])
        for k in range(115):
            m, done = timing.made(k)
            arrive = done - 0.12
            if arrive < ends[0] or arrive - LEAD > ends[1]:
                continue
            obj = frames.place_card(f"Blank {k}", blank, spot, scale=0.60)
            goal = Vector(((m - 2) * 2.12, 0.85, 1.45))
            origin = Vector((-10, 0.9 + 0.35 * math.sin(k), 2.0 + 0.3 * math.cos(k * 1.7)))

            def way(t, goal=goal, origin=origin, arrive=arrive):
                x = min(max((t - arrive + LEAD) / LEAD, 0), 1) ** 0.9
                point = origin.lerp(goal, x)
                point.z += 2.6 * x * (1 - x)
                return point

            world.bake(obj, "location", way)
            world.bake(obj, "rotation_euler", lambda t, a=arrive: (0.3 + 1.27 * min(max((t - a + LEAD) / LEAD, 0), 1) ** 2, 0, 0))
            world.visible(obj, lambda t, a=arrive: a - LEAD <= t < a + 0.02)

    # The count, on a board behind the machines: 5 sampled frames, then what the fleet has made.
    sign = craft.empty("Count", (2.55, 2.75, 0), spot)
    craft.box(kit, (0, 0, 1.55), (5.0, 0.30, 1.60), p["cobalt"], 0.14, sign)
    for x in (-1.8, 1.8):
        craft.box(kit, (x, 0.05, 0.4), (0.24, 0.24, 0.9), p["cobalt_dark"], 0.05, sign)
    craft.words("/ 120", 1.0, world.display, p["white"], (0.12, -0.17, 1.20), sign, "LEFT", lying=False)
    steps = list(range(5, 121, 5))
    for i, n in enumerate(steps):
        shown = timing.made(n - 6)[1] if n > 5 else -99
        until = timing.made(steps[i + 1] - 6)[1] if n < 120 else 999
        if shown > world.second(world.span[-1]) or until < world.second(world.span[0]):
            continue
        number = craft.words(str(n), 1.0, world.display, p["butter"], (-0.12, -0.17, 1.20), sign, "RIGHT", lying=False)
        world.visible(number, lambda t, a=shown, b=until: a <= t < b)
