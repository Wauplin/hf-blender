# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["numpy", "scipy", "onnxruntime==1.23.2", "tokenizers==0.22.1", "huggingface_hub"]
# ///
"""A text prompt moves a rigged GLB with any skeleton (biped, quadruped, bird, fish...). One command, on a CPU, no GPU needed.

    hf jobs uv run --flavor cpu-upgrade --timeout 15m -v hf://buckets/USER/BUCKET:/b \
        animate_any.py --asset /b/fox/rigged.glb --motion "walks forward" --labels /b/fox/labels.json --out /b/fox/anim

Writes `<out>/<asset>.glb` (the same file, meshes and materials untouched, with each motion as a named glTF animation) and
`animation.json` (model, seeds, scores of each take, seconds, price). The motion comes from UniMate
(https://huggingface.co/Linzhan/UniMate, ONNX by https://huggingface.co/emojiiii98/UniMate-UniML3D-F60-v3-ONNX): 60 frames at
30 per second. Here it is turned to the front, cut into a loop when it is a cycle, kept in place and put on the floor. The speed that keeps
the feet from sliding goes into the extras of the skeleton, where asset_motion.py finds it: `walk(model, path, first, clip="walks-in-place")`.
Best wording: what the model was trained on, "walks in place", "flaps its wings", "swims in place".

A file rigged by rig.py needs nothing else: the names of its bones say what they are, and it knows its front. For any other file,
`--labels` says it:
    {"front": 0, "joints": {"bone_0": "Hips", "bone_4": "Left Thigh", "bone_9": "Right Wing", "bone_12": "Tail", ...}}
`front`: degrees around the vertical axis from +Z of glTF to the front of the asset (or "right"/"left": two bones, a pair of hips).
"""

import argparse
import hashlib
import json
import math
import os
import re
import struct
import time
from collections import deque
from pathlib import Path

import numpy as np

REPO, REVISION = "emojiiii98/UniMate-UniML3D-F60-v3-ONNX", "03635beb020db2dafef356c177d7ef3c1f21eb06"
FRAMES, FPS, MOST_JOINTS = 60, 30, 71
TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
SIZES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
PRICES = {"cpu-basic": 0.0002, "cpu-upgrade": 0.0005, "cpu-xl": 0.0167, "cpu-performance": 0.0317, "t4-small": 0.0067, "l4x1": 0.0133, "a10g-small": 0.0167}


# ---------------------------------------------------------------------------------------------------------------- glTF


class Glb:
    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[:4] != b"glTF":
            raise SystemExit(f"{path} is not a GLB file")
        size = struct.unpack_from("<I", data, 12)[0]
        self.json = json.loads(data[20 : 20 + size])
        start = 20 + size
        self.bin = bytearray(data[start + 8 : start + 8 + struct.unpack_from("<I", data, start)[0]]) if len(data) > start else bytearray()

    def read(self, index):
        accessor = self.json["accessors"][index]
        kind, width = np.dtype(TYPES[accessor["componentType"]]), SIZES[accessor["type"]]
        view = self.json["bufferViews"][accessor["bufferView"]]
        offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        stride = view.get("byteStride") or kind.itemsize * width
        values = np.array(np.ndarray((accessor["count"], width), kind, self.bin, offset, (stride, kind.itemsize)))
        return values.astype(np.float32) / np.iinfo(kind).max if accessor.get("normalized") else values

    def add(self, values, shape):
        values = np.ascontiguousarray(values, dtype="<f4")
        self.bin += b"\0" * (-len(self.bin) % 4)
        self.json.setdefault("bufferViews", []).append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": values.nbytes})
        self.bin += values.tobytes()
        accessor = {"bufferView": len(self.json["bufferViews"]) - 1, "componentType": 5126, "count": len(values), "type": shape}
        if shape == "SCALAR":
            accessor["min"], accessor["max"] = [float(values.min())], [float(values.max())]
        self.json.setdefault("accessors", []).append(accessor)
        return len(self.json["accessors"]) - 1

    def save(self, path):
        self.bin += b"\0" * (-len(self.bin) % 4)
        self.json["buffers"] = [{"byteLength": len(self.bin)}]
        text = json.dumps(self.json, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        head = struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(self.bin))
        Path(path).write_bytes(head + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(self.bin), b"BIN\0") + self.bin)


