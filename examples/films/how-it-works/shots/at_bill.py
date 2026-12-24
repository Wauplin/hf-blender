"""5 Bill: ten test runs, the estimate in paper and the amount paid in plastic. benchmarks/data/hardware_fleets.json."""

import craft
import timing

# (estimate, paid) in dollars, sorted by the estimate. tools/check.py compares them with the data of the repository.
RUNS = ((1.8333, 1.8358), (1.1, 1.1015), (0.9167, 0.9187), (0.4125, 0.276), (0.24, 0.2215), (0.2133, 0.2215),
        (0.1833, 0.1833), (0.18, 0.2115), (0.1333, 0.1682), (0.0333, 0.0338))  # fmt: skip
OURS, TALL, STEP = 2, 1.75, 1.0  # the run of this film; units per dollar


def build(world):
    t0, p, kit = timing.STARTS["bill"], world.palette, world.kit
    spot = world.place("bill", "5 Bill", 5.3, -3.2)
    ground = craft.empty("Ground", (0.15, 0.55, 0), spot)
    craft.box(kit, (0, 0, 0.09), (10.5, 2.5, 0.18), p["white"], 0.08, ground)
    for i, (estimate, paid) in enumerate(RUNS):
        ours, near = i == OURS, abs(paid / estimate - 1) <= 0.08
        x = (i - 4.5) * STEP
        rise = t0 + (0.10 if ours else 2.75 + 0.09 * abs(i - OURS))
        pay = t0 + (0.95 if ours else 3.35 + 0.09 * abs(i - OURS))
        for side, amount, color, at in ((-0.20, estimate, p["paper_dim"], rise), (0.20, paid, p["jade"] if near else p["coral"], pay)):
            size = max(amount * TALL, 0.05)
            bar = craft.box(kit, (x + side, 0, 0.18 + size / 2), (0.37, 0.62, size), color, min(0.05, size * 0.3), ground, 0.5, "Bar")
            grow = lambda t, at=at: max(world.ramp(t, at, 0.55, "out_back"), 0.002)  # noqa: E731
            world.bake(bar, "scale", lambda t, g=grow: (1, 1, g(t)))
            world.visible(bar, lambda t, at=at: t > at)
            world.bake(bar, "location", lambda t, g=grow, x=x + side, s=size: (x, 0, 0.18 + s * g(t) / 2))
        gap = round((paid / estimate - 1) * 100)
        text = "0%" if gap == 0 else f"{gap:+d}%".replace("-", "\u2212")
        label = craft.words(text, 0.37, world.display, p["ink"] if near else p["coral_dark"], (x, -0.98, 0.19), ground)
        world.bake(label, "scale", lambda t, at=pay + 0.25: (max(world.ramp(t, at, 0.3, "out_back"), 0.001),) * 3)
        if ours:
            for side, at in ((-1, rise), (1, pay)):  # both amounts, on tags of paper
                tag = craft.empty("Tag", parent=ground)
                upright = lambda v: (v[0], -v[2], v[1])  # noqa: E731
                craft.Sheets().cut(craft.rounded(1.5, 0.72, 0.12), -0.03, 0, p["paper"] if side < 0 else p["jade"], upright).object("Paper", tag)
                craft.words("$0.92", 0.52, world.display, p["ink"] if side < 0 else p["white"], (0, -0.006, -0.18), tag, lying=False)
                shrink = lambda t: 1 - world.ramp(t, t0 + 2.3, 0.4)  # noqa: E731  leaves its room to the others
                tag.location = (x + side * 1.27, -0.2, 0.18 + estimate * TALL - 0.42)
                tag.rotation_euler = (-0.25, 0, 0)
                world.bake(tag, "scale", lambda t, at=at + 0.25, s=shrink: (max(world.ramp(t, at, 0.4, "out_back") * s(t), 0.001),) * 3)
    # What the colours mean, printed on the table.
    for x, color, text in ((0.6, p["paper_dim"], "estimate"), (3.4, p["jade"], "paid")):
        craft.box(kit, (x, 5.32, 0.06), (0.34, 0.34, 0.12), color, 0.04, spot)
        craft.words(text, 0.50, world.display, p["ink"], (x + 0.34, 5.14, 0.004), spot, "LEFT")
