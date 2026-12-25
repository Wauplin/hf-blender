# /// script
# requires-python = "==3.12.*"
# dependencies = [
#   "torch==2.9.1", "torchvision==0.24.1", "transformers==4.57.6", "diffusers==0.36.0", "lightning", "python-box", "einops",
#   "omegaconf", "addict", "timm", "trimesh", "scipy", "numpy==2.2.6", "huggingface_hub<1", "hf_xet",
#   "flash-attn @ https://github.com/Dao-AILab/flash-attention/releases/download/v2.8.3/flash_attn-2.8.3+cu12torch2.9cxx11abiTRUE-cp312-cp312-linux_x86_64.whl",
# ]
# [[tool.uv.index]]
# url = "https://download.pytorch.org/whl/cu128"
# name = "torch"
# explicit = true
# [tool.uv.sources]
# torch = { index = "torch" }
# torchvision = { index = "torch" }
# ///
"""Skeleton and skin weights for any GLB, with SkinTokens (https://huggingface.co/VAST-AI/SkinTokens). One command, nothing to compile.

    hf jobs uv run --flavor l4x1 --timeout 20m -v hf://buckets/USER/BUCKET:/b rig.py --asset /b/robot.glb --out /b/robot

Writes, for each asset: `rigged.glb` (the input file, untouched but for a skeleton and weights: same textures and materials),
`rig.json` (joints, scores of every take, provenance) and `takes/seed-N.glb`. Several seeds are drawn, the best one is kept:
the model is a sampler, one take in several is unusable.

No Blender here: the GLB is read and written directly, so the job starts faster and nothing is lost in a round trip.
"""

import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

CODE = "273b691d35989d71cd17ff2895fdc735097b92d1"
WEIGHTS = "79736cad0fd84de384d5eede659b4ebd24effe33"
QWEN = "c1899de289a04d12100db370d81485cdf75e47ca"
CKPT = "experiments/articulation_xl_quantization_256_token_4/grpo_1400.ckpt"
VAE = "experiments/skin_vae_2_10_32768/last.ckpt"
TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
SIZES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Glb:
    """Just enough of glTF 2.0 to read the triangles of a file and to add a skin to it."""

    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[:4] != b"glTF":
            raise SystemExit(f"{path} is not a GLB file")
        size = struct.unpack_from("<I", data, 12)[0]
        self.json = json.loads(data[20 : 20 + size])
        start = 20 + size
        self.bin = bytearray(data[start + 8 : start + 8 + struct.unpack_from("<I", data, start)[0]]) if len(data) > start else bytearray()
        packed = {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_mesh_quantization"} & set(self.json.get("extensionsRequired", []))
        if packed:
            raise SystemExit(f"{path} uses {', '.join(packed)}: open it in Blender and export it again without compression")

    def read(self, index):
        accessor = self.json["accessors"][index]
        kind, width = np.dtype(TYPES[accessor["componentType"]]), SIZES[accessor["type"]]
        view = self.json["bufferViews"][accessor["bufferView"]]
        offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        stride = view.get("byteStride") or kind.itemsize * width
        rows = np.ndarray((accessor["count"], width), kind, self.bin, offset, (stride, kind.itemsize))
        values = np.array(rows)
        if accessor.get("normalized"):
            values = values.astype(np.float32) / np.iinfo(kind).max
        return values

    def add(self, values, kind, shape, target=None):
        values = np.ascontiguousarray(values, dtype=kind)
        self.bin += b"\0" * (-len(self.bin) % 4)
        view = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": values.nbytes}
        if target:
            view["target"] = target
        self.bin += values.tobytes()
        self.json.setdefault("bufferViews", []).append(view)
        code = next(c for c, t in TYPES.items() if np.dtype(t) == np.dtype(kind))
        accessor = {"bufferView": len(self.json["bufferViews"]) - 1, "componentType": code, "count": len(values), "type": shape}
        if kind == "<f4" and shape == "VEC3":
            accessor["min"], accessor["max"] = values.min(0).tolist(), values.max(0).tolist()
        self.json.setdefault("accessors", []).append(accessor)
        return len(self.json["accessors"]) - 1

    def drop_unused(self):
        """Forgets the arrays that nothing uses any more: the points before the skeleton, for example."""
        doc = self.json
        slots = [(p["attributes"], k) for m in doc["meshes"] for p in m["primitives"] for k in p["attributes"]]
        slots += [(p, "indices") for m in doc["meshes"] for p in m["primitives"] if "indices" in p] + [(s, "inverseBindMatrices") for s in doc.get("skins", [])]
        kept = sorted({box[k] for box, k in slots})
        for box, k in slots:
            box[k] = kept.index(box[k])
        doc["accessors"] = [doc["accessors"][i] for i in kept]
        slots = [(a, "bufferView") for a in doc["accessors"] if "bufferView" in a] + [(i, "bufferView") for i in doc.get("images", []) if "bufferView" in i]
        kept, out = sorted({box[k] for box, k in slots}), bytearray()
        for box, k in slots:
            box[k] = kept.index(box[k])
        doc["bufferViews"] = [doc["bufferViews"][i] for i in kept]
        for view in doc["bufferViews"]:
            out += b"\0" * (-len(out) % 4)
            start = view.get("byteOffset", 0)
            view["byteOffset"] = len(out)
            out += self.bin[start : start + view["byteLength"]]
        self.bin = out

    def save(self, path):
        self.bin += b"\0" * (-len(self.bin) % 4)
        self.json["buffers"] = [{"byteLength": len(self.bin)}]
        text = json.dumps(self.json, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        head = struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(self.bin))
        Path(path).write_bytes(head + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(self.bin), b"BIN\0") + self.bin)

    def parts(self):
        """Every triangle primitive of the scene with its place in the world: (node, primitive, points, faces)."""
        nodes, found = self.json.get("nodes", []), []

        def visit(index, parent):
            node = nodes[index]
            world = parent @ local_matrix(node)
            if "mesh" in node:
                for primitive in self.json["meshes"][node["mesh"]]["primitives"]:
                    if primitive.get("mode", 4) != 4:
                        continue
                    points = self.read(primitive["attributes"]["POSITION"]).astype(np.float64)
                    faces = self.read(primitive["indices"]).reshape(-1, 3) if "indices" in primitive else np.arange(len(points)).reshape(-1, 3)
                    found.append((index, primitive, points @ world[:3, :3].T + world[:3, 3], faces.astype(np.int64), world))
            for child in node.get("children", []):
                visit(child, world)

        for root in self.json["scenes"][self.json.get("scene", 0)]["nodes"]:
            visit(root, np.eye(4))
        return found