def to_matrix(q):
    x, y, z, w = np.moveaxis(np.asarray(q, float), -1, 0)
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 2 * (x * y + z * w), 1 - 2 * (x * x + z * z),
                     2 * (y * z - x * w), 2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1).reshape(*x.shape, 3, 3)  # fmt: skip


def to_quaternion(m):
    from scipy.spatial.transform import Rotation

    return Rotation.from_matrix(m.reshape(-1, 3, 3)).as_quat().reshape(*m.shape[:-2], 4)


def nearest_rotation(m):
    u, _, v = np.linalg.svd(m)
    u[..., :, -1] *= np.sign(np.linalg.det(u @ v))[..., None]
    return u @ v


def yaw(degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


class Rig:
    """Joints of the first skin, parents first, in world space at rest."""

    def __init__(self, glb):
        doc = glb.json
        if not doc.get("skins"):
            raise SystemExit("this GLB has no skeleton: rig it first")
        nodes, skin = doc["nodes"], doc["skins"][0]
        above = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        world = {}

        def place(i):
            if i not in world:
                n = nodes[i]
                m = np.eye(4)
                if "matrix" in n:
                    m = np.array(n["matrix"], float).reshape(4, 4).T
                else:
                    m[:3, :3] = to_matrix(n.get("rotation", (0, 0, 0, 1))) * np.array(n.get("scale", (1, 1, 1)))
                    m[:3, 3] = n.get("translation", (0, 0, 0))
                world[i] = place(above[i]) @ m if i in above else m
            return world[i]

        depth = {}
        for i in skin["joints"]:
            k, d = i, 0
            while k in above:
                k, d = above[k], d + 1
            depth[i] = d
        self.nodes = sorted(skin["joints"], key=lambda i: depth[i])
        number = {n: j for j, n in enumerate(self.nodes)}
        self.parents, self.names = [], []
        for i in self.nodes:
            k = above.get(i)
            while k is not None and k not in number:
                k = above.get(k)
            self.parents.append(number[k] if k is not None else -1)
            self.names.append(nodes[i].get("name", f"node_{i}"))
        roots = [j for j, p in enumerate(self.parents) if p < 0]
        if len(roots) > 1:
            raise SystemExit(f"the skeleton has {len(roots)} roots, this recipe needs one")
        self.at = np.array([place(i)[:3, 3] for i in self.nodes])
        self.turn = nearest_rotation(np.array([place(i)[:3, :3] for i in self.nodes]))
        self.above_turn = nearest_rotation(np.array([place(above[i])[:3, :3] if i in above else np.eye(3) for i in self.nodes]))
        root = self.nodes[roots[0]]
        self.extras = next((n["extras"] for n in nodes if "front" in n.get("extras", {})), None)  # written by rig.py
        if self.extras is None:
            self.extras = nodes[above.get(root, root)].setdefault("extras", {})
        self.above_root = place(above[root]) if root in above else np.eye(4)
        for i in self.nodes:
            if "matrix" in nodes[i]:  # animated nodes may not have a matrix
                m = np.array(nodes[i].pop("matrix"), float).reshape(4, 4).T
                size = np.linalg.norm(m[:3, :3], axis=0)
                nodes[i] |= {"translation": m[:3, 3].tolist(), "rotation": to_quaternion(m[:3, :3] / size).tolist(), "scale": size.tolist()}
        # points of the skin at rest, to put the feet on the floor
        inverse = glb.read(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1) if "inverseBindMatrices" in skin else np.tile(np.eye(4), (len(self.nodes), 1, 1))
        bind = np.array([world[i] for i in skin["joints"]]) @ inverse
        order = np.array([number[i] for i in skin["joints"]])
        points, bones, shares = [], [], []
        for n in nodes:
            if "mesh" in n and n.get("skin") == 0:
                for p in doc["meshes"][n["mesh"]]["primitives"]:
                    a = p["attributes"]
                    if "JOINTS_0" in a:
                        sets = [i for i in range(4) if f"JOINTS_{i}" in a]  # 4 bones per point in each
                        w = np.concatenate([glb.read(a[f"WEIGHTS_{i}"]) for i in sets], 1).astype(float)
                        b = np.concatenate([glb.read(a[f"JOINTS_{i}"]) for i in sets], 1).astype(int)
                        v = np.c_[glb.read(a["POSITION"]).astype(float), np.ones(len(w))]
                        w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
                        points.append(np.einsum("nk,nkab,nb->na", w, bind[b], v)[:, :3])
                        bones.append(np.pad(order[b], ((0, 0), (0, 16 - b.shape[1]))))
                        shares.append(np.pad(w, ((0, 0), (0, 16 - w.shape[1]))))
        self.points, self.bones, self.shares = np.concatenate(points), np.concatenate(bones), np.concatenate(shares)
        self.height = float(np.ptp(self.points[:, 1]))
        self.floor = float(self.points[:, 1].min())

    def lowest(self, turns, root, most=6000):
        """Height of the lowest point of the skin in each frame."""
        pick = np.random.default_rng(0).choice(len(self.points), min(most, len(self.points)), replace=False)
        near = np.argsort(self.points[:, 1])[:500]  # the soles
        pick = np.unique(np.r_[pick, near])
        at = self.joints(turns, root)
        low = np.zeros(len(turns))
        for t in range(len(turns)):
            local = self.points[pick][:, None] - self.at[self.bones[pick]]
            y = np.einsum("nkb,nkb->nk", turns[t][self.bones[pick], 1], local) + at[t][self.bones[pick], 1]
            low[t] = (y * self.shares[pick]).sum(1).min()
        return low

    def joints(self, turns, root):
        at = np.zeros((len(turns), len(self.at), 3))
        for j, p in enumerate(self.parents):
            at[:, j] = root if p < 0 else at[:, p] + np.einsum("tab,b->ta", turns[:, p], self.at[j] - self.at[p])
        return at


# -------------------------------------------------------------------------------------------------- what the model needs


WORDS = {  # name of a bone (without side and number) -> the words the model was trained with
    "hips": "Hips", "spine": "Spine", "chest": "Chest", "neck": "Neck", "head": "Head", "head_end": "Head End", "jaw": "Jaw", "ear": "Ear", "tail": "Tail",
    "trunk": "Nose", "clavicle": "Shoulder", "upper_arm": "Upper Arm", "forearm": "Forearm", "hand": "Hand", "hand_end": "Hand End", "finger": "Finger", "wing": "Wing", "fin": "Pectoral Fin",
    "shoulder": "Shoulder", "root": "Root", "thigh": "Thigh", "shin": "Shin", "foot": "Foot", "toe": "Toe",
}  # fmt: skip
FRONT_LEG = {"thigh": "Upper Arm", "shin": "Forearm", "foot": "Hand", "toe": "Finger", "clavicle": "Shoulder"}  # its animals have arms


def words_of(names, parents, wings="wing"):
    """Labels from the bone names of rig.py: thigh_FL_b -> Left Upper Arm, spine_2 -> Spine, extra_7 -> what it hangs on, or Bone."""
    labels = []
    trunk = "head_end_3" in names and any(n.startswith("thigh_F") for n in names)
    for name in names:
        parts = [p for p in re.split(r"[_.\s]+", name) if p]
        side = next((p for p in parts if p in ("L", "R", "FL", "FR", "BL", "BR", "ML", "MR")), "")
        words = [p for p in parts if p != side and not p.isdigit() and len(p) > 1]
        word = "_".join(words).lower()
        word = wings if word == "wing" else word
        label = FRONT_LEG.get(word) if side.startswith("F") else None
        label = label or WORDS.get(word, "Bone")
        label = "Nose" if trunk and word == "head_end" else label  # an elephant's trunk
        labels.append(f"{ {'L': 'Left ', 'R': 'Right '}.get(side[-1:], '')}{label}".strip())
    for j, p in enumerate(parents):  # parents first
        if labels[j] == "Bone" and p >= 0:
            arm = next((labels[c] for c, q in enumerate(parents) if q == j and "Upper Arm" in labels[c]), None)
            if arm:
                labels[j] = arm.replace("Upper Arm", "Shoulder")
            elif any(w in labels[p] for w in ("Ear", "Wing", "Fin", "Nose")):
                labels[j] = labels[p]
    return labels


def read_labels(rig, path=None, front=None):
    """(label of each joint, matrix that turns the asset to face +Z)"""
    data = json.loads(Path(path).read_text()) if path else {}
    joints = data.get("joints", {})
    if isinstance(joints, list):  # annotation.json of UniMate's own tools
        joints = {j["raw"]: j["label"] for j in joints}
        data |= data.get("face_pair", {})
    front = front if front is not None else data.get("front")
    pair = [rig.names.index(data[s]) for s in ("right", "left") if data.get(s) in rig.names]
    if front is None and len(pair) == 2:
        across = rig.at[pair[0]] - rig.at[pair[1]]
        ahead = np.cross((0, 1, 0), across) if not data.get("body_axis") else across  # right to left, or head to tail
        front = math.degrees(math.atan2(ahead[0], ahead[2]))
    face = yaw(-(front if front is not None else rig.extras.get("front", 0)))
    tips = np.array([rig.at[j] for j, n in enumerate(rig.names) if "wing" in n] or [[0, 0, 0]]) @ face.T
    body = rig.points @ face.T
    fish = rig.extras.get("kind") == "legless" and np.ptp(tips[:, 0]) < 0.9 * np.ptp(body[:, 2])
    auto = words_of(rig.names, rig.parents, "fin" if fish else "wing")
    return [re.sub(r"\s+", " ", joints.get(n, a)).strip() for n, a in zip(rig.names, auto)], face


def breadth_first(parents, at):
    """UniMate's order of the joints: level by level, the biggest branch first."""
    n = len(parents)
    below, count = [[] for _ in range(n)], [1] * n
    for j, p in enumerate(parents):
        if p >= 0:
            below[p].append(j)
    for j in reversed(range(n)):
        if parents[j] >= 0:
            count[parents[j]] += count[j]
    order, line = [], deque([parents.index(-1)])
    while line:
        j = line.popleft()
        order.append(j)
        line.extend(sorted(below[j], key=lambda c: (-count[c], np.linalg.norm(at[c] - at[j]))))
    return order


def prune(parents, at, most):
    """Indices of the joints to keep: the shortest tips go first (fingers, toes), they follow their parent."""
    keep = set(range(len(parents)))
    while len(keep) > most:
        used = {parents[j] for j in keep}
        tips = [j for j in keep if j not in used]
        keep.remove(min(tips, key=lambda j: np.linalg.norm(at[j] - at[parents[j]])))
    return sorted(keep)


def graph(parents, reach=5, frequencies=8):
    n = len(parents)
    near = np.zeros((n, n))
    for j, p in enumerate(parents):
        if p >= 0:
            near[j, p] = near[p, j] = 1
    distance = np.full((n, n), reach)
    step = np.eye(n)
    for d in range(reach):
        distance = np.where((step > 0) & (distance == reach), np.minimum(distance, d), distance)
        step = step @ near + step
    relation = np.full((n, n), 4)
    for i in range(n):
        for j in range(n):
            if i == j:
                relation[i, j] = 0 if i in parents else 5
            elif parents[j] == i:
                relation[i, j] = 2
            elif parents[i] == j:
                relation[i, j] = 1
            elif parents[i] >= 0 and parents[i] == parents[j]:
                relation[i, j] = 3
    degree = 1 / np.sqrt(near.sum(1))
    vectors = np.linalg.eigh(np.eye(n) - degree[:, None] * near * degree)[1][:, 1 : 1 + frequencies]
    vectors = np.pad(vectors, ((0, 0), (0, frequencies - vectors.shape[1])))
    depth = [0] * n
    for j, p in enumerate(parents):
        depth[j] = depth[p] + 1 if p >= 0 else 0
    return distance, relation, vectors, depth


class UniMate:
    def __init__(self, threads=0, device="cpu", precision="fp32"):
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        ort.set_default_logger_severity(3)
        if device == "cuda":
            ort.preload_dlls()
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads or int(float(os.environ.get("CPU_CORES", 0))) or os.cpu_count()
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if device == "cuda" else ["CPUExecutionProvider"]
        start = time.time()
        end = {"fp32": "", "fp16": "_fp16", "int8": "_quantized"}[precision]
        files = [hf_hub_download(REPO, f, revision=REVISION) for f in (f"onnx/model{end}.onnx", "onnx/encoder_model.onnx", "tokenizer.json", "preprocessor_config.json")]
        self.download = time.time() - start
        self.model = ort.InferenceSession(files[0], options, providers=providers)
        self.device = self.model.get_providers()[0]
        self.encoder = ort.InferenceSession(files[1], options, providers=["CPUExecutionProvider"])
        self.words = Tokenizer.from_file(files[2])
        self.words.no_padding()
        numbers = json.loads(Path(files[3]).read_text())
        self.mean, self.std = np.array(numbers["mean"]).reshape(2, 12), np.array(numbers["std"]).reshape(2, 12)
        self.known = {}
        self.load = time.time() - start

    def embed(self, text):
        if text not in self.known:
            ids = np.array([self.words.encode(text).ids], np.int64)
            self.known[text] = self.encoder.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})[0][0].mean(0)
        return self.known[text]

    def condition(self, parents, at, labels):
        """Arrays that describe one skeleton. `at`: joints at rest, facing +Z, parents first."""
        order = breadth_first(parents, at)
        back = {j: i for i, j in enumerate(order)}
        tree = [back[parents[j]] if parents[j] >= 0 else -1 for j in order]
        lengths = np.array([np.linalg.norm(at[j] - at[p]) if p >= 0 else 0 for j, p in enumerate(parents)])
        far = np.zeros((len(at), len(at)))
        for j, p in enumerate(parents):  # length of the way from joint to joint along the bones
            if p >= 0:
                far[j, :j] = far[:j, j] = far[p, :j] + lengths[j]
        scale = 2 / far.max()
        shift = np.array([at[0, 0], at[:, 1].min(), at[0, 2]])
        rest = (at[order] - shift) * scale
        n = len(order)
        self.scale, self.shift = scale, shift
        mean, std = np.r_[self.mean[:1], np.repeat(self.mean[1:], n - 1, 0)], np.r_[self.std[:1], np.repeat(self.std[1:], n - 1, 0)]
        pose = (np.c_[rest, np.tile([1, 0, 0, 0, 1, 0, 0, 0, 0], (n, 1))] - mean) / std
        distance, relation, vectors, depth = graph(tree)
        feeds = {
            "tpos_first_frame": pose, "tpos_first_frame_parents": pose[[max(p, 0) for p in tree]], "spectral_feats": vectors,
            "joint_names_emb": np.array([self.embed(labels[j]) for j in order]),
        }  # fmt: skip
        feeds = {k: v.astype(np.float32) for k, v in feeds.items()}
        feeds |= {"joint_depths": np.minimum(depth, 20).astype(np.int32), "graph_dist": distance.astype(np.int32), "joint_relations": relation.astype(np.int32)}
        return {"order": order, "tree": tree, "mean": mean, "std": std, "feeds": feeds, "scale": scale, "shift": shift}

    def sample(self, skeleton, prompt, seed, steps, guidance):
        """(turn of each joint from its rest pose in the world, place of the root), of 60 frames, in the space of `at`"""
        n = len(skeleton["order"])
        x = np.random.default_rng(seed).standard_normal((1, n, 12, FRAMES)).astype(np.float32)
        feeds = skeleton["feeds"] | {"encoder_hidden_states": self.embed(prompt)[None].astype(np.float32), "guidance_scale": np.array([guidance], np.float32)}

        def velocity(x, t):
            return self.model.run(None, feeds | {"sample": x, "timestep": np.array([t], np.float32)})[0]

        # midpoint rule: as good as twice the steps of Euler's
        for i in range(steps):
            t, h = i / steps, 1 / steps
            x = x + h * velocity(x + h / 2 * velocity(x, t), t + h / 2)
        data = x[0].transpose(2, 0, 1) * skeleton["std"] + skeleton["mean"]
        return self.decode(skeleton, data)

    def decode(self, skeleton, data):
        tree, order = skeleton["tree"], skeleton["order"]
        a, b = data[..., 3:6], data[..., 6:9]
        a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-8)
        c = np.cross(a, b)
        c /= np.maximum(np.linalg.norm(c, axis=-1, keepdims=True), 1e-8)
        turns = np.stack([a, np.cross(c, a), c], -1)
        facing = turns[:, 0]
        step = np.zeros((len(data), 3))
        step[1:, [0, 2]] = data[:-1, 0][:, [9, 11]]
        root = np.cumsum(np.einsum("tba,tb->ta", facing, step), 0)
        root[:, 1] = data[:, 0, 1]
        local = np.zeros_like(turns)  # each joint holds the turn of its parent: the turn of a joint is the mean of its children's
        for j, p in enumerate(tree):
            if p >= 0:
                local[:, p] += turns[:, j]
        tips = [j for j in range(len(tree)) if j not in tree]
        local[:, tips] = np.eye(3)
        local = nearest_rotation(local)
        world = np.zeros_like(local)
        for j, p in enumerate(tree):
            world[:, j] = local[:, j] if p < 0 else world[:, p] @ local[:, j]
        back = np.argsort(order)
        return world[:, back], root / skeleton["scale"] + skeleton["shift"]


