"""The answers of kitchen.py from plan.json alone, without Blender: the floor in squares of 5 mm, and the free ones counted along lines.

uv run --with numpy python check.py"""

import json
from pathlib import Path

import numpy as np

PLAN = json.loads(Path(__file__).with_name("plan.json").read_text())
SQUARE = 0.005


def floor(version, oven_open=False):
    """True where nothing stands. The first index is x, the second y."""
    wide, long, _ = PLAN["room"]
    free = np.ones((round(wide / SQUARE), round(long / SQUARE)), bool)
    things = [PLAN["fridge"], PLAN["units"], PLAN["versions"][version]["other units"]]
    if oven_open:
        edge = PLAN["units"][1]
        things.append([edge, edge + PLAN["assumed"]["open oven door"][0], *PLAN["oven"]])
    for x1, x2, y1, y2, *_ in things:
        free[round(x1 / SQUARE) : round(x2 / SQUARE), round(y1 / SQUARE) : round(y2 / SQUARE)] = False
    return free


def across(version, oven_open=False):
    """The narrowest free line across the room, in front of the oven."""
    rows = floor(version, oven_open)[:, round(PLAN["oven"][0] / SQUARE) : round(PLAN["oven"][1] / SQUARE)]
    return round(float(rows.sum(0).min()) * SQUARE, 3)


def behind_the_cook(version):
    """What is left behind somebody who works at the units."""
    return across(version) - PLAN["assumed"]["somebody who works at the units"][0]


if __name__ == "__main__":
    for key, version in PLAN["versions"].items():
        print(f"{version['name']:34} free {across(key):.2f} m, behind somebody at work {behind_the_cook(key):.2f} m, behind the open oven door {across(key, True):.2f} m")
