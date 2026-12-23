"""Draws the flight as a wire animatic, without Blender: python tools/wire.py out.png [frames between pictures]"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parents[1] / "shots"))
import flight as fl
import sheet as sh

W, H = 480, 270
sheet = sh.Sheet()
LIGHT = np.array([0.4, -0.5, 0.8]) / np.linalg.norm([0.4, -0.5, 0.8])


def draw(shot, frame, f):
    image = Image.new("RGB", (W, H), (24, 28, 38))
    pen = ImageDraw.Draw(image)
    eye, m, lens = f.camera(frame)

    def project(p):
        q = (np.atleast_2d(p) - eye) @ m
        z = -q[:, 2]
        s = lens / 36 * W
        return np.stack([W / 2 + q[:, 0] / z * s, H / 2 - q[:, 1] / z * s], 1), z

    here = f.position(frame)
    base = np.floor(here / 2) * 2
    low = here[2] - 3 if shot not in ("desk", "home") else 0
    for i in range(-20, 21):
        for a, b in (((i * 2, -40), (i * 2, 40)), ((-40, i * 2), (40, i * 2))):
            line = np.array([[base[0] + x, base[1] + y, low] for x, y in np.linspace(a, b, 60)])
            xy, z = project(line)
            for k in range(59):
                if z[k] > 0.3 and z[k + 1] > 0.3:
                    pen.line([*xy[k], *xy[k + 1]], fill=(48, 56, 74))
    beat = f.beat(frame)
    state = sh.folding(beat)
    flex, twist = f.shape(frame)
    p = sheet.positions(**state, flex=flex, twist=twist) @ f.rotation(frame).T + here
    xy, z = project(p)
    for face in sorted(sheet.faces, key=lambda g: -z[g].mean()):
        q = p[face]
        n = np.cross(q[1] - q[0], q[2] - q[0])
        shade = abs(n @ LIGHT) / (np.linalg.norm(n) + 1e-9)
        pen.polygon([tuple(v) for v in xy[face]], fill=tuple(int(c * (0.45 + 0.55 * shade)) for c in (244, 238, 226)))
    pen.text((6, 4), f"{shot} b{beat:.1f} v{f._at(f.speed, frame):.0f}", fill=(255, 200, 120))
    return image


if __name__ == "__main__":
    step, tiles = int(sys.argv[2]) if len(sys.argv) > 2 else 12, []
    only = sys.argv[3].split(",") if len(sys.argv) > 3 else fl.ORDER
    for shot in only:
        f = fl.Flight(shot)
        tiles += [draw(shot, 101 + k, f) for k in range(0, fl.BEATS[shot] * 16, step)]
    columns = 6
    out = Image.new("RGB", (W * columns, H * (-(-len(tiles) // columns))))
    for i, tile in enumerate(tiles):
        out.paste(tile, (i % columns * W, i // columns * H))
    out.save(sys.argv[1])