# -------------------------------------------------------------------------------------------- from a take to a clip


def smooth(turns, root, sigma):
    if sigma <= 0:
        return turns, root
    from scipy.ndimage import gaussian_filter1d

    return nearest_rotation(gaussian_filter1d(turns, sigma, axis=0, mode="nearest")), gaussian_filter1d(root, sigma, axis=0, mode="nearest")


def turn_power(m, share):
    from scipy.spatial.transform import Rotation

    return Rotation.from_rotvec(Rotation.from_matrix(m).as_rotvec() * share).as_matrix()


def find_loop(rig, turns, root, least=14):
    """Frames (a, b) that look the same and move the same way, with nearly all of the motion in between, and how much the poses must
    be bent to close the loop (share of the motion: below 0.15 nobody sees it, above 0.35 it is not a cycle)."""
    at = rig.joints(turns, root) - np.stack([root[:, 0], np.zeros(len(root)), root[:, 2]], -1)[:, None]
    speed = np.gradient(at, axis=0)
    step = max(float(np.linalg.norm(speed, axis=-1).mean()), 1e-9)
    whole = max(at.std(0).mean(), 1e-9)
    best = None
    for a in range(len(at) - least):
        for b in range(a + least, len(at)):
            gap = np.linalg.norm(at[b] - at[a], axis=-1).mean() / step + 1.5 * np.linalg.norm(speed[b] - speed[a], axis=-1).mean() / step
            bend = gap / (b - a)
            cost = bend + 1.5 * max(0, 0.9 - at[a:b].std(0).mean() / whole)
            if best is None or cost < best[0]:
                best = cost, a, b, bend
    return best[1], best[2], float(best[3])


