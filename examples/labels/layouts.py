"""Where each part lies in each picture: layouts.json. CAD in millimetres in, decimetres out. Runs on a CPU in a minute.

python layouts.py CAD_FOLDER layouts.npz 2000"""

import sys

import numpy as np
import trimesh
from trimesh.poses import compute_stable_poses

cad, out, N = sys.argv[1], sys.argv[2], int(sys.argv[3])
TARGETS = [5, 8, 9, 10, 11, 12]
OTHERS = [i for i in range(1, 31) if i not in TARGETS]
COPIES = {**{i: 4 for i in TARGETS}, **{i: 1 for i in OTHERS}}
rng = np.random.default_rng(1225)
slots = [(i, k) for i, n in COPIES.items() for k in range(n)]
at = {s: j for j, s in enumerate(slots)}
poses = {}
for i in COPIES:
    m = trimesh.load(f"{cad}/obj_{i:06d}.ply", process=False)
    m.apply_scale(0.01)
    h = trimesh.convex.convex_hull(m)
    t, p = compute_stable_poses(h, center_mass=h.center_mass, sigma=0, threshold=0.02)
    k = np.argsort(-p)[:5]
    poses[i] = [(t[j], float(p[j]) ** 0.5, trimesh.transform_points(h.vertices, t[j])) for j in k]


def Z(a):
    return np.array([[np.cos(a), -np.sin(a), 0, 0], [np.sin(a), np.cos(a), 0, 0], [0, 0, 1, 0], [0, 0, 0, 1.0]])


M = np.tile(np.eye(4), (N, len(slots), 1, 1))
M[:, :, 2, 3] = -300  # -300: under the table, out of the picture


def pick(i):
    p = np.array([q[1] for q in poses[i]])
    return poses[i][rng.choice(len(p), p=p / p.sum())]


def random_turn():
    return trimesh.transformations.random_rotation_matrix(rng.random(3))


for f in range(N):
    used, discs = {i: 0 for i in COPIES}, []

    def put(i, T, xy, f=f, used=used):
        if used[i] >= COPIES[i]:
            return
        G = T.copy()
        G[:2, 3] += xy
        M[f, at[(i, used[i])]] = G
        used[i] += 1

    spread = rng.uniform(0.9, 2.2)
    for _ in range(rng.integers(2, 8)):
        i = int(rng.choice(TARGETS)) if rng.random() < 0.68 else int(rng.choice(OTHERS))
        T, _, _ = pick(i)
        if rng.random() < 0.12:  # thrown on something: any side up
            T = random_turn()
        m = Z(rng.uniform(0, 2 * np.pi))
        T = m @ T
        pts = trimesh.transform_points(poses[i][0][2], T @ np.linalg.inv(poses[i][0][0]))
        T[2, 3] -= pts[:, 2].min()
        T[2, 3] += rng.uniform(0, 0.5) if rng.random() < 0.1 else 0
        lo, hi = pts[:, :2].min(0), pts[:, :2].max(0)
        T[:2, 3] -= (lo + hi) / 2
        r = np.linalg.norm(hi - lo) / 2
        rows = (
            (rng.integers(1, 3), rng.integers(2, 4)) if i in TARGETS and rng.random() < 0.25 else (1, 1)
        )  # side by side, touching
        if rows != (1, 1):
            a = np.linalg.inv(m)
            q = trimesh.transform_points(pts, a)
            size = q[:, :2].max(0) - q[:, :2].min(0) + rng.uniform(0, 0.06)
            r *= max(rows)
        for _ in range(40):
            xy = rng.uniform(-spread, spread, 2)
            if all(np.linalg.norm(xy - d[0]) > 0.86 * (r + d[1]) for d in discs):
                break
        else:
            continue
        discs.append((xy, r))
        for u in range(rows[0]):
            for v in range(rows[1]):
                off = (
                    (m[:2, :2] @ ((np.array([u, v]) - (np.array(rows) - 1) / 2) * size))
                    if rows != (1, 1)
                    else np.zeros(2)
                )
                put(i, T, xy + off)
el = np.radians(rng.uniform(10, 80, N))
az = rng.uniform(0, 2 * np.pi, N)
d = rng.uniform(6.2, 10, N)
aim = np.c_[rng.uniform(-0.5, 0.5, (N, 2)), rng.uniform(0, 0.5, N)]
eye = aim + d[:, None] * np.c_[np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)]
fwd = aim - eye
fwd /= np.linalg.norm(fwd, axis=1, keepdims=True)
right = np.cross(fwd, [0, 0, 1])
right /= np.linalg.norm(right, axis=1, keepdims=True)
up = np.cross(right, fwd)
roll = rng.normal(0, 0.12, N)[:, None]
right, up = right * np.cos(roll) + up * np.sin(roll), up * np.cos(roll) - right * np.sin(roll)
C = np.tile(np.eye(4), (N, 1, 1))
C[:, :3, 0], C[:, :3, 1], C[:, :3, 2], C[:, :3, 3] = right, up, -fwd, eye
np.savez_compressed(
    out, slots=np.array(slots), targets=TARGETS, objects=M.astype("f8"), camera=C, focal=1075.65, size=[720, 540]
)
print(
    N,
    "pictures,",
    round((M[:, :, 2, 3] > -100).sum() / N, 1),
    "parts each; targets",
    {i: int((M[:, [at[s] for s in slots if s[0] == i], 2, 3] > -100).sum()) for i in TARGETS},
)
