"""How many legs a mesh stands on, from slices just above the ground. Standard library only: the command line asks before a Job is paid."""

import json
import math
import struct
from array import array
from pathlib import Path

SLICES = (0.05, 0.075, 0.1, 0.125, 0.15, 0.175, 0.2)  # where to cut, shares of the height
CELL = 0.015  # how near two pieces of outline are one leg, shares of the height
THIN = 0.03  # smaller than this is a crumb
NARROW = 0.42  # legs that touch each other look like one: what stands on so little, shares of the height, is upright
NUMBERS = {5121: "B", 5123: "H", 5125: "I"}


def legs(path: Path) -> int:
    """2 for what stands upright on two legs, 4 for an animal on its legs, 0 when the slices do not tell: a wide base, something that sits.
    Only for what has legs, says its name: a vase stands upright too."""
    try:
        triangles = read(path)
        pieces = [outline(triangles, share) for share in SLICES]
    except (OSError, ValueError, KeyError, IndexError, TypeError, struct.error):  # compressed, or not made of plain triangles
        return 0
    outlines = [[((x + u) / 2, (z + w) / 2) for x, u, z, w in feet] for feet in pieces]
    counts = [len(feet) for feet in outlines]
    if sum(count >= 4 for count in counts) >= 3:
        return 4
    two = [feet for feet in outlines if len(feet) == 2]
    if len(two) >= 3 and all(math.dist(*feet) < 0.6 for feet in two):  # farther apart: the front and the back legs of an animal
        return 2
    three = [feet for feet in outlines if len(feet) == 3]
    if len(three) >= 3 and all(math.dist(a, b) < 0.5 for feet in three for a in feet for b in feet):  # two legs and a tail that hangs down
        return 2
    every = [piece for feet in pieces for piece in feet]
    base = max(max(p[1] for p in every) - min(p[0] for p in every), max(p[3] for p in every) - min(p[2] for p in every)) if every else 1
    return 2 if max(counts) <= 2 and base < NARROW else 0


def read(path: Path) -> list[tuple]:
    """The triangles, as three points each; the height goes from 0 to 1."""
    data = path.read_bytes()
    if data[:4] != b"glTF":
        raise ValueError("not a GLB")
    length = struct.unpack_from("<I", data, 12)[0]
    scene, start = json.loads(data[20 : 20 + length]), 20 + length + 8
    triangles = []
    for part in (part for mesh in scene["meshes"] for part in mesh["primitives"]):
        where = accessor(scene, data, start, part["attributes"]["POSITION"], "f", 3)
        points = list(zip(where[::3], where[1::3], where[2::3]))
        order = accessor(scene, data, start, part["indices"], None, 1)
        triangles += [(points[a], points[b], points[c]) for a, b, c in zip(order[::3], order[1::3], order[2::3])]
    low, high = min(p[1] for t in triangles for p in t), max(p[1] for t in triangles for p in t)
    size = high - low
    if size <= 0:
        raise ValueError("flat")
    return [tuple((x / size, (y - low) / size, z / size) for x, y, z in t) for t in triangles]


def accessor(scene: dict, data: bytes, start: int, number: int, kind: str | None, width: int) -> array:
    one = scene["accessors"][number]
    view = scene["bufferViews"][one["bufferView"]]
    numbers = array(kind or NUMBERS[one["componentType"]])
    first, count = start + view.get("byteOffset", 0) + one.get("byteOffset", 0), one["count"] * width
    step, row = view.get("byteStride") or 0, numbers.itemsize * width
    if step and step != row:
        numbers.frombytes(b"".join(data[first + i * step : first + i * step + row] for i in range(one["count"])))
    else:
        numbers.frombytes(data[first : first + numbers.itemsize * count])
    return numbers


def outline(triangles: list[tuple], level: float) -> list[tuple[float, float, float, float]]:
    """Each separate piece of the model at this height: from x, to x, from z, to z."""
    cells: dict[tuple[int, int], tuple[float, float]] = {}
    for triangle in triangles:
        ups = [p[1] > level for p in triangle]
        if ups[0] == ups[1] == ups[2]:
            continue
        ends = []
        for a, b in ((0, 1), (1, 2), (2, 0)):
            if ups[a] != ups[b]:
                (x, y, z), (u, v, w) = triangle[a], triangle[b]
                t = (level - y) / (v - y)
                ends.append((x + t * (u - x), z + t * (w - z)))
        steps = 1 + int(math.dist(*ends) / CELL)
        for i in range(steps + 1):
            x, z = (p + (q - p) * i / steps for p, q in zip(*ends))
            cells[(math.floor(x / CELL), math.floor(z / CELL))] = (x, z)
    pieces = []
    while cells:
        todo, piece = [next(iter(cells))], []
        piece.append(cells.pop(todo[0]))
        while todo:
            i, j = todo.pop()
            for near in ((i + a, j + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
                if near in cells:
                    piece.append(cells.pop(near))
                    todo.append(near)
        pieces.append((min(p[0] for p in piece), max(p[0] for p in piece), min(p[1] for p in piece), max(p[1] for p in piece)))
    large = [p for p in pieces if max(p[1] - p[0], p[3] - p[2]) > THIN]
    return [p for p in large if not any(q is not p and q[0] <= p[0] and p[1] <= q[1] and q[2] <= p[2] and p[3] <= q[3] for q in large)]  # not the hollow of a leg