def close_loop(turns, root, a, b):
    """Frames a to b, the difference between both ends spread over the whole loop."""
    turns, root = turns[a : b + 1].copy(), root[a : b + 1].copy()
    share = np.linspace(0, 1, len(turns))
    miss = turns[0] @ np.swapaxes(turns[-1], -1, -2)
    for i, s in enumerate(share):
        turns[i] = turn_power(miss, s) @ turns[i]
    root[:, 1] += share * (root[0, 1] - root[-1, 1])
    return turns, root


def face_front(turns, root, ahead):
    """Some takes look away from the front: the whole take is turned back by its mean heading."""
    heading = turns[:, 0] @ ahead
    angle = math.atan2(*heading[:, [0, 2]].mean(0)) - math.atan2(ahead[0], ahead[2])
    back = yaw(-math.degrees(angle))
    return back @ turns, (root - root[0]) @ back.T + root[0], round((math.degrees(angle) + 180) % 360 - 180, 1)


def measure(rig, turns, root, ahead):
    """Numbers of a clip that stays in place, in heights of the asset: amount of motion, jerk (shaking), speed at which the feet on the floor go
    backwards (move the asset forwards at this speed and they stand still) and what they still slip at that speed."""
    at = rig.joints(turns, root) / max(rig.height, 1e-9)
    speed = np.diff(at, axis=0) * FPS
    shake = np.linalg.norm(np.diff(speed, axis=0), axis=-1).mean() / max(np.linalg.norm(speed, axis=-1).mean(), 1e-6)
    low = at[..., 1].min(0) < at[..., 1].min() + 0.08
    down = at[:-1, low, 1] < at[:, low, 1].min(0) + 0.025
    feet = speed[:, low][down]
    walk = float(np.median(-(feet @ ahead))) if len(feet) else 0.0
    slip = float(np.linalg.norm((feet + walk * ahead)[:, [0, 2]], axis=-1).mean()) if len(feet) else 0.0
    return {"moves": round(float(at.std(0).mean() * 10), 3), "shake": round(float(shake), 3), "speed": round(walk, 3), "slip": round(slip, 3)}