def local_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])  # fmt: skip
    matrix = np.eye(4)
    matrix[:3, :3] = turn * np.array(node.get("scale", (1, 1, 1)))
    matrix[:3, 3] = node.get("translation", (0, 0, 0))
    return matrix


def write_rigged(source, target, joints, parents, names, weights, extras):
    """The file `source` with a skeleton. `weights` is (points of all parts, joints)."""
    glb = Glb(source)
    doc = glb.json
    doc.pop("skins", None)
    doc.pop("animations", None)
    parts, first = glb.parts(), 0
    nodes = [{"name": "Rig", "children": [], "extras": extras}]  # the old hierarchy goes: the points are now in world space
    count = len(joints)
    for j in range(count):
        base = joints[parents[j]] if parents[j] >= 0 else np.zeros(3)
        nodes.append({"name": names[j], "translation": (joints[j] - base).tolist()})
        nodes[parents[j] + 1 if parents[j] >= 0 else 0].setdefault("children", []).append(j + 1)
    inverse = np.tile(np.eye(4, dtype=np.float32), (count, 1, 1))
    inverse[:, 3, :3] = -joints  # column-major
    doc["skins"] = [{"joints": list(range(1, count + 1)), "skeleton": 0, "inverseBindMatrices": glb.add(inverse.reshape(-1, 16), "<f4", "MAT4")}]
    primitives = []
    for _, primitive, points, _, world in parts:
        w = weights[first : first + len(points)]
        first += len(points)
        top = np.argsort(-w, axis=1)[:, :8]  # eight bones per point: with four, soft weights are cut and the skin tears again
        if top.shape[1] < 8:
            top = np.pad(top, ((0, 0), (0, 8 - top.shape[1])))
        share = np.take_along_axis(w, top, 1)
        share[:, min(count, 8) :] = 0
        share[share < 0.004] = 0
        share /= np.maximum(share.sum(1, keepdims=True), 1e-9)
        top[share == 0] = 0
        attributes = dict(primitive["attributes"])
        attributes["POSITION"] = glb.add(points, "<f4", "VEC3", 34962)
        for name in ("NORMAL",):
            if name in attributes:
                normals = glb.read(attributes[name]) @ np.linalg.inv(world[:3, :3])
                normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-9)
                attributes[name] = glb.add(normals, "<f4", "VEC3", 34962)
        attributes.pop("TANGENT", None)
        for k in range(2):
            attributes[f"JOINTS_{k}"] = glb.add(top[:, 4 * k : 4 * k + 4], "<u2" if count > 255 else "u1", "VEC4", 34962)
            attributes[f"WEIGHTS_{k}"] = glb.add(share[:, 4 * k : 4 * k + 4], "<f4", "VEC4", 34962)
        primitives.append({**{k: v for k, v in primitive.items() if k != "targets"}, "attributes": attributes})
    doc["meshes"] = [{"name": "Body", "primitives": primitives}]
    nodes.append({"name": "Body", "mesh": 0, "skin": 0})
    doc["nodes"] = nodes
    doc["scenes"], doc["scene"] = [{"nodes": [0, len(nodes) - 1]}], 0
    glb.drop_unused()
    glb.save(target)


def weld(points, size):
    """Points that share a place (UV seams split them) get one number."""
    _, index = np.unique(np.round(points / (size * 1e-5)).astype(np.int64), axis=0, return_inverse=True)
    return index.reshape(-1)


