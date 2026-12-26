"""The shadows that Blender computes, against the shadows on an aerial photo of the same day. Writes assets/data/check.json and the two layers of shots/check.py.

    python tools/against_photo.py ortho.jpg shadows.png

ortho.jpg: IGN BD ORTHO, 600 x 600 m around the centre, 0.2 m per pixel. shadows.png: the map of the same place (350 x 350 m, black = shade), rendered for
27 August 2024 at 15:05. The day is IGN's. The hour is not published: it is the one that fits best.
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

ASSETS = Path(__file__).parents[1] / "assets"
UP, AZIMUTH = 48.02, 207.51  # the sun at 15:05, as shots/sun_position.py gives it
photo, render = Image.open(sys.argv[1]).convert("RGB"), Image.open(sys.argv[2]).convert("L")
K, N = 4, 1400  # pixels per metre, side: the grid of the comparison
rgb = np.asarray(photo.resize((2400, 2400), Image.LANCZOS).crop((500, 500, 1900, 1900))).astype(float)
dark = nd.gaussian_filter(rgb.mean(2), 1.5) < 95
shade = np.asarray(render.resize((N, N))) < 128
data = json.loads((ASSETS / "data/square.json").read_text())


def drawn(paint):
    mask = Image.new("L", (N, N), 0)
    paint(ImageDraw.Draw(mask))
    return np.array(mask) > 0


def pixels(ring):
    return [((x + 175) * K, (175 - y) * K) for x, y in ring]


def buildings(draw):
    for rings in data["polys"]:
        draw.polygon(pixels(rings[0]), fill=1)
        for hole in rings[1:]:
            draw.polygon(pixels(hole), fill=0)


def crowns(draw):
    turn = math.radians(AZIMUTH + 0.4617)
    for x, y, height, _ in data["trees"]:
        for step in np.linspace(0, 1, 12):  # the crown, and along its shadow
            far = step * height / math.tan(math.radians(UP))
            (u, v), r = pixels([(x - math.sin(turn) * far, y - math.cos(turn) * far)])[0], (max(1.2, 0.34 * height) + 1.2) * K
            draw.ellipse((u - r, v - r, u + r, v + r), fill=1)


def monument(draw):
    """The pedestal and the statue (radius, top: shots/place.py), and their whole shadow. The height was read from this very shadow on this photo."""
    turn = math.radians(AZIMUTH + 0.4617)
    for radius, top in ((10.2, 0.4), (6.6, 1.3), (5.2, 4.6), (3.4, 7.6), (2.6, 14.3), (1.5, 24.0)):
        for step in np.linspace(0, 1, 40):
            far = step * top / math.tan(math.radians(UP))
            (u, v), r = pixels([(10.5 - math.sin(turn) * far, 14.0 - math.cos(turn) * far)])[0], (radius + 1.5) * K
            draw.ellipse((u - r, v - r, u + r, v + r), fill=1)


def agree(where):
    return float((dark == shade)[where].mean()), float((~dark)[where].mean()), float(where.sum()) / K / K


roofs, trees, statue = nd.binary_dilation(drawn(buildings), iterations=4), drawn(crowns), drawn(monument)
open_ground = ~roofs & ~trees & ~statue
for name, where in (("counted", open_ground), ("with the monument", ~roofs & ~trees), ("with trees and monument", ~roofs), ("only the monument", ~roofs & ~trees & statue), ("only trees and their shadows", trees & ~roofs & ~statue)):
    print(f"{name}: %.4f, all sun %.4f, %.0f m2" % agree(where))
for limit in (80, 90, 100, 110):
    print(f"photo in the shade below {limit}: {float(((nd.gaussian_filter(rgb.mean(2), 1.5) < limit) == shade)[open_ground].mean()):.4f}")
same, nothing, size = agree(open_ground)  # `nothing`: what a map without any shadow would score. The first number means little without it
result = {"same answer, share": round(same, 4), "a map without shadows, share": round(nothing, 4), "open ground, m2": round(size), "photo": "IGN BD ORTHO, 27 August 2024", "hour": "15:05, fitted",
          "not counted": "roofs, trees with their shadows, the monument with its shadow"}  # fmt: skip
print(result)
(ASSETS / "data/check.json").write_text(json.dumps(result, indent=1) + "\n")

photo.crop((625, 625, 2375, 2375)).save(ASSETS / "photo.jpg", quality=95)
big = np.asarray(render).astype(float)
soft = nd.gaussian_filter(big, 6)  # 0.6 m: the leaves of a crown become one outline
edge = np.abs(nd.gaussian_filter((soft < 128).astype(float), 1.0) - 0.5) < 0.40
line = nd.gaussian_filter(nd.binary_dilation(edge, iterations=1).astype(float), 0.8)
# no edge around the monument and its shadow: it was made after this photo, so it proves nothing
big_mask = np.asarray(Image.fromarray((~statue).astype("uint8") * 255).resize(big.shape[::-1], Image.BILINEAR)) / 255
line = line * nd.gaussian_filter(big_mask, 1.5)
Image.fromarray((line.clip(0, 1) * 255).astype("uint8")).save(ASSETS / "edges.png", optimize=True)