def write_clip(glb, rig, name, turns, root, extras):
    times = glb.add(np.arange(len(turns)) / FPS, "SCALAR")
    channels, samplers = [], []

    def channel(node, path, values, shape):
        samplers.append({"input": times, "output": glb.add(values, shape), "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})

    for j, p in enumerate(rig.parents):
        base = (turns[:, p] if p >= 0 else np.eye(3)[None]) @ rig.above_turn[j]
        local = to_quaternion(np.swapaxes(base, -1, -2) @ turns[:, j] @ rig.turn[j])
        for t in range(1, len(local)):
            if local[t] @ local[t - 1] < 0:
                local[t] *= -1
        channel(rig.nodes[j], "rotation", local, "VEC4")
        if p < 0:
            inverse = np.linalg.inv(rig.above_root)
            channel(rig.nodes[j], "translation", root @ inverse[:3, :3].T + inverse[:3, 3], "VEC3")
    glb.json.setdefault("animations", []).append({"name": name, "channels": channels, "samplers": samplers, "extras": extras})


def finish(rig, turns, root, args, ahead):
    """One take in the world of the asset -> clip: smoothed, facing the front, looped if it is a cycle, in place, on the floor."""
    turns, root = smooth(turns, root, args.smooth)
    turns, root, away = face_front(turns, root, ahead)
    record = {"turned": away, "loop": False}
    if args.loop:
        a, b, bend = find_loop(rig, turns, root)
        record |= {"loop": bend < 0.35, "bend": round(bend, 3)}
        if record["loop"]:
            record["frames"] = [a, b]
            turns, root = close_loop(turns, root, a, b)
    gone = root[-1] - root[0]
    record["travel"] = np.round(gone[[0, 2]] / rig.height, 3).tolist()
    if not args.travel:
        root[:, [0, 2]] -= np.linspace(0, 1, len(root))[:, None] * gone[[0, 2]]
        root[:, [0, 2]] += rig.at[0, [0, 2]] - root[:, [0, 2]].mean(0)
    if args.ground:
        low = rig.lowest(turns, root) - rig.floor
        if np.ptp(low) < 0.12 * rig.height:  # never in the air: some point touches the floor in every frame
            from scipy.ndimage import gaussian_filter1d

            root[:, 1] -= gaussian_filter1d(low, 1.5, mode="wrap" if record["loop"] else "nearest")
        else:
            root[:, 1] -= np.percentile(low, 5)
    record["seconds"] = round((len(turns) - 1) / FPS, 3)
    return turns, root, record


def spread(rig, keep, turns):
    """Joints the model did not see follow their parent."""
    whole = np.zeros((len(turns), len(rig.at), 3, 3))
    whole[:, keep] = turns
    seen = set(keep)
    for j, p in enumerate(rig.parents):
        if j not in seen:
            whole[:, j] = whole[:, p]
    return whole


def sentence(motion):
    motion = motion.strip().rstrip(".")
    return motion + "." if motion.lower().startswith("an object") else f"An object {motion}."  # the captions it was trained on


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--asset", required=True)
    parser.add_argument("--motion", nargs="+", required=True, help='what it does, in plain words: "walks forward" "flaps its wings"')
    parser.add_argument("--names", nargs="*", help="names of the clips, else made from the motions")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--labels", help="JSON: what each bone is, and the front")
    parser.add_argument("--front", type=float, help="degrees from +Z to the front of the asset, around the vertical axis")
    parser.add_argument("--takes", type=int, default=4)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--all", action="store_true", help="write every take as a clip (walk#1, walk#2...), not only the best")
    parser.add_argument("--steps", type=int, default=12, help="two calls of the model each")
    parser.add_argument("--guidance", type=float, default=3.0)
    parser.add_argument("--smooth", type=float, default=1.0, help="frames")
    parser.add_argument("--no-loop", dest="loop", action="store_false")
    parser.add_argument("--no-ground", dest="ground", action="store_false", help="for what flies or swims")
    parser.add_argument("--travel", action="store_true", help="keep the way it goes, else the clip stays in place")
    parser.add_argument("--device", default="cpu", choices=["cpu", "cuda"])
    parser.add_argument("--precision", default="fp32", choices=["fp32", "fp16", "int8"])
    parser.add_argument("--flavor", default=os.environ.get("ACCELERATOR") or "cpu-upgrade", help="only for the price in the record")
    args = parser.parse_args()
    begin = time.time()
    glb = Glb(args.asset)
    rig = Rig(glb)
    labels, face = read_labels(rig, args.labels, args.front)
    ahead = face.T @ np.array([0.0, 0, 1])
    rig.extras["front"] = round(math.degrees(math.atan2(ahead[0], ahead[2])), 1)
    keep = prune(rig.parents, rig.at, MOST_JOINTS)
    if len(keep) < 5:
        raise SystemExit(f"{len(keep)} joints: the model needs 5 or more. Animate this one by hand (keyframes on its bones)")
    number = {j: i for i, j in enumerate(keep)}
    model = UniMate(device=args.device, precision=args.precision)
    print(f"ready in {time.time() - begin:.1f} s ({model.download:.1f} s of download) on {model.device}, {len(keep)} joints", flush=True)
    skeleton = model.condition([number.get(rig.parents[j], -1) for j in keep], rig.at[keep] @ face.T, [labels[j] for j in keep])
    names = args.names or [re.sub(r"\W+", "-", m.lower()).strip("-")[:40] for m in args.motion]
    record = {
        "asset": Path(args.asset).name, "sha256": hashlib.sha256(Path(args.asset).read_bytes()).hexdigest()[:16], "joints": len(rig.at), "height": round(rig.height, 4),
        "model": "https://huggingface.co/Linzhan/UniMate", "weights": f"https://huggingface.co/{REPO}", "revision": REVISION,
        "note": "check the licence on the model card for your use", "device": model.device, "precision": args.precision,
        "steps": args.steps, "guidance": args.guidance, "labels": dict(zip(rig.names, labels)), "load_seconds": round(model.load, 1), "clips": [],
    }  # fmt: skip
    for motion, name in zip(args.motion, names, strict=True):
        takes = []
        for seed in range(args.seed, args.seed + args.takes):
            start = time.time()
            turns, root = model.sample(skeleton, sentence(motion), seed, args.steps, args.guidance)
            took = time.time() - start
            turns, root = spread(rig, keep, face.T @ turns @ face), root @ face  # back to the axes of the file
            turns, root, clip = finish(rig, turns, root, args, ahead)
            takes.append((turns, root, {"seed": seed, "model_seconds": round(took, 2), **clip, **measure(rig, turns, root, ahead)}))
            print(name, json.dumps(takes[-1][2]), flush=True)
        middle = np.median([t[2]["moves"] for t in takes])
        for _, _, r in takes:  # a take that hardly moves, shakes, slips or does not close is worse
            r["cost"] = round(r["shake"] * 2 + r["slip"] + 2 * r.get("bend", 0) + 2 * max(0, 0.8 - r["moves"] / max(middle, 1e-9)), 3)
        best = min(takes, key=lambda t: t[2]["cost"])
        for turns, root, r in takes if args.all else [best]:
            label = f"{name}#{r['seed']}" if args.all else name
            write_clip(glb, rig, label, turns, root, {"prompt": sentence(motion), "seed": r["seed"], "model": "UniMate", "loop": r["loop"], "travel": r["travel"]})
            walks = r["loop"] and r["speed"] > 0.15 and not args.travel
            rig.extras.setdefault("clips", {})[label] = {"seconds": r["seconds"], "fps": FPS, "loop": r["loop"], "speed": round(r["speed"] * rig.height, 4) if walks else 0.0}
        record["clips"].append({"name": name, "prompt": sentence(motion), "chosen": best[2]["seed"], "takes": [t[2] for t in takes]})
    args.out.mkdir(parents=True, exist_ok=True)
    glb.save(args.out / Path(args.asset).name)
    took = time.time() - begin
    record |= {"seconds": round(took, 1), "flavor": args.flavor, "usd": round(PRICES.get(args.flavor, 0) * (math.ceil(took / 60) + 1), 4)}
    (args.out / "animation.json").write_text(json.dumps(record, indent=1))
    print(f"{args.out / Path(args.asset).name}: {len(names)} motions in {took:.0f} s", flush=True)


if __name__ == "__main__":
    main()