def spread_weights(points, normals, samples, sample_normals, skin, near=12):
    """Weights of the sampled points -> weights of the vertices. A sample that looks the other way counts little: this keeps the
    left leg from pulling the right one where they nearly touch."""
    from scipy.spatial import cKDTree

    distance, index = cKDTree(samples).query(points, k=near, workers=-1)
    facing = np.einsum("nkd,nd->nk", sample_normals[index], normals)
    share = np.clip(facing, 0.02, 1) ** 2 / (distance + 1e-3) ** 2
    share /= share.sum(1, keepdims=True)
    weights = np.einsum("nk,nkj->nj", share, skin[index])
    return weights / np.maximum(weights.sum(1, keepdims=True), 1e-9)


def relax_weights(weights, points, faces, radius=0.04):
    """Lets the weights flow along the surface over `radius` of the size of the model: half as much tearing, for free."""
    import scipy.sparse as sparse

    edges = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    length = np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1).mean() / np.ptp(points, axis=0).max()
    count = len(points)
    near = sparse.coo_matrix((np.ones(2 * len(edges)), (np.r_[edges[:, 0], edges[:, 1]], np.r_[edges[:, 1], edges[:, 0]])), (count, count)).tocsr()
    near.data[:] = 1
    near = sparse.diags(1 / np.maximum(np.asarray(near.sum(1)).ravel(), 1)) @ near
    for _ in range(min(60, int(2 * (radius / max(length, 1e-6)) ** 2))):
        weights = 0.5 * weights + 0.5 * (near @ weights)
    return weights


def welded_mesh(points, faces):
    """One number per place (UV seams split the points): (number of each point, places, faces without the empty ones)."""
    same = weld(points, np.ptp(points, axis=0).max())
    single = np.zeros((same.max() + 1, 3))
    single[same] = points
    faces = same[faces]
    return same, single, faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]


def tearing(points, faces, joints, parents, weights, poses=12, angle=0.5):
    """How much the skin stretches when every joint turns by about 30 degrees: share of the edges that more than double,
    and the 99.9th percentile of the stretch. Below 0.002 and 2.0, most rigs look right."""
    rng = np.random.default_rng(0)
    edges = np.unique(np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1), axis=0)
    if len(edges) > 200_000:
        edges = edges[rng.choice(len(edges), 200_000, replace=False)]
    used, edges = np.unique(edges, return_inverse=True)
    edges = edges.reshape(-1, 2)
    rest, skin = points[used], weights[used]
    size = np.ptp(points, axis=0).max()
    length = np.linalg.norm(rest[edges[:, 0]] - rest[edges[:, 1]], axis=1)
    keep = length > size * 1e-4
    broken, worst = [], []
    for _ in range(poses):
        world = np.zeros((len(joints), 4, 4))
        for j in range(len(joints)):  # parents come first
            axis = rng.normal(size=3)
            axis *= angle / np.linalg.norm(axis)
            local = np.eye(4)
            local[:3, :3] = rotation(axis)
            local[:3, 3] = joints[j] - (joints[parents[j]] if parents[j] >= 0 else 0)
            world[j] = world[parents[j]] @ local if parents[j] >= 0 else local
        bind = world.copy()
        bind[:, :3, 3] -= np.einsum("jab,jb->ja", world[:, :3, :3], joints)
        moved = np.einsum("nj,jab,nb->na", skin, bind[:, :3, :3], rest, optimize=True) + skin @ bind[:, :3, 3]
        stretch = np.linalg.norm(moved[edges[:, 0]] - moved[edges[:, 1]], axis=1)[keep] / length[keep]
        broken.append((stretch > 2).mean())
        worst.append(np.percentile(stretch, 99.9))
    return float(np.mean(broken)), float(np.mean(worst))


def rotation(vector):
    angle = np.linalg.norm(vector)
    if angle < 1e-9:
        return np.eye(3)
    x, y, z = vector / angle
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


# ---------------------------------------------------------------- names: which joint is a knee, which one a wrist


