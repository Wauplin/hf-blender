"""The name, in the middle of the loop."""

import craft
import timing


def build(world):
    t0, p = timing.STARTS["loop"], world.palette
    size, x = 6.4, 16.0
    body = "hf-blender"
    letters = world.kit.text.letters(body, size, 0.13, 0.010, str(world.display), (x, 0, 0))
    for i, letter in enumerate(letters):
        letter.data.materials.clear()
        letter.data.materials.append(craft.plastic(p["coral"] if i < 3 else p["ink"], 0.4))
        home = letter.location.copy()
        letter.rotation_euler = (0, 0, 0)  # they lie on the table
        at = t0 + 1.15 + 0.055 * i
        world.bake(
            letter, "location",
            lambda t, at=at, home=home: (home.x, -9.9, 0.5 - 2.2 * (1 - world.ramp(t, at, 0.7, "out_back"))),
        )  # fmt: skip
        world.visible(letter, lambda t, at=at: t > at)
