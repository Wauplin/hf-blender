"""Reads the anchors of a frame: the screen positions of named 3D points.

The film runtime writes them into the PNG itself while Blender renders (its "Note" text field), so they are always the
ones of that very frame and follow it through every copy and cache. Format: `anchors:name=x,y,radius,visible;...`, where
x and y are fractions of the picture from its top left corner and the radius a fraction of its height.
"""

from __future__ import annotations

import struct
from functools import lru_cache
from pathlib import Path

PREFIX = "anchors:"


def dumps(points: dict[str, tuple[float, float, float, bool]]) -> str:
    return PREFIX + ";".join(f"{n}={x:.5f},{y:.5f},{r:.5f},{int(v)}" for n, (x, y, r, v) in points.items())


def loads(note: str) -> dict[str, tuple[float, float, float, bool]]:
    if not note.startswith(PREFIX):
        return {}
    points = {}
    for item in filter(None, note[len(PREFIX) :].split(";")):
        name, _, values = item.partition("=")
        x, y, radius, visible = values.split(",")
        points[name] = (float(x), float(y), float(radius), visible == "1")
    return points


@lru_cache(maxsize=8)
def read(path: Path) -> dict[str, tuple[float, float, float, bool]]:
    for keyword, value in png_texts(path):
        if keyword == "Note":
            return loads(value)
    return {}


def png_texts(path: Path):
    """The tEXt fields of a PNG, without decoding the picture."""
    with open(path, "rb") as file:
        if file.read(8) != b"\x89PNG\r\n\x1a\n":
            return
        while len(header := file.read(8)) == 8:
            length, kind = struct.unpack(">I4s", header)
            if kind == b"tEXt":
                keyword, _, value = file.read(length).partition(b"\0")
                yield keyword.decode("latin-1"), value.decode("latin-1")
                file.seek(4, 1)
            else:
                file.seek(length + 4, 1)