def label(joints, parents, points, weights, front=None):
    """Names for the joints of any skeleton (glTF axes, Y up), from their places and from the skin that follows each of them.

    Returns (names, kind, front, notes): `kind` is biped, bird, quadruped, many-legged or legless; `front` is the direction the model
    looks at, in degrees around Y from +Z. The names are what `animate.py` and `asset_motion.py` go by: hips, spine_1.., neck_1, head,
    upper_arm_L, forearm_L, hand_L, thigh_R, shin_R, foot_R, toe_R (quadruped: thigh_FL, thigh_BL ...), tail_1.., finger_L_1_1..;
    a joint between two of them is, for example, forearm_L_b. What is not understood is called extra_N."""
    n, notes = len(joints), []
    floor, height = points[:, 1].min(), np.ptp(points[:, 1])
    size = np.ptp(points, axis=0).max()
    children = [[c for c in range(n) if parents[c] == j] for j in range(n)]
    leaves = [j for j in range(n) if not children[j]]
    owner = weights.argmax(1)

    def up(j):  # from the root down to j
        path = []
        while j >= 0:
            path.append(j)
            j = parents[j]
        return path[::-1]

    def common(many):
        paths, found = [up(j) for j in many], up(many[0])[0]
        for level in zip(*paths):
            if len(set(level)) == 1:
                found = level[0]
        return found

    side, angle = lateral(joints, points)
    ahead = np.cross(side, [0, 1.0, 0])
    middle = np.median(points @ side)
    if abs(np.median([joints[j] @ side for j in range(n)]) - middle) < 0.05 * size:
        middle = np.median([joints[j] @ side for j in range(n)])
    off = joints @ side - middle

    # feet: ends of the skeleton whose skin touches the floor
    low = np.full(n, np.inf)
    for j in range(n):
        mine = points[owner == j, 1]
        if len(mine) > 3:
            low[j] = np.percentile(mine, 2) - floor
    ground = [j for j in leaves if min(low[j], low[parents[j]] if parents[j] >= 0 else np.inf) < 0.06 * height and joints[j, 1] - floor < 0.3 * height]
    ground = [j for j in ground if abs(off[j]) > 0.02 * size]  # not a tail
    legs = []
    if len(ground) >= 2:
        hub = common(ground)
        limit = floor + 0.4 * (joints[hub, 1] - floor)
        groups = []
        for j in ground:
            for group in groups:
                if joints[common([j, *group]), 1] < limit and np.sign(off[j]) == np.sign(off[group[0]]):
                    group.append(j)
                    break
            else:
                groups.append([j])
        legs = [max(g, key=lambda j: np.linalg.norm(joints[j] - joints[common(g)])) for g in groups]
    if len(legs) % 2 or len({np.sign(off[j]) for j in legs}) == 1:
        notes.append(f"{len(legs)} feet found: expected as many on each side")
    kind = {0: "legless", 1: "legless", 2: "biped", 3: "quadruped", 4: "quadruped"}.get(len(legs), "many-legged")

    names, used = [None] * n, set()

    def give(j, name):
        if names[j] is None:
            names[j] = name if name not in used else next(f"{name}_{c}" for c in "bcdefghijkmnopqrstuvwxyz" if f"{name}_{c}" not in used)
            used.add(names[j])

    # which way is the front
    def leg_chain(leaf, top):
        path = up(leaf)
        path = path[path.index(top) + 1 :] if top in path else path
        far = max(abs(off[j]) for j in path)
        while len(path) > 3 and abs(off[path[0]]) < 0.35 * far:
            path = path[1:]
        return path

    def ankle_of(chain):
        """Index of the ankle: the last joint, unless the last ones run along the foot."""
        i = len(chain) - 1
        while i > 1:
            step = joints[chain[i]] - joints[chain[i - 1]]
            if np.hypot(step[0], step[2]) > 0.8 * abs(step[1]) or joints[chain[i - 1], 1] - floor < 0.09 * height:
                i -= 1
            else:
                break
        return i

    votes = 0.0
    if legs:
        top = common(legs)
        for leaf in legs:
            chain = leg_chain(leaf, top)
            a = joints[chain[ankle_of(chain)]]
            foot = points[(points[:, 1] < floor + 0.05 * height) & (np.linalg.norm(points - joints[leaf], axis=1) < 0.25 * height)]
            votes += (joints[leaf] - a) @ ahead + ((foot.mean(0) - a) @ ahead if len(foot) else 0)
        votes /= len(legs) * size
        if kind == "biped":
            chains = [leg_chain(leaf, top) for leaf in legs]
            if np.ptp(points @ side) > 1.1 * height and max(len(c) for c in chains) < 3:
                kind = "bird"  # wider than high, on legs without knees
            high = max((j for j in leaves if j not in ground and abs(off[j]) < 0.08 * size), key=lambda j: joints[j, 1], default=None)
            if high is not None and abs((joints[high] - joints[top]) @ ahead) > 0.1 * size:
                votes = (joints[high] - joints[top]) @ ahead / size  # bent forward: the head tells better than the toes
        long = np.ptp(points @ ahead) / height
        if kind == "biped" and long > 1.2 and max(len(leg_chain(leaf, top)) for leaf in legs) < 3:
            kind, legs = "legless", []  # a fish that lies on its fins
        elif kind == "biped" and long > 1.2:
            notes.append("two legs on a body longer than high: were the others missed?")
    if kind in ("quadruped", "many-legged"):
        feet = np.sort([joints[j] @ ahead for j in legs])
        ends = []
        for sign, line_of_feet in ((1, feet[-2:].mean()), (-1, feet[:2].mean())):  # the head is high and wide, a raised tail is high and thin
            beyond = points[(points @ ahead - line_of_feet) * sign > 0]
            beyond = beyond[beyond[:, 1] > np.median(beyond[:, 1])] if len(beyond) > 20 else beyond
            wide = np.ptp(np.percentile(beyond @ side, [5, 95])) if len(beyond) > 20 else 0
            ends.append(wide * (np.percentile(beyond[:, 1], 95) - floor) if len(beyond) > 20 else 0)
        votes = 0.5 * (ends[0] - ends[1]) / max(sum(ends), 1e-9)
    elif kind == "legless":
        along = points @ ahead
        votes = (points.mean(0) @ ahead - (along.min() + along.max()) / 2) / size  # the thick end
        if np.ptp(points @ side) > 1.3 * np.ptp(along):  # wings: the head is ahead of the lower end of the body
            kind, line = "bird", sorted((j for j in leaves if abs(off[j]) < 0.08 * size), key=lambda j: joints[j, 1])
            if len(line) > 1 and abs((joints[line[-1]] - joints[line[0]]) @ ahead) > 0.05 * size:
                votes = (joints[line[-1]] - joints[line[0]]) @ ahead / size
    if front is not None:
        ahead = np.array([np.sin(np.radians(front)), 0, np.cos(np.radians(front))])
        side = np.cross([0, 1.0, 0], ahead)
        off = joints @ side - np.median(points @ side)
    elif votes < 0:
        ahead, side, off = -ahead, side, off
        side, off = -side, -off
    if front is None and abs(votes) < 0.02:
        notes.append("the front is a guess: check it, and give --front if the model walks backwards")
    left = np.cross([0, 1.0, 0], ahead)
    if left @ side < 0:
        side, off = -side, -off
    degrees = round(float(np.degrees(np.arctan2(ahead[0], ahead[2]))), 1)

    def limb(chain, parts, end, s):
        """thigh, shin, foot and toe (or arm) on a chain of joints; `end` is the index of the ankle or wrist."""
        first, second, third, last = parts
        if end >= 2:
            long = np.cumsum([0] + [np.linalg.norm(joints[chain[i + 1]] - joints[chain[i]]) for i in range(end)])
            mid = min(range(1, end), key=lambda i: abs(long[i] - long[end] / 2))
        else:
            mid = end
        for i, j in enumerate(chain):
            part = first if i < mid else second if i < end else third if i == end else last
            give(j, f"{part}_{s}")
        if end < 2 and kind != "bird":
            notes.append(f"{first}_{s} has no joint in the middle")

    # legs
    top = common(legs) if legs else None
    order = sorted(legs, key=lambda j: joints[j] @ ahead)
    pairs = [order[i : i + 2] for i in range(0, len(order), 2)] if len(legs) > 2 else [order]
    if len(legs) == 4 and sorted(np.sign(off[j]) for j in pairs[0]) != [-1, 1]:  # one foot steps forward: pair them by side
        both = [sorted([j for j in legs if off[j] * s > 0], key=lambda j: joints[j] @ ahead) for s in (1, -1)]
        pairs = [list(p) for p in zip(*both)]
    codes = [""] if len(pairs) == 1 else ["B", "F"] if len(pairs) == 2 else [str(i + 1) for i in range(len(pairs))]
    hips = chest = None
    if legs:
        hips = common(pairs[0]) if len(pairs[0]) > 1 else top
        chest = common(pairs[-1]) if len(pairs) > 1 and len(pairs[-1]) > 1 else None
        for pair, code in zip(pairs, codes):
            root = common(pair) if len(pair) > 1 else top
            for leaf in pair:
                chain = leg_chain(leaf, root)
                limb(chain, ("thigh", "shin", "foot", "toe"), ankle_of(chain), code + ("L" if off[leaf] > 0 else "R"))
        give(hips, "hips")
    else:
        hips = 0 if len(children[0]) else 0

    taken = lambda j: names[j] is not None  # noqa: E731
    # the spine goes from the hips to the head: the end near the middle that is highest (biped), or the farthest ahead
    center = [j for j in leaves if not taken(j) and abs(off[j]) < 0.07 * size]
    bearing = {k for leaf in legs for k in up(leaf)} | set(up(hips))  # what carries a leg is no tail and no ear
    if kind == "biped":
        heads = sorted(center, key=lambda j: -joints[j, 1])
    else:
        wider = [j for j in leaves if not taken(j) and abs(off[j]) < 0.16 * size] if legs else center  # the head may be turned
        heads = sorted(wider, key=lambda j: -(joints[j] @ ahead + 0.5 * joints[j, 1] - abs(off[j])))
    if not heads:
        heads = sorted([j for j in leaves if not taken(j)], key=lambda j: -joints[j, 1])[:1]
    line = []
    if heads:
        path, base = up(heads[0]), up(hips)
        shared = [j for j in path if j in base]
        line = path[len(shared) :]
        if shared and shared[-1] != hips:  # the hips hang below the root: the spine starts by going up to it
            line = base[len(shared) : -1][::-1] + [shared[-1]] + line

    # arms (or wings): the longest chain on each side of the spine
    arms = {}
    for s in (1, -1):
        found = [j for j in leaves if not taken(j) and j not in line and off[j] * s > 0.07 * size]
        chains = {}
        for j in found:
            path = up(j)
            root = max([i for i, k in enumerate(path) if k in line or k == hips], default=-1)
            chains.setdefault((path[root] if root >= 0 else -1, path[root + 1]), []).append(path[root + 1 :])
        if chains:
            reach = {k: max(sum(np.linalg.norm(joints[a] - joints[b]) for a, b in zip(c, c[1:])) + np.linalg.norm(joints[c[0]] - joints[k[0]]) for c in v) for k, v in chains.items()}
            best = max(reach, key=reach.get)
            if reach[best] > 0.12 * size and best[0] != -1:
                arms[s] = (best[0], chains[best])
    if kind in ("quadruped", "many-legged"):
        for s, (_, many) in arms.items():
            if (joints[many[0][-1]] - joints[hips]) @ ahead < 0:
                continue  # a tail that hangs to one side
            for i, j in enumerate(k for k in max(many, key=lambda c: abs(off[c[-1]])) if k not in bearing):
                give(j, f"ear_{'L' if s > 0 else 'R'}_{i + 1}")
        arms = {}
    limbs = "wing" if kind in ("legless", "bird") else "arm"
    for s, (root, many) in arms.items():
        letter = "L" if s > 0 else "R"
        trunk = [level[0] for level in zip(*many) if len(set(level)) == 1]
        lone = len(many) == 1
        chain = many[0] if lone else trunk
        steps = [np.linalg.norm(joints[b] - joints[a]) for a, b in zip(chain, chain[1:])]
        begin = 1 if len(chain) >= 4 and abs(off[chain[0]]) < 0.6 * abs(off[chain[1]]) else 0
        end = len(chain) - 1
        if lone:
            while end - begin >= 3 and steps[end - 1] < 0.55 * max(steps[begin:]):
                end -= 1  # the last short bones are fingers
        if limbs == "wing":
            for i, j in enumerate(max(many, key=lambda c: abs(off[c[-1]]))):  # up to the tip
                give(j, f"wing_{letter}_{i + 1}")
            continue
        if begin:
            give(chain[0], f"clavicle_{letter}")
        limb(chain[begin:], ("upper_arm", "forearm", "hand", "hand_end"), end - begin, letter)
        for f, path in enumerate(sorted((p[len(trunk) :] for p in many if len(p) > len(trunk)), key=lambda p: joints[p[-1]] @ ahead)):
            for i, j in enumerate(path):
                give(j, f"finger_{letter}_{f + 1}_{i + 1}")

    if line:
        joint = [root for root, _ in arms.values() if root in line] or ([chest] if chest in line else [])
        cutoff = max((line.index(j) for j in joint), default=max(0, len(line) - 2 if len(line) > 1 else 0))
        above = line[cutoff + 1 :] or line[-1:]
        skin = {j: (owner == j).sum() for j in above}
        head = max(above, key=lambda j: (skin[j] * (1 + above.index(j)), above.index(j)))
        body = [j for j in line[: cutoff + 1] if j != head]
        for i, j in enumerate(body):
            give(j, f"spine_{i + 1}")
        for i, j in enumerate(above[: above.index(head)]):
            give(j, f"neck_{i + 1}")
        give(head, "head")
        for i, j in enumerate(above[above.index(head) + 1 :]):
            give(j, f"head_end_{i + 1}")
    if names[hips] is None:
        give(hips, "hips")
    # tail: what is left on the middle line and goes backwards
    if kind in ("quadruped", "many-legged"):  # a tail may hang to one side
        center = [j for j in leaves if not taken(j) and abs(off[j]) < 0.35 * size]
    back = [j for j in center if not taken(j) and (joints[j] - joints[hips]) @ ahead < -0.02 * size]
    if back:
        path = up(max(back, key=lambda j: -(joints[j] @ ahead)))
        for i, j in enumerate(j for j in path if not taken(j) and j != 0 and j not in bearing):
            give(j, f"tail_{i + 1}")
    if names[0] is None:
        give(0, "root")
    for j in range(n):
        if names[j] is None:
            give(j, "root" if j in up(hips) else "shoulder" if j in bearing else f"extra_{j}")
    if kind == "biped" and len(arms) < 2:
        notes.append(f"{len(arms)} arms found")
    if not heads:
        notes.append("no head found")
    return names, kind, degrees, notes


