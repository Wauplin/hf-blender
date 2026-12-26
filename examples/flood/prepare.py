"""Open data -> city.npz, everything in metres from (X0, Y0) in Lambert-93, heights in NGF-IGN69. Runs on a laptop CPU in about a minute.

Ground, roofs: IGN LiDAR HD (0.5 m grids). Outlines: IGN BD TOPO. Trees: Ville de Paris. See README.md for the addresses and the terms."""

import json
import sys
import warnings

import numpy as np
import shapely
from affine import Affine
from pyproj import Transformer
from rasterio.features import rasterize
from scipy import ndimage as nd
from scipy.spatial import Delaunay
from shapely.geometry import shape

warnings.filterwarnings("ignore")
src, out = sys.argv[1], sys.argv[2]
X0, Y0, W, H = 652900, 6860200, 1500, 1300
ZERO = 25.92  # zero of the Austerlitz gauge, NGF-IGN69 (Ville de Paris)
LEVELS = {"6.10": 6.10, "8.12": 8.12, "8.62": 8.62, "9.10": 9.10}
T = Transformer.from_crs(4326, 2154, always_xy=True).transform
g = np.fromfile(f"{src}/mnt.bil", "<f4").reshape(H * 2, W * 2)
s = np.fromfile(f"{src}/mns.bil", "<f4").reshape(H * 2, W * 2)
tr = Affine(0.5, 0, 0, 0, -0.5, H)


def at(a, x, y):  # bilinear
    return nd.map_coordinates(a, [(H - np.asarray(y)) * 2 - 0.5, np.asarray(x) * 2 - 0.5], order=1, mode="nearest")


feats = json.load(open(f"{src}/bat.json"))["features"]
polys = []
for f in feats:
    if f["properties"]["construction_legere"]:
        continue
    for p in shapely.force_2d(shape(f["geometry"])).geoms:
        p = shapely.affinity.translate(p, -X0, -Y0).buffer(0)
        p = p.intersection(shapely.box(2, 2, W - 2, H - 2))
        for q in getattr(p, "geoms", [p]):
            if q.geom_type == "Polygon" and q.area > 12:
                polys.append(q)
B = rasterize([(p, 1) for p in polys], g.shape, transform=tr, fill=0).astype(bool)
river = nd.binary_opening(g < 27.6, iterations=8)
V, F, R = [], [], []
n = 0  # buildings: vertices, triangles, is-roof
sm = nd.median_filter(s, 5)
for p in polys:
    p = p.simplify(0.15)
    ring = shapely.segmentize(p, 1.5)
    inner = p.buffer(-1.2)
    rings = [np.array(r.coords)[:-1] for r in [ring.exterior, *ring.interiors]]
    b = np.concatenate(rings)
    x0, y0, x1, y1 = p.bounds
    step = 1.0 if p.area < 4000 else 2.0
    gx, gy = np.meshgrid(np.arange(x0 + 0.5, x1, step), np.arange(y0 + 0.5, y1, step))
    k = shapely.contains_xy(inner, gx.ravel(), gy.ravel())
    i = np.c_[gx.ravel()[k], gy.ravel()[k]]
    base = float(np.min(at(g, b[:, 0], b[:, 1]))) - 1.0
    pts = np.concatenate([b, i])
    roof = np.empty(len(pts))
    if len(i):
        roof[len(b) :] = at(sm, i[:, 0], i[:, 1])
    near = []  # eaves: the roof just inside the wall, the LiDAR blurs the edge itself
    ins = p.buffer(-1.5)
    for q in b:
        e = shapely.get_coordinates(shapely.shortest_line(shapely.Point(q), ins))[-1] if not ins.is_empty else q
        near.append(e)
    near = np.array(near)
    eaves = at(sm, near[:, 0], near[:, 1])
    q0 = 0
    for r in rings:
        eaves[q0 : q0 + len(r)] = nd.median_filter(eaves[q0 : q0 + len(r)], min(9, len(r)), mode="wrap")
        q0 += len(r)
    roof[: len(b)] = eaves
    q0 = 0
    if np.median(roof) - base < 3.2:
        continue  # platforms, basements
    try:
        t = Delaunay(pts).simplices
    except Exception:
        continue
    c = pts[t].mean(1)
    t = t[shapely.contains_xy(p, c[:, 0], c[:, 1])]
    a = pts[t]
    d, e = a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]
    flip = d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0] < 0
    t[flip] = t[flip][:, ::-1]
    V.append(np.c_[pts, roof])
    F.append(t + n)
    R.append(np.ones(len(t), bool))
    n += len(pts)
    for r in rings:
        m = len(r)
        top = eaves[q0 : q0 + m]
        q0 += m
        V.append(np.r_[np.c_[r, np.full(m, base)], np.c_[r, top]])
        j = np.arange(m)
        k = (j + 1) % m
        w = np.r_[np.c_[j, k, k + m], np.c_[j, k + m, j + m]]
        F.append(w + n)
        R.append(np.zeros(len(w), bool))
        n += 2 * m
print("buildings", len(polys), "vertices", n)
data = dict(
    origin=[X0, Y0],
    ground=g[::2, ::2].astype("f4"),
    river=river[::2, ::2],
    built=B[::2, ::2],
    bv=np.concatenate(V).astype("f4"),
    bf=np.concatenate(F).astype("i4"),
    roof=np.concatenate(R),
)
for name, level in LEVELS.items():
    z = ZERO + level
    lab = nd.label(g < z)[0]
    ids = np.unique(lab[river])
    wet = np.isin(lab, ids[ids > 0])
    data["wet_" + name] = wet[::2, ::2]
    data["z_" + name] = z
    print(
        name,
        "level",
        round(z, 2),
        "m NGF, wet outside the river and the buildings:",
        round((wet & ~river & ~B).sum() / 4e4, 1),
        "ha",
    )
tr_ = json.load(open(f"{src}/trees.json"))
xy = np.array([T(t["geo_point_2d"]["lon"], t["geo_point_2d"]["lat"]) for t in tr_]) - [X0, Y0]
h = np.array([t["hauteurenm"] or 0 for t in tr_], float)
k = (xy > 3).all(1) & (xy[:, 0] < W - 3) & (xy[:, 1] < H - 3) & (h >= 3) & (h < 35)
data["trees"] = np.c_[xy[k], at(g, xy[k, 0], xy[k, 1]), h[k]].astype("f4")
print("trees", k.sum())
marks = []
for m in json.load(open(f"{src}/marks.json")):
    if m["water"] is None:
        continue
    x, y = T(m["lon"], m["lat"])
    x -= X0
    y -= Y0
    if 5 < x < W - 5 and 5 < y < H - 5:
        marks.append(
            dict(
                id=m["id"],
                name=m["name"],
                x=x,
                y=y,
                water=m["water"],
                ground=m["ref_alt"] if (m["above"] or 0) > 0 else None,
                above=m["above"],
                method=m["method"],
                lidar=float(np.median(g[int((H - y) * 2) - 3 : int((H - y) * 2) + 4, int(x * 2) - 3 : int(x * 2) + 4])),
            )
        )
data["marks"] = json.dumps(marks, ensure_ascii=False)
np.savez_compressed(out, **data)
