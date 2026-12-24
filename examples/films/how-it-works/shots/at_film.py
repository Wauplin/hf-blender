"""4 Film: the frames fall in a bucket, run out of it as a strip, and the strip plays."""

import math

import bpy
import craft
import frames
import timing
from craft import link


def lathe(name, profile, color, parent, sides=96):
    n = len(profile)
    vertices = [(r * math.cos(2 * math.pi * i / sides), r * math.sin(2 * math.pi * i / sides), z) for i in range(sides) for r, z in profile]
    faces = [(i * n + j, ((i + 1) % sides) * n + j, ((i + 1) % sides) * n + j + 1, i * n + j + 1) for i in range(sides) for j in range(n - 1)]
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.shade_smooth()
    data.materials.append(craft.plastic(color, 0.36))
    return link(bpy.data.objects.new(name, data), parent)


def build(world):
    t0, p, kit = timing.STARTS["film"], world.palette, world.kit
    spot = world.place("film", "4 Film")
    bucket = craft.empty("Bucket", (3.0, 0.35, 0), spot)
    profile = [(0, 0.02), (1.15, 0.02), (1.22, 0.08), (1.52, 2.02), (1.62, 2.06), (1.64, 2.14), (1.60, 2.20), (1.50, 2.20), (1.44, 2.12), (1.14, 0.16), (0, 0.14)]
    lathe("Bucket wall", profile, p["butter"], bucket)
    handle = lathe("Handle", [(1.62, -0.06), (1.72, -0.06), (1.72, 0.06), (1.62, 0.06), (1.62, -0.06)], p["white"], bucket)
    handle.location, handle.rotation_euler = (0, 0, 2.02), (math.radians(-28), 0, 0)
    craft.box(kit, (0, -1.22, 0.60), (1.42, 0.14, 0.52), p["ink"], 0.04, bucket).rotation_euler = (-0.15, 0, 0)
    chute = craft.box(kit, (0, -1.60, 0.36), (1.42, 0.85, 0.07), p["butter"], 0.03, bucket)
    chute.rotation_euler = (0.42, 0, 0)

    # What lies in it already: the pile grows with every frame that lands.
    for i in range(16):
        x = i / 15
        card = frames.place_card(f"Pile {i}", frames.card(p, (i * 0.37) % 1), bucket, scale=0.60)
        r = 0.42 + 0.25 * x
        card.location = (r * math.cos(i * 2.4), r * math.sin(i * 2.4), 0.35 + 1.25 * x)
        card.rotation_euler = (0.55 * math.cos(i * 1.9), 0.5 * math.sin(i * 2.7), i * 1.1)
        at = timing.WORK[0] + timing.FLIGHT + 0.3 + (timing.WORK[1] - timing.WORK[0]) * x
        world.visible(card, lambda t, at=at: t > at)

    def squash(t):  # it gives a little under the rain of frames
        rain = world.ramp(t, timing.WORK[0] + timing.FLIGHT, 0.4) * (1 - world.ramp(t, timing.WORK[1] + timing.FLIGHT, 0.6))
        s = 0.016 * rain * math.sin(t * 38)
        return (1 - s, 1 - s, 1 + s)

    world.bake(bucket, "scale", squash)

    screen = craft.empty("Screen", (-2.2, 0.15, 0.03), spot)
    screen.rotation_euler, screen.scale = (0, 0, math.radians(4)), (1.10,) * 3
    lit = t0 + 1.5
    frames.Theatre(
        world, screen,
        grow=lambda part, t: 1.0 if part != "boat" else 1.0,
        play=lambda t: 0.04 + 0.92 * world.ramp(t, lit, 3.4, "smooth"),
    )  # fmt: skip