def lateral(joints, points):
    """The horizontal direction across which the model mirrors itself. Generated models are almost always square to an axis."""
    from scipy.spatial import cKDTree

    some = points[np.random.default_rng(0).choice(len(points), min(3000, len(points)), replace=False)]
    center = (points.min(0) + points.max(0)) / 2
    tree, bones, best = cKDTree(points), cKDTree(joints), None
    for angle in np.arange(0, 180, 5):
        a = np.radians(angle)
        axis = np.array([np.cos(a), 0, -np.sin(a)])
        for shift in (0, np.median((joints - center) @ axis)):
            mirror = lambda p, axis=axis, shift=shift: p - 2 * ((p - center) @ axis - shift)[:, None] * axis  # noqa: E731
            cost = tree.query(mirror(some))[0].mean() + 0.5 * bones.query(mirror(joints))[0].mean()
            cost *= 1 if angle % 90 == 0 else 1.25
            if best is None or cost < best[0]:
                best = (cost, axis, float(angle))
    return best[1], best[2]


def load_model(cache):
    """The code of SkinTokens at a fixed commit, its weights, and the config of Qwen3-0.6B that it extends."""
    from huggingface_hub import hf_hub_download, snapshot_download

    home = Path(cache) / "SkinTokens"
    if not (home / "src").exists():
        home.mkdir(parents=True, exist_ok=True)
        archive = f"https://github.com/VAST-AI-Research/SkinTokens/archive/{CODE}.tar.gz"
        subprocess.run(f"curl -fsSL --retry 3 {archive} | tar xz -C {home} --strip-components=1", shell=True, check=True)
    for name in (CKPT, VAE):
        hf_hub_download("VAST-AI/SkinTokens", name, revision=WEIGHTS, local_dir=home)
    snapshot_download("Qwen/Qwen3-0.6B", revision=QWEN, local_dir=home / "models/Qwen3-0.6B", ignore_patterns=["*.bin", "*.safetensors"])
    os.chdir(home)
    sys.path.insert(0, str(home))
    from src.data.transform import Transform
    from src.server.spec import get_model

    model = get_model(CKPT, device="cuda").eval()
    return model, Transform.parse(**model.transform_config["predict_transform"])


