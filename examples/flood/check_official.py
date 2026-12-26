"""Our flat water against the State's own depth zones (VIGINOND, 2016, a hydraulic study): python check_official.py DATA_FOLDER map.jpg"""

import json
import sys
import warnings

import numpy as np
import shapely
from affine import Affine
from PIL import Image, ImageDraw
from pyproj import Transformer
from rasterio.features import rasterize
from scipy import ndimage as nd
from shapely.geometry import shape

warnings.filterwarnings("ignore")
src, out = sys.argv[1:3]
X0, Y0, W, H = 652900, 6860200, 1500, 1300
T = Transformer.from_crs(4326, 2154, always_xy=True).transform
g = np.fromfile(f"{src}/mnt.bil", "<f4").reshape(H * 2, W * 2)
tr = Affine(0.5, 0, X0, 0, -0.5, Y0 + H)
c = np.load(f"{src}/city.npz")
built = np.kron(c["built"], np.ones((2, 2), bool))
river = nd.binary_opening(g < 27.6, iterations=8)
zones = json.load(open(f"{src}/aus_zich.json"))["features"]
tiles = []
RGB = np.array([[232, 228, 219], [214, 238, 244], [165, 211, 228], [95, 168, 203], [47, 127, 176], [21, 90, 138]], "u1")


def burn(f):
    p = shape(f["geometry"])
    p = shapely.transform(p, lambda a: np.c_[T(a[:, 0], a[:, 1])])
    return rasterize([(p, 1)], g.shape, transform=tr, fill=0).astype(bool)


for mm in (7190, 7580, 8120, 8430, 9100):
    official = np.zeros(g.shape, int)
    unsure = np.zeros(g.shape, bool)
    for f in zones:
        p = f["properties"]
        if p["hauteurstation"] != mm:
            continue
        if p["cdtypezone"] == 1:
            official[burn(f)] = {0: 1, 500: 2, 1000: 3, 1500: 4, 2000: 5}[p["hauteurmin"]]
        if p["cdtypezone"] == 4:
            unsure |= burn(f)
    z = 25.92 + mm / 1000
    lab = nd.label(g < z)[0]
    ids = np.unique(lab[river])
    wet = np.isin(lab, ids[ids > 0])
    ours = np.where(wet, np.digitize(z - g, [0, 0.5, 1, 1.5, 2]), 0)
    land = (
        ~river & ~built & ~unsure & (g > 31.5)
    )  # streets, gardens: neither the river, its lower quays, nor what the State calls uncertain
    a, b = (ours > 0) & land, (official > 0) & land
    both = a & b
    print(
        mm / 1000,
        "m: ours",
        round(a.sum() / 4e4, 1),
        "ha, State",
        round(b.sum() / 4e4, 1),
        "ha, in common",
        round(both.sum() / 4e4, 1),
        "| of the State's flooded ground we also flood",
        round(100 * both.sum() / max(1, b.sum())),
        "% | of ours the State keeps dry",
        round(100 * (a & ~b).sum() / max(1, a.sum())),
        "% | same depth class",
        round(100 * (ours == official)[both].mean()) if both.any() else "-",
        "% within one",
        round(100 * (abs(ours - official) <= 1)[both].mean()) if both.any() else "-",
        "%",
    )
    if mm in (7580, 8120, 9100):
        for k in (ours, official):
            im = RGB[k]
            im[built] = (150, 146, 138)
            im[river] = (52, 78, 112)
            im[unsure & ~river] = im[unsure & ~river] // 2 + np.array([110, 90, 40], "u1")
            tiles.append(Image.fromarray(im[::3, ::3]))
s = Image.new("RGB", (3000, 1820), "white")
d = ImageDraw.Draw(s)
for k, t in enumerate(tiles):
    x, y = (k // 2) * 1000, (k % 2) * 910
    s.paste(t, (x, y + 40))
    d.text(
        (x + 10, y + 8),
        f"{('7.58', '8.12', '9.10')[k // 2]} m at Austerlitz: "
        + ("this scene, flat water" if k % 2 == 0 else "the State's zones (brown: uncertain)"),
        fill="black",
        font_size=24,
    )
s.save(out, quality=85)
