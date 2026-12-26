"""The answers of bathroom.py from plans.json alone: plane geometry, no Blender. The scene compares itself with them before it is rendered."""

import json
from pathlib import Path

import numpy as np

PLANS = json.loads(Path(__file__).with_name("plans.json").read_text())
FLOOR = ("bath", "shower", "cabinet", "toilet", "basin", "door leaf")
EYE, AWAY = 1.15, 0.75  # height of the eyes in the chair, and how far they are from the mirror


def free_circle(plan):
    """Diameter: each thing is a rectangle on the floor, each point of a grid has its distance to the nearest one."""
    wide, long, _ = PLANS["room"]
    x, y = np.meshgrid(np.arange(0.005, wide, 0.005), np.arange(0.005, long, 0.005))
    radius = np.minimum.reduce([x, wide - x, y, long - y])
    for x1, x2, y1, y2, *_ in (plan[name] for name in FLOOR if name in plan):
        radius = np.minimum(radius, np.hypot(np.maximum(np.maximum(x1 - x, x - x2), 0), np.maximum(np.maximum(y1 - y, y - y2), 0)))
    return 2 * float(radius.max())


def beside_the_toilet(plan):
    """Free width on the side where the chair waits, over the last 1.30 m before the wall."""
    left, long = plan["toilet"][0], PLANS["room"][1]
    return left - max([0] + [plan[name][1] for name in FLOOR if name in plan and plan[name][1] <= left and plan[name][3] > long - 1.30])


def lowest_seen(plan):
    """The lowest point of yourself in the mirror. Light comes back at the same angle: the eyes, the bottom of the mirror, twice the way down.
    The front edge of the basin can hide more."""
    _, _, _, _, bottom, _ = plan["mirror"]
    front, top = plan["basin"][0], plan["basin"][5]
    share = (front - (plan["mirror"][0] - AWAY)) / AWAY  # of the way to the mirror, where the basin begins
    over_the_basin = (top - EYE * share / 2) / (1 - share / 2)
    return max(2 * bottom - EYE, over_the_basin)


if __name__ == "__main__":
    for plan in PLANS["layouts"].values():
        print(f"{plan['name']}: circle {free_circle(plan):.2f} m, beside the toilet {beside_the_toilet(plan):.2f} m, lowest point seen {lowest_seen(plan):.2f} m")