def rig_once(model, transform, points, faces, seed, beams, cls):
    """One take. Points are in Blender's axes (Z up), as the model was trained."""
    import torch
    from src.rig_package.info.asset import Asset

    np.random.seed(seed)
    torch.manual_seed(seed)
    asset = Asset(vertices=points.astype(np.float32), faces=faces.astype(np.int32), cls=cls)
    asset.build_normals()
    transform.apply(asset=asset)
    lo, hi = points.min(0), points.max(0)
    center, scale = (lo + hi) / 2, float(((hi - lo) / 2).max())
    vertices = torch.from_numpy(np.asarray(asset.sampled_vertices)).float().cuda()
    normals = torch.from_numpy(np.asarray(asset.sampled_normals)).float().cuda()
    torch.cuda.synchronize()
    begin = time.time()
    with torch.no_grad():
        out = model.generate(vertices=vertices, normals=normals, cls=cls, max_length=2048, top_k=5, top_p=0.95, temperature=1.0,
                             repetition_penalty=2.0, num_return_sequences=1, num_beams=beams, do_sample=True)  # fmt: skip
    torch.cuda.synchronize()
    seconds = time.time() - begin  # all that needs the GPU
    joints = np.asarray(out.detokenize_output.joints, np.float64) * scale + center
    parents = np.array([-1 if p is None else int(p) for p in out.detokenize_output.parents])
    if out.skin_pred is None:
        raise ValueError("the model gave bones without weights")
    skin = out.skin_pred.detach().float().cpu().numpy()
    samples = vertices.cpu().numpy() * scale + center
    return joints, parents, samples, normals.cpu().numpy(), skin, seconds


