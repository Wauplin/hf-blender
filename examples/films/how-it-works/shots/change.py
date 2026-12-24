import at_bill
import at_change
import craft
import timing
from world import World


def build(ctx):
    world = World(ctx, "change")
    at_bill.build(world)
    at_change.build(world)
    world.strip()
    keep(world)


def keep(world):
    """A pin on every shot that stays as it was, while the changed one renders. Gone before the camera leaves."""
    t0, p = timing.STARTS["change"], world.palette
    desk = world.ctx.scene.objects["Sheet"]
    for s in (s for s in range(at_change.SHOTS) if s != at_change.CHANGED):
        pin = craft.empty(f"Pin {s}", ((s - (at_change.SHOTS - 1) / 2) * 1.47 + 0.52, 1.33, 0), desk)
        craft.round_block(world.kit, (0, 0, 0.05), 0.17, 0.14, p["jade"], 0.04, pin)
        tick = craft.Sheets().cut([(-0.09, 0.0), (-0.055, 0.035), (-0.02, 0.0), (0.075, 0.085), (0.105, 0.05), (-0.02, -0.07)], 0.12, 0.135, p["white"])
        tick.object("Tick", pin)
        at = t0 + 2.05 + 0.07 * abs(s - at_change.CHANGED)
        size = lambda t, at=at: world.ramp(t, at, 0.3, "out_back") * (1 - world.ramp(t, t0 + 4.05, 0.25))  # noqa: E731
        world.bake(pin, "scale", lambda t, size=size: (max(size(t), 0.001),) * 3)
