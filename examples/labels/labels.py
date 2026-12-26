"""Flat colour pictures -> boxes, and the check: the same corners computed a second time, without Blender, from the CAD file and the pose."""

import json
import sys

import numpy as np
from PIL import Image


def boxes(mask):
    """{slot: (x0, y0, x1, y1, pixels)} of what is visible. A colour is the number of a part, 0 is everything else."""
    out = {}
    for v in np.unique(mask):
        if v == 0:
            continue
        y, x = np.nonzero(mask == v)
        out[int(v) - 1] = (int(x.min()), int(y.min()), int(x.max()) + 1, int(y.max()) + 1, len(x))
    return out


def project(points, world, camera, focal, size):
    """A pinhole in ten lines: metres in, pixels out. Blender looks along -Z with Y up."""
    p = np.c_[points, np.ones(len(points))] @ (np.linalg.inv(camera) @ world).T
    return np.c_[size[0] / 2 + focal * p[:, 0] / -p[:, 2], size[1] / 2 - focal * p[:, 1] / -p[:, 2]], -p[:, 2]


def main(folder, layouts, cad, frames=None):
    import glob
    import os

    import trimesh
    from scipy.spatial import ConvexHull

    d = dict(np.load(layouts))
    slots, size = d["slots"], tuple(d["size"])
    verts = {}
    err, rows = [], 0
    for f in sorted(glob.glob(folder + "/*.png")):
        n = int(os.path.basename(f)[:-4]) - 1
        m = np.array(Image.open(f).convert("RGB"))
        assert (m[..., 0] == m[..., 1]).all() and m.max() <= len(slots), "a colour that is no part"
        b = boxes(m[..., 0])
        full = {}
        for j, (i, _) in enumerate(slots):
            if d["objects"][n, j, 2, 3] < -100:
                continue
            if i not in verts:
                v = trimesh.load(f"{cad}/obj_{i:06d}.ply", process=False).vertices * 0.01
                verts[i] = v[ConvexHull(v).vertices]  # the outermost points decide the box
            uv, z = project(verts[i], d["objects"][n, j], d["camera"][n], float(d["focal"]), size)
            full[j] = (*uv.min(0), *uv.max(0))
        for j, x in full.items():  # only parts that nothing hides: fully inside, and no other box over them
            if x[0] < 1 or x[1] < 1 or x[2] > size[0] - 1 or x[3] > size[1] - 1:
                continue
            if any(k != j and x[0] < y[2] and y[0] < x[2] and x[1] < y[3] and y[1] < x[3] for k, y in full.items()):
                continue
            if j not in b:
                err.append([np.inf] * 4 + [n + 1, j])
                continue
            err.append([*(np.array(b[j][:4]) - x), n + 1, j])
        rows += len(b)
    e = np.array(err)
    a = np.abs(e[:, :4]).max(1)
    out = np.maximum(-e[:, :2], e[:, 2:4]).max(1)
    out = out[np.isfinite(a)]  # hidden by clutter: the box shrinks; it can never grow
    print(
        json.dumps(
            dict(
                pictures=len(glob.glob(folder + "/*.png")),
                boxes=rows,
                checked=len(a),
                median_px=round(float(np.median(a)), 2),
                p95_px=round(float(np.percentile(a, 95)), 2),
                within_1px=round(float((a <= 1).mean()), 3),
                smaller_by_over_2px=int((a > 2).sum()),
                largest_growth_px=round(float(out.max()), 2),
            )
        )
    )
    print(
        "worst", [(int(r[4]), int(r[5]), round(float(x), 1)) for r, x in sorted(zip(err, a), key=lambda t: -t[1])[:8]]
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