def vertex_normals(points, faces):
    a, b, c = (points[faces[:, i]] for i in range(3))
    face = np.cross(b - a, c - a)
    normals = np.zeros_like(points)
    for i in range(3):
        for axis in range(3):
            normals[:, axis] += np.bincount(faces[:, i], face[:, axis], len(points))
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)


def rename(file, folder, front, smooth):
    """Our names on the skeleton that a file already has (AniGen, Mixamo, a rig made by hand)."""
    glb = Glb(file)
    nodes, skin = glb.json["nodes"], glb.json["skins"][0]
    above = {c: i for i, node in enumerate(nodes) for c in node.get("children", [])}
    place = lambda i: (place(above[i]) if i in above else np.eye(4)) @ local_matrix(nodes[i])  # noqa: E731
    index = {n: i for i, n in enumerate(skin["joints"])}

    def nearest(node):
        node = above.get(node)
        while node is not None and node not in index:
            node = above.get(node)
        return -1 if node is None else index[node]

    old = [nearest(n) for n in skin["joints"]]
    order, waiting = [], [j for j, p in enumerate(old) if p < 0]
    while waiting:  # parents first
        j = waiting.pop(0)
        order.append(j)
        waiting += [c for c, p in enumerate(old) if p == j]
    parents = np.array([order.index(old[j]) if old[j] >= 0 else -1 for j in order])
    joints = np.array([place(skin["joints"][j])[:3, 3] for j in order])
    parts, weights = glb.parts(), []
    for _, primitive, points, _, _ in parts:
        table = np.zeros((len(points), len(old)))
        for group in range(sum(k.startswith("JOINTS_") for k in primitive["attributes"])):
            bones, shares = (glb.read(primitive["attributes"][f"{n}_{group}"]) for n in ("JOINTS", "WEIGHTS"))
            for k in range(4):
                table[np.arange(len(points)), bones[:, k].astype(int)] += shares[:, k]
        weights.append(table[:, order])
    weights, points = np.concatenate(weights), np.concatenate([p[2] for p in parts])
    faces = np.concatenate([p[3] + s for p, s in zip(parts, np.cumsum([0] + [len(p[2]) for p in parts]))])
    same, single, welded = welded_mesh(points, faces)
    first = np.zeros((len(single), len(old)))
    first[same] = weights
    first = relax_weights(first, single, welded, smooth)
    weights = first[same]
    names, kind, front, notes = label(joints, parents, points, weights, front)
    torn, stretch = tearing(single, welded, joints, parents, first)
    folder.mkdir(parents=True, exist_ok=True)
    write_rigged(file, folder / "rigged.glb", joints, parents, names, weights, {"rig": "renamed", "kind": kind, "front": front})
    record = {"asset": file.name, "kind": kind, "front": front, "notes": notes, "torn": round(torn, 5), "stretch": round(stretch, 2)}
    record |= {"names": names, "positions": np.round(joints, 4).tolist(), "parents": parents.tolist()}
    (folder / "rig.json").write_text(json.dumps(record, indent=1))
    print(file.stem, {k: v for k, v in record.items() if k not in ("names", "positions", "parents")}, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--asset", nargs="+", required=True, help="GLB files, or folders of them")
    parser.add_argument("--out", required=True, help="one asset: its folder. Several: one folder each inside")
    parser.add_argument("--takes", type=int, default=4, help="how many skeletons to draw, the best one is kept")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--beams", type=int, default=10)
    parser.add_argument("--cls", default="articulation", help="style of skeleton: articulation (anything), vroid, mixamo (humanoids)")
    parser.add_argument("--front", type=float, help="where the model looks, in degrees around Y from +Z of the file; found alone by default")
    parser.add_argument("--rename", action="store_true", help="the file already has a skeleton: keep it, only write our names (no GPU)")
    parser.add_argument("--smooth", type=float, help="how far the weights are softened, share of the size: 0.08, or 0.04 with --rename; 0 for none")
    parser.add_argument("--cache", default="/tmp")
    args = parser.parse_args()
    begin = time.time()
    out = Path(args.out).resolve()
    files = [f.resolve() for a in args.asset for f in (sorted(Path(a).glob("*.glb")) if Path(a).is_dir() else [Path(a)])]
    args.smooth = args.smooth if args.smooth is not None else 0.04 if args.rename else 0.08
    if args.rename:
        for file in files:
            rename(file, out if len(files) == 1 else out / file.stem, args.front, args.smooth)
        return
    import torch

    model, transform = load_model(args.cache)
    ready = time.time() - begin
    gpu = torch.cuda.get_device_name(0)
    print(f"model ready in {ready:.0f} s on {gpu}", flush=True)
    for file in files:
        folder = out if len(files) == 1 else out / file.stem
        (folder / "takes").mkdir(parents=True, exist_ok=True)
        parts = Glb(file).parts()
        points = np.concatenate([p[2] for p in parts])
        starts = np.cumsum([0] + [len(p[2]) for p in parts])
        faces = np.concatenate([p[3] + s for p, s in zip(parts, starts)])
        blender = points[:, [0, 2, 1]] * [1, -1, 1]
        same, single, welded = welded_mesh(blender, faces)
        normals = vertex_normals(single, welded)
        takes = []
        for seed in range(args.seed, args.seed + args.takes):
            torch.cuda.reset_peak_memory_stats()
            start, take = time.time(), {"seed": seed}
            try:
                joints, parents, samples, sample_normals, skin, gpu_seconds = rig_once(model, transform, single, welded, seed, args.beams, args.cls)
                take["gpu_seconds"], take["seconds"] = round(gpu_seconds, 1), round(time.time() - start, 1)
                weights = spread_weights(single, normals, samples, sample_normals, skin)
                weights = relax_weights(weights, single, welded, args.smooth)
                broken, worst = tearing(single, welded, joints, parents, weights)
                y_up = joints[:, [0, 2, 1]] * [1, 1, -1]
                take |= {"joints": len(joints), "torn": round(broken, 5), "stretch": round(worst, 2), "ok": True}
                target = folder / "takes" / f"seed-{seed}.glb"
                names, kind, front, notes = label(y_up, parents, single[:, [0, 2, 1]] * [1, 1, -1], weights, args.front)
                write_rigged(file, target, y_up, parents, names, weights[same], {"rig": "SkinTokens", "seed": seed, "kind": kind, "front": front})
                take |= {"kind": kind, "front": front, "notes": notes, "names": names}
                take["positions"], take["parents"] = np.round(y_up, 4).tolist(), parents.tolist()
            except (AssertionError, AttributeError, ValueError, IndexError, RuntimeError) as error:  # the sampler stopped before a whole rig
                take |= {"ok": False, "error": repr(error)[:200], "seconds": round(time.time() - start, 1)}
            take["vram_gb"] = round(torch.cuda.max_memory_reserved() / 2**30, 1)
            takes.append(take)
            print(file.stem, {k: v for k, v in take.items() if k not in ("positions", "parents", "names")}, flush=True)
        good = [t for t in takes if t["ok"]]
        record = {
            "asset": file.name, "sha256": hashlib.sha256(file.read_bytes()).hexdigest()[:16], "vertices": len(points), "faces": len(faces),
            "model": "VAST-AI/SkinTokens", "revision": WEIGHTS, "code": CODE, "cls": args.cls, "beams": args.beams,
            "gpu": gpu, "load_seconds": round(ready, 1), "takes": takes,
        }  # fmt: skip
        if good:
            usual = np.median([t["joints"] for t in good])  # a take with far fewer joints than the others misses a limb
            kinds = [t["kind"] for t in good]
            common = max(sorted(set(kinds)), key=kinds.count)
            best = min(good, key=lambda t: t["torn"] * 100 + max(usual * 0.8 - t["joints"], 0) * 0.2 + len(t["notes"]) + 2 * (t["kind"] != common))
            record |= {"chosen": best["seed"], "kind": best["kind"], "front": best["front"], "notes": best["notes"]}
            (folder / "rigged.glb").write_bytes((folder / "takes" / f"seed-{best['seed']}.glb").read_bytes())
        (folder / "rig.json").write_text(json.dumps(record, indent=1))
    print(f"done in {time.time() - begin:.0f} s", flush=True)


if __name__ == "__main__":
    main()
