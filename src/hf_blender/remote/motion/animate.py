# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "scipy"]
# ///
"""Named animation clips on a biped rigged by `rig.py`: from a library of clips, or from a sentence. One command.

    hf jobs uv run --flavor t4-small --timeout 20m -v hf://buckets/USER/BUCKET:/b animate.py \\
        --asset /b/robot/rigged.glb --out /b/robot --motion "walk; wave; idle; cheer=A person throws both arms in the air."

`--motion` is a list separated by `;`, or `all` for the usual clips. Each item is the name of a clip of the library (`--library clips.npz`), or `name=sentence`,
or a sentence; `sentence:6` asks for six seconds (at most 10). A sentence is turned into motion by Kimodo
(https://huggingface.co/nvidia/Kimodo-SOMA-RP-v1.2), 2.5 GB of GPU memory; it also runs on a CPU, slowly (30 s to several minutes per clip).
With a library, everything runs on any computer in a second: `uv run animate.py --library clips.npz ...`.
Describe one person and one action, in the third person, present tense: "A person walks forward and waves with the right hand."

Writes `animated.glb` (the rigged file with one glTF animation per clip, in place: the travel is removed and its speed kept in
the extras, so that `asset_motion.py` can move the model along a path without sliding feet), `clips.json` (length, loop, speed,
scores), `clips/<name>.npz` (the motion itself, to reuse on another model with `--library`) and `takes/<name>.npz` with all the
takes, best first: look at them, then `--library out/takes --motion "wave=wave_3"` keeps the third one.

The bones must carry the names of `rig.py` (hips, spine_1, head, upper_arm_L, forearm_L, thigh_R, shin_R, foot_R ...).
For animals, fish, birds and objects use the procedural motions of `asset_motion.py`.
"""

import argparse
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

SIDES = ("L", "R")
ARM, LEG = ("clavicle", "upper_arm", "forearm", "hand"), ("thigh", "shin", "foot", "toe")
JOINTS = ["hips", "spine", "chest", "neck", "head"] + [f"{b}_{s}" for s in SIDES for b in ARM + LEG]
KIMODO = "e1c219c99b4b94ba48be1fb6a1cbc64ecee4c954"
# The shortest cycle worth keeping, in seconds (0.7 for steps): a dance of one second gets boring
PHRASE = {"idle": 3, "dance": 3, "groove": 2.5, "clap": 1.5, "talk": 4, "sing": 4}
# (a full turn on the spot is not here: the model stops after half of it. asset_motion.spin does it.)
# What to ask the model for the usual clips: name -> (sentence, seconds, does it loop)
USUAL = {
    "idle": ("A person stands still in a relaxed pose, breathing and shifting weight slightly.", 6, True),
    "walk": ("A person walks forward at a steady, relaxed pace.", 5, True),
    "stroll": ("A person walks forward happily with a light bouncy step, swinging the arms.", 5, True),
    "run": ("A person jogs forward at a steady pace.", 4, True),
    "sneak": ("A person sneaks forward slowly on tiptoes, looking around.", 6, True),
    "wave": ("A person stands in place, raises the right hand high and waves hello several times.", 4, False),
    "jump": ("A person jumps in place with both feet and lands softly.", 3, False),
    "dance": ("A person dances energetically in place without stopping, swinging the arms and hips to the rhythm.", 8, True),
    "groove": ("A person keeps stepping from side to side to the beat of the music, bouncing and snapping the fingers.", 8, True),
    "cheer": ("A person cheers and throws both arms in the air in celebration.", 4, False),
    "clap": ("A person claps the hands in front of the chest to the rhythm.", 5, True),
    "bow": ("A person bows politely, then stands up again.", 4, False),
    "look_around": ("A person stands in place and looks around to the left, then to the right.", 5, False),
    "talk": ("A person stands and talks, making gestures with both hands.", 8, True),
    "sing": ("A person stands and sings with passion, one hand on the chest, the other arm opening to the side.", 8, True),
    "point": ("A person points forward with the right arm.", 3, False),
}


# ---------------------------------------------------------------- rotations, as arrays of 3x3 matrices


def t(matrix):
    return np.swapaxes(matrix, -1, -2)


def between(a, b):
    """The smallest rotation that turns the directions `a` into `b`."""
    a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)
    b = b / np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1e-9)
    axis, cosine = np.cross(a, b), np.sum(a * b, -1)
    x, y, z = np.moveaxis(axis, -1, 0)
    o = np.zeros_like(x)
    k = np.stack([np.stack([o, -z, y], -1), np.stack([z, o, -x], -1), np.stack([-y, x, o], -1)], -2)
    return np.eye(3) + k + k @ k / np.maximum(1 + cosine, 1e-6)[..., None, None]


def rotvec(matrix):
    from scipy.spatial.transform import Rotation

    return Rotation.from_matrix(matrix.reshape(-1, 3, 3)).as_rotvec().reshape(matrix.shape[:-1])


def from_rotvec(vector):
    from scipy.spatial.transform import Rotation

    return Rotation.from_rotvec(vector.reshape(-1, 3)).as_matrix().reshape(*vector.shape, 3)


def quaternions(matrix):
    from scipy.spatial.transform import Rotation

    q = Rotation.from_matrix(matrix.reshape(-1, 3, 3)).as_quat().reshape(*matrix.shape[:-2], 4)
    for i in range(1, len(q)):  # neighbours on the same side, or the interpolation takes the long way round
        q[i] *= np.where(np.sum(q[i] * q[i - 1], -1, keepdims=True) < 0, -1, 1)
    return q


def matrices(q):
    from scipy.spatial.transform import Rotation

    return Rotation.from_quat(np.asarray(q, float).reshape(-1, 4)).as_matrix().reshape(*q.shape[:-1], 3, 3)


def yaw(angle):
    c, s, o, i = np.cos(angle), np.sin(angle), np.zeros_like(angle), np.ones_like(angle)
    return np.stack([np.stack([c, o, s], -1), np.stack([o, i, o], -1), np.stack([-s, o, c], -1)], -2)


def smooth(values, sigma, cyclic):
    from scipy.ndimage import gaussian_filter1d

    return gaussian_filter1d(values, sigma, axis=0, mode="wrap" if cyclic else "nearest")


# ---------------------------------------------------------------- clips: rotations of 21 joints of a person in a T-pose, facing +Z


def save_clip(clip):
    """Small: about 20 KB per four seconds."""
    return {
        "rest": clip["rest"].astype(np.float32), "rot": np.round(quaternions(clip["rot"]) * 32767).astype(np.int16),
        "root": clip["root"].astype(np.float32), "contact": np.packbits(clip["contact"].astype(bool), axis=1),
        "info": np.frombuffer(json.dumps(clip["info"]).encode(), np.uint8),
    }  # fmt: skip


def load_clips(path):
    """{name: clip} of a file written by `save_library` or of a folder of them."""
    found = {}
    for file in sorted(Path(path).glob("*.npz")) if Path(path).is_dir() else [Path(path)]:
        data = np.load(file)
        for key in data.files:
            name, field = key.split("/")
            found.setdefault(name, {})[field] = data[key]
    for clip in found.values():
        clip["rot"], clip["info"] = matrices(clip["rot"] / 32767), json.loads(bytes(clip["info"]))
        clip["contact"] = np.unpackbits(clip["contact"], axis=1)[:, :2].astype(bool)
        clip["root"], clip["rest"] = clip["root"].astype(float), clip["rest"].astype(float)
    return found


def save_library(path, clips):
    np.savez_compressed(path, **{f"{name}/{k}": v for name, clip in clips.items() for k, v in save_clip(clip).items()})


def pose_points(clip):
    """Places of the wrists, elbows, knees, ankles and head around the hips, without the heading: to compare two moments."""
    rest, rot, at = clip["rest"], clip["rot"], {}
    at["hips"] = np.zeros((len(rot), 3))
    chain = [("hips", "chest"), ("chest", "head"), ("hips", "head")][:2]
    for s in SIDES:
        chain += [("chest", f"upper_arm_{s}"), (f"upper_arm_{s}", f"forearm_{s}"), (f"forearm_{s}", f"hand_{s}")]
        chain += [("hips", f"thigh_{s}"), (f"thigh_{s}", f"shin_{s}"), (f"shin_{s}", f"foot_{s}"), (f"foot_{s}", f"toe_{s}")]
    for a, b in chain:
        i, j = JOINTS.index(a), JOINTS.index(b)
        at[b] = at[a] + rot[:, i] @ (rest[j] - rest[i])
    points = np.stack([at[k] for k in at if k != "hips"], 1)
    return points @ yaw(heading(clip)), at  # row vectors: multiplied by the inverse of the turn


def heading(clip):
    front = clip["rot"][:, 0] @ np.array([0, 0, 1.0])
    return np.unwrap(np.arctan2(front[:, 0], front[:, 2]))


def turned(clip, angle):
    turn = yaw(np.float64(angle))
    return {**clip, "rot": turn @ clip["rot"], "root": clip["root"] @ turn.T}


def cut(clip, a, b):
    return {**clip, "rot": clip["rot"][a:b].copy(), "root": clip["root"][a:b].copy(), "contact": clip["contact"][a:b].copy()}


def still(points, fps):
    """Which frames hardly move, for this take."""
    pace = smooth(np.linalg.norm(np.gradient(points.reshape(len(points), -1), axis=0), axis=1), 0.12 * fps, False)
    return pace < 0.3 * np.percentile(pace, 80)


def close_loop(clip, shortest=0.7):
    """The best cycle in a take: two moments with the same pose, speed and heading; the small rest of the difference is spread over
    the cycle. The last frame leads back to the first. Returns the clip and the size of the jump (in mean steps, 1 is perfect)."""
    fps, n = clip["info"]["fps"], len(clip["rot"])
    points, _ = pose_points(clip)
    flat = np.concatenate([points.reshape(n, -1), clip["root"][:, 1:2] * 2], 1)
    speed = np.gradient(flat, axis=0)
    turn, step = heading(clip), np.linalg.norm(np.diff(flat, axis=0), axis=1).mean()
    ahead = np.gradient(clip["root"][:, [0, 2]], axis=0)
    lo, best = min(int(shortest * fps), int(0.6 * n)), None
    idle = np.concatenate([[0], np.cumsum(still(points, fps))])  # a dance must not pause: takes often start and end standing
    skip = min(int(0.3 * fps), max(0, (n - lo - 4) // 3))  # the first and last moments of a take are often a start and a stop
    for a in range(skip, n - lo - 1 - skip // 2):
        b = np.arange(a + lo, n - 1 - skip // 2)
        if not len(b):
            break
        cost = np.linalg.norm(flat[b] - flat[a], axis=1) / step + 3 * np.linalg.norm(speed[b] - speed[a], axis=1) / step
        cost += 4 * np.abs(turn[b] - turn[a]) + 40 * np.linalg.norm(ahead[b] - ahead[a], axis=1)
        cost += (clip["contact"][b] != clip["contact"][a]).sum(1) + 12 * (idle[b] - idle[a]) / (b - a)
        i = int(cost.argmin())
        if best is None or cost[i] < best[0]:
            best = (float(cost[i]), a, int(b[i]))
    cost, a, b = best
    part = cut(clip, a, b)
    share = (np.arange(b - a) / (b - a))[:, None]
    drift = turn[b] - turn[a]
    back = rotvec(t(clip["rot"][a]) @ yaw(np.float64(-drift)) @ clip["rot"][b])
    part["rot"] = yaw(-drift * share[:, 0])[:, None] @ part["rot"] @ from_rotvec(-share[:, None] * back[None])
    travel = clip["root"][b] - clip["root"][a]
    part["root"][:, 1] -= share[:, 0] * travel[1]
    travel[1] = 0
    part["root"][:, [0, 2]] -= clip["root"][a, [0, 2]]
    part["info"] = {**clip["info"], "loop": True, "gap": round(cost, 2)}
    if np.linalg.norm(travel) / ((b - a) / fps) > 0.25:  # it goes somewhere: forward is +Z
        angle = np.arctan2(travel[0], travel[2])
        part = turned(part, -angle)
        part["info"]["travel"] = float(np.linalg.norm(travel))
    else:  # it stays in place: no drift, facing the front
        part["root"] -= share * travel
        part = turned(part, -float(np.mean(turn[a:b])))
        part["root"][:, [0, 2]] -= part["root"][:, [0, 2]].mean(0)
        part["info"]["travel"] = 0.0
    return part


def single_shot(clip):
    """A clip that plays once: starts facing the front, and without the still moments before and after."""
    points, _ = pose_points(clip)
    fps = clip["info"]["fps"]
    pace = np.linalg.norm(np.gradient(points.reshape(len(points), -1), axis=0), axis=1)
    busy = np.nonzero(smooth(pace, 2, False) > 0.15 * np.percentile(pace, 95))[0]
    a, b = max(0, busy[0] - int(0.2 * fps)), min(len(points), busy[-1] + int(0.3 * fps))
    part = turned(cut(clip, a, b), -float(heading(clip)[a]))
    part["root"][:, [0, 2]] -= part["root"][0, [0, 2]]
    part["info"] = {**clip["info"], "loop": False, "travel": 0.0}
    return part


def score(clip):
    """Lower is better. Shaking, feet that slide while they are down, and for a loop the quality of its seam and its straightness."""
    fps, (points, at) = clip["info"]["fps"], pose_points(clip)
    ends = [at[k] + clip["root"] for k in ("hand_L", "hand_R", "foot_L", "foot_R")]
    pace = max(np.linalg.norm(np.diff(e, axis=0), axis=1).mean() for e in ends) * fps
    jerk = max(np.abs(np.diff(e, 3, axis=0)).mean() for e in ends) * fps / max(pace, 0.3)  # for its speed: a lively take is not a bad one
    slide = 0.0
    for i, s in enumerate(SIDES):
        speed = np.linalg.norm(np.diff((at[f"toe_{s}"] + clip["root"])[:, [0, 2]], axis=0), axis=1) * fps
        down = clip["contact"][1:, i] & clip["contact"][:-1, i]
        slide = max(slide, float(speed[down].mean()) if down.any() else 0.0)
    pause = float(still(points, fps).mean())
    clip["info"] |= {"shake": round(float(jerk), 3), "slide": round(slide, 3), "pause": round(pause, 2)}
    return clip["info"].get("gap", 0) + 20 * slide + 8 * jerk + (0 if clip["info"]["loop"] else 4 * pause)


# ---------------------------------------------------------------- from a sentence to a clip


def from_soma(data, sample, names, rest):
    """Output of Kimodo -> clip."""
    where = {"hips": "Hips", "spine": "Spine1", "chest": "Chest", "neck": "Neck1", "head": "Head"}
    for s, side in (("L", "Left"), ("R", "Right")):
        where |= {f"clavicle_{s}": f"{side}Shoulder", f"upper_arm_{s}": f"{side}Arm", f"forearm_{s}": f"{side}ForeArm", f"hand_{s}": f"{side}Hand"}
        where |= {f"thigh_{s}": f"{side}Leg", f"shin_{s}": f"{side}Shin", f"foot_{s}": f"{side}Foot", f"toe_{s}": f"{side}ToeBase"}
    pick = [names.index(where[j]) for j in JOINTS]
    contact = np.asarray(data["foot_contacts"][sample]) > 0.5
    return {
        "rest": np.asarray(rest, float)[pick], "rot": np.asarray(data["global_rot_mats"][sample], float)[:, pick],
        "root": np.asarray(data["root_positions"][sample], float), "contact": np.stack([contact[:, :3].any(1), contact[:, 3:].any(1)], 1),
        "info": {"fps": 30, "source": "nvidia/Kimodo-SOMA-RP-v1.2"},
    }  # fmt: skip


def generate(wanted, takes, steps, seed):
    """{name: [clip, ...]}: runs this file again with the packages of the model, which the library does not need."""
    packages = ["torch==2.9.1", "transformers==5.1.0", "peft>=0.18", "omegaconf", "hydra-core", "einops", "scipy", "numpy<2.4", "pydantic",
                "safetensors", "huggingface_hub", "hf_xet", "gradio_client", "tqdm", "packaging", "boto3", "filelock"]  # fmt: skip
    folder = Path(tempfile.mkdtemp())
    (folder / "wanted.json").write_text(json.dumps(dict(wanted=wanted, takes=takes, steps=steps, seed=seed)))
    command = ["uv", "run", "--no-project", "--python", "3.12", *sum((["--with", p] for p in packages), []), "python", __file__, "--generate", str(folder)]
    subprocess.run(command, check=True)
    info = json.loads((folder / "skeleton.json").read_text())
    clips = {}
    for name in wanted:
        data = np.load(folder / f"{name}.npz")
        clips[name] = [from_soma(data, i, info["names"], info["rest"]) for i in range(len(data["root_positions"]))]
        for clip in clips[name]:
            clip["info"] |= {"text": wanted[name][0], "steps": steps, "seed": seed}
    return clips, json.loads((folder / "times.json").read_text())


def run_model(folder):
    folder = Path(folder)
    spec = json.loads((folder / "wanted.json").read_text())
    home = Path(tempfile.gettempdir()) / "kimodo"
    if not home.exists():
        home.mkdir()
        address = f"https://github.com/nv-tlabs/kimodo/archive/{KIMODO}.tar.gz"
        subprocess.run(f"curl -fsSL --retry 3 {address} | tar xz -C {home} --strip-components=1", shell=True, check=True)
    sys.path.insert(0, str(home))
    import torch
    from huggingface_hub import snapshot_download

    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        torch.set_num_threads(max(1, int(float(os.environ.get("CPU_CORES") or os.cpu_count())) // 2))  # shared hosts: all the cores are 3 times slower than half of them
    begin = time.time()
    encoder = snapshot_download("ubaada/kimodo-qwen3-0.6b-adapter", allow_patterns=["*.py", "*.json", "*.safetensors"])
    sys.path.insert(0, encoder)
    from kimodo.model.load_model import load_model
    from kimodo.skeleton import SOMASkeleton77
    from kimodo_qwen_encoder import QwenKimodoEncoder

    text = QwenKimodoEncoder.from_pretrained(encoder, device=device, dtype="bfloat16" if device == "cuda" else "float32")
    model = load_model("Kimodo-SOMA-RP-v1.2", device=device, text_encoder=text)
    times = {"device": device, "load": round(time.time() - begin, 1), "seconds": {}}
    skeleton = SOMASkeleton77()
    names = [n for n, _ in skeleton.bone_order_names_with_parents]
    (folder / "skeleton.json").write_text(json.dumps(dict(names=names, rest=skeleton.neutral_joints.tolist())))
    for name, (sentence, seconds, _) in spec["wanted"].items():
        torch.manual_seed(spec["seed"])
        np.random.seed(spec["seed"])
        start = time.time()
        out = model(sentence, num_frames=round(seconds * 30), num_denoising_steps=spec["steps"], num_samples=spec["takes"], return_numpy=True, progress_bar=lambda x: x)
        times["seconds"][name] = round(time.time() - start, 1)
        print(f"{name}: {spec['takes']} takes of {seconds} s in {times['seconds'][name]} s on {device}", flush=True)
        np.savez(folder / f"{name}.npz", **{k: out[k] for k in ("global_rot_mats", "root_positions", "foot_contacts")})
    (folder / "times.json").write_text(json.dumps(times))


# ---------------------------------------------------------------- the rigged model


class Rig:
    """Joints, weights and points of a GLB written by `rig.py`, turned to face +Z with the floor at 0."""

    def __init__(self, path):
        data = Path(path).read_bytes()
        size = struct.unpack_from("<I", data, 12)[0]
        self.doc = json.loads(data[20 : 20 + size])
        self.bin = bytearray(data[28 + size :])
        skin = self.doc["skins"][0]
        nodes = self.doc["nodes"]
        self.nodes = skin["joints"]
        order = {n: i for i, n in enumerate(self.nodes)}
        above = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
        self.names = [nodes[n]["name"] for n in self.nodes]
        self.parents = np.array([order.get(above.get(n), -1) for n in self.nodes])
        bind = self.read(skin["inverseBindMatrices"]).reshape(-1, 4, 4).astype(float)
        self.joints = -bind[:, 3, :3]  # rig.py writes joints without rotation
        self.home = next(i for i, n in enumerate(nodes) if n.get("name") == "Rig")
        self.extras = nodes[self.home].setdefault("extras", {})
        self.front = np.radians(self.extras.get("front", 0.0))  # degrees around Y from +Z
        points, owner = [], []
        for primitive in self.doc["meshes"][0]["primitives"]:
            a = primitive["attributes"]
            points.append(self.read(a["POSITION"]))
            bone, share = self.read(a["JOINTS_0"]).astype(int), self.read(a["WEIGHTS_0"])
            owner.append(bone[np.arange(len(bone)), share.argmax(1)])
        turn = yaw(np.float64(-self.front))
        self.points, self.owner = np.concatenate(points).astype(float) @ turn.T, np.concatenate(owner)
        self.floor = self.points[:, 1].min()
        self.points[:, 1] -= self.floor
        self.rest = self.joints @ turn.T - [0, self.floor, 0]
        self.where = {n: i for i, n in enumerate(self.names)}
        self.height = self.points[:, 1].max()

    def read(self, index):
        types = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
        accessor = self.doc["accessors"][index]
        kind = np.dtype(types[accessor["componentType"]])
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[accessor["type"]]
        view = self.doc["bufferViews"][accessor["bufferView"]]
        start = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        step = view.get("byteStride") or kind.itemsize * width
        return np.array(np.ndarray((accessor["count"], width), kind, self.bin, start, (step, kind.itemsize)))

    def add(self, values, shape):
        values = np.ascontiguousarray(values, "<f4")
        self.bin += b"\0" * (-len(self.bin) % 4)
        self.doc["bufferViews"].append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": values.nbytes})
        self.bin += values.tobytes()
        accessor = {"bufferView": len(self.doc["bufferViews"]) - 1, "componentType": 5126, "count": len(values), "type": shape}
        if shape == "SCALAR":
            accessor |= {"min": [float(values.min())], "max": [float(values.max())]}
        self.doc["accessors"].append(accessor)
        return len(self.doc["accessors"]) - 1

    def add_clip(self, name, turns, root, fps):
        """`turns` (frames, joints, 3, 3) against the parent, `root` (frames, 3) the place of the first joint; both as the file faces."""
        clock = self.add(np.arange(len(turns))[:, None] / fps, "SCALAR")
        q = quaternions(turns)
        samplers, channels = [], []
        for j, node in enumerate(self.nodes):
            if np.abs(q[..., j, :3]).max() < 1e-4:
                continue  # never moves
            samplers.append({"input": clock, "output": self.add(q[:, j], "VEC4"), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": "rotation"}})
        samplers.append({"input": clock, "output": self.add(root, "VEC3"), "interpolation": "LINEAR"})
        first = int(np.nonzero(self.parents < 0)[0][0])
        channels.append({"sampler": len(samplers) - 1, "target": {"node": self.nodes[first], "path": "translation"}})
        self.doc["animations"] = [a for a in self.doc.get("animations", []) if a["name"] != name]
        self.doc["animations"].append({"name": name, "samplers": samplers, "channels": channels})

    def save(self, path):
        self.bin += b"\0" * (-len(self.bin) % 4)
        self.doc["buffers"] = [{"byteLength": len(self.bin)}]
        text = json.dumps(self.doc, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        head = struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(self.bin))
        Path(path).write_bytes(head + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(self.bin), b"BIN\0") + self.bin)

    def place(self, turns, root):
        """Forward kinematics: rotations in the world and the place of the first joint -> places of all joints."""
        at = np.zeros((len(turns), len(self.rest), 3))
        for j, p in enumerate(self.parents):
            at[:, j] = root if p < 0 else at[:, p] + turns[:, p] @ (self.rest[j] - self.rest[p])
        return at

    def below(self, joint):
        """The joint and everything that hangs on it."""
        inside = np.zeros(len(self.names), bool)
        inside[joint] = True
        for j, p in enumerate(self.parents):
            inside[j] |= p >= 0 and inside[p]
        return inside


# ---------------------------------------------------------------- a clip on the model


def retarget(clip, rig, clear=True, lock=True):
    """Turns of every joint of the rig in the world (frames, joints, 3, 3) and the place of its first joint, facing +Z.

    The rotations of the person are copied joint by joint after the limbs of the model were turned from its own rest pose to the
    T-pose of the clip; the travel is scaled by the length of the legs; then the arms are kept out of a wide body, and the
    legs bend a little so that the soles stand on the floor and do not slide."""
    where, src, rest, n = rig.where, {j: i for i, j in enumerate(JOINTS)}, rig.rest, len(clip["rot"])
    missing = [j for j in ("hips", "head", "upper_arm_L", "upper_arm_R", "thigh_L", "thigh_R", "shin_L", "shin_R", "foot_L", "foot_R") if j not in where]
    if missing:
        raise SystemExit(f"this rig has no {', '.join(missing)}: animate.py needs a biped; see asset_motion.py for the rest")
    loop = clip["info"]["loop"]
    align = np.tile(np.eye(3), (len(rest), 1, 1))
    for s in SIDES:
        for a, b in ((f"upper_arm_{s}", f"forearm_{s}"), (f"forearm_{s}", f"hand_{s}"), (f"thigh_{s}", f"shin_{s}"), (f"shin_{s}", f"foot_{s}")):
            if a in where and b in where:
                align[where[a]] = between(rest[where[b]] - rest[where[a]], clip["rest"][src[b]] - clip["rest"][src[a]])
        if f"hand_{s}" in where:
            align[where[f"hand_{s}"]] = align[where[f"forearm_{s}"]]
        elif f"forearm_{s}" in where:
            align[where[f"forearm_{s}"]] = align[where[f"upper_arm_{s}"]]
    spine = [j for j, name in enumerate(rig.names) if name.startswith("spine_")]
    turns = np.tile(np.eye(3), (n, len(rest), 1, 1))
    lean = rotvec(t(clip["rot"][:, src["hips"]]) @ clip["rot"][:, src["chest"]])
    first = where["hips"]
    for j, p in enumerate(rig.parents):
        name = rig.names[j]
        if name in src:
            turns[:, j] = clip["rot"][:, src[name]] @ align[j]
        elif j in spine:
            turns[:, j] = clip["rot"][:, src["hips"]] @ from_rotvec(lean * (spine.index(j) + 1) / len(spine))
        elif name == "neck_1":
            turns[:, j] = clip["rot"][:, src["neck"]]
        elif p >= 0 and rig.below(first)[j]:
            turns[:, j] = turns[:, p]  # fingers, tail, hat: stiff on their parent

    legs = {s: [where[f"thigh_{s}"], where[f"shin_{s}"], where[f"foot_{s}"]] for s in SIDES}
    long = np.mean([np.linalg.norm(rest[knee] - rest[hip]) + np.linalg.norm(rest[ankle] - rest[knee]) for hip, knee, ankle in legs.values()])
    r = clip["rest"]
    person = np.linalg.norm(r[src["shin_L"]] - r[src["thigh_L"]]) + np.linalg.norm(r[src["foot_L"]] - r[src["shin_L"]])
    scale = long / person
    stand = float(np.percentile(clip["root"][:, 1], 98)) if clip["info"].get("text", "").find("sit") < 0 else 0.95
    stand = min(max(stand, 0.90), 0.97)  # height of the hips of the person when it stands
    hips = clip["root"] * scale
    hips[:, 1] = rest[first, 1] + (clip["root"][:, 1] - stand) * scale
    offset = rest[first] - rest[0] if first else np.zeros(3)
    at = rig.place(turns, hips - offset)
    if clear:
        at = keep_out_of_head(rig, turns, keep_arms_out(rig, turns, at, loop), loop)
    moved = 0.0
    if lock:
        at, moved = plant_feet(rig, clip, turns, at, legs, loop, clip["info"]["travel"] * scale)
    return turns, at[:, 0], scale, moved


def keep_arms_out(rig, turns, at, loop):
    """Opens the arms until elbows, hands and what they hold do not enter the body, which is wider than the one of the clip."""
    where, rest = rig.where, rig.rest
    arms = {s: rig.below(where[f"upper_arm_{s}"]) for s in SIDES}
    chest = max([j for j, n in enumerate(rig.names) if n.startswith("spine_")] or [where["hips"]])
    trunk = np.isin(rig.owner, [j for j, n in enumerate(rig.names) if n == "hips" or n.startswith(("spine_", "thigh_"))])
    body, H = rig.points[trunk], rig.height
    bins = np.clip((rig.points[:, 1] / H * 24).astype(int), 0, 23)
    half = np.array([np.percentile(np.abs(body[bins[trunk] == b, 0]), 97) if (bins[trunk] == b).sum() > 5 else 0 for b in range(24)])
    deep = np.array([np.percentile(np.abs(body[bins[trunk] == b, 2]), 97) if (bins[trunk] == b).sum() > 5 else 0 for b in range(24)])
    for s, sign in (("L", 1), ("R", -1)):
        chain = [where[k] for k in (f"forearm_{s}", f"hand_{s}") if k in where]
        mine = arms[s] & (np.arange(len(rest)) != where[f"upper_arm_{s}"])
        skin = np.isin(rig.owner, np.nonzero(mine)[0])
        bones = rest[chain]
        thick = np.percentile(np.linalg.norm(rig.points[skin][:, None] - bones[None], axis=2).min(1), 40) if skin.sum() > 20 and chain else 0
        pivot = at[:, where[f"upper_arm_{s}"]]
        frame = turns[:, chest]
        best = None
        for axis in (np.array([0, 0, sign]), np.array([0, 0.9 * sign, 0.44 * sign])):  # opens sideways, or swings outwards a hand held in front
            need, done = np.zeros(len(turns)), np.zeros(len(turns), bool)
            for degrees in range(0, 75, 3):
                spin = from_rotvec(frame @ (np.radians(degrees) * axis))
                hit = np.zeros(len(turns), bool)
                tips = [at[:, j] for j in chain] + [(at[:, a] + at[:, b]) / 2 for a, b in zip(chain, chain[1:])]
                for tip in tips:
                    local = np.einsum("nab,nb->na", spin, tip - pivot) + pivot - at[:, chest]
                    local = np.einsum("nba,nb->na", frame, local) + rest[chest]
                    b = np.clip((local[:, 1] / H * 24).astype(int), 0, 23)
                    a, c = half[b] + thick, deep[b] + thick
                    hit |= (np.minimum(local[:, 0] * sign, a) / np.maximum(a, 1e-6)) ** 2 * (local[:, 0] * sign > 0) + (local[:, 2] / np.maximum(c, 1e-6)) ** 2 < 0.95
                need[~done & ~hit] = np.radians(degrees)
                done |= ~hit
            need[~done] = np.radians(45)
            cost = need.mean() + (~done).mean() * 2
            if best is None or cost < 0.8 * best[0]:
                best = (cost, need, axis)
        _, need, axis = best
        from scipy.ndimage import maximum_filter1d

        need = smooth(maximum_filter1d(need, 7, mode="wrap" if loop else "nearest"), 3, loop)
        spin = from_rotvec(np.einsum("nab,b->na", frame, axis) * need[:, None])
        turns[:, arms[s]] = spin[:, None] @ turns[:, arms[s]]
    return rig.place(turns, at[:, 0])


def keep_out_of_head(rig, turns, at, loop):
    """A big head and short arms: a hand that waves next to the ear of a person would be inside the head. Opens the elbow and turns the
    arm outwards, only as much and as long as needed."""
    from scipy.ndimage import maximum_filter1d

    where, rest = rig.where, rig.rest
    head = where["head"]
    skin = rig.points[np.isin(rig.owner, np.nonzero(rig.below(head))[0])]
    if len(skin) < 20:
        return at
    lo, hi = np.percentile(skin, 2, axis=0), np.percentile(skin, 98, axis=0)
    middle, half = (lo + hi) / 2, (hi - lo) / 2
    for s, sign in (("L", 1), ("R", -1)):
        if f"hand_{s}" not in where or f"forearm_{s}" not in where:
            continue
        a, b, c = where[f"upper_arm_{s}"], where[f"forearm_{s}"], where[f"hand_{s}"]
        arm, fore, palm = rig.below(a), rig.below(b), rig.points[np.isin(rig.owner, np.nonzero(rig.below(c))[0])]
        reach = np.percentile(np.linalg.norm(palm - rest[c], axis=1), 90) if len(palm) > 20 else 0.03 * rig.height
        size = half + 0.45 * reach

        def moved(amount, way):
            """Shoulder turn, elbow turn and the places of the elbow, wrist and fingers for a share (frames,) of a correction."""
            roll, swing, open_ = way
            frame = turns[:, max(rig.parents[a], 0)]
            shoulder = from_rotvec(np.einsum("nab,b->na", frame, [0, np.radians(swing) * sign, np.radians(roll) * sign]) * amount[:, None])
            upper, lower = at[:, b] - at[:, a], at[:, c] - at[:, b]
            elbow = from_rotvec(rotvec(between(lower, upper)) * (open_ * amount)[:, None])
            up, low = np.einsum("nab,nb->na", shoulder, upper), np.einsum("nab,nb->na", shoulder @ elbow, lower)
            tip = low * reach / max(np.linalg.norm(rest[c] - rest[b]), 1e-6)
            wrist = at[:, a] + up + low
            return shoulder, elbow, (wrist - low / 2, wrist, wrist + 0.6 * tip)

        def inside(places):
            hit = np.zeros(len(turns), bool)
            for p in places:
                local = np.einsum("nba,nb->na", turns[:, head], p - at[:, head]) + rest[head] - middle
                hit |= ((local / size) ** 2).sum(1) < 1
            return hit

        best = None
        for way in ((0, 0, 1), (0, 60, 0.6), (45, 40, 0.8), (-45, 40, 0.8), (-60, 0, 0.5), (80, 0, 0.9)):
            need, todo = np.zeros(len(turns)), np.ones(len(turns), bool)
            for amount in np.linspace(0, 1, 13):
                clear = todo & ~inside(moved(np.full(len(turns), amount), way)[2])
                need[clear], todo[clear] = amount, False
            need[todo] = 1
            cost = need.mean() * (abs(way[0]) + abs(way[1]) + 60 * way[2]) / 100 + 4 * todo.mean()
            if best is None or cost < best[0]:
                best = (cost, need, way)
        _, need, way = best
        if need.max() == 0:
            continue
        need = smooth(maximum_filter1d(need, 9, mode="wrap" if loop else "nearest"), 4, loop)
        shoulder, elbow, _ = moved(need, way)
        turns[:, arm & ~fore] = shoulder[:, None] @ turns[:, arm & ~fore]
        turns[:, fore] = (shoulder @ elbow)[:, None] @ turns[:, fore]
        at = rig.place(turns, at[:, 0])
    return at


def soles(rig, side):
    """Heel and toe of the sole, against the ankle, in the rest pose."""
    foot = rig.where[f"foot_{side}"]
    skin = rig.points[np.isin(rig.owner, np.nonzero(rig.below(foot))[0])]
    if len(skin) < 10:
        skin = rig.points[np.linalg.norm(rig.points[:, [0, 2]] - rig.rest[foot, [0, 2]], axis=1) < 0.08 * rig.height]
    low = skin[skin[:, 1] < skin[:, 1].min() + 0.03 * rig.height]
    x = np.median(low[:, 0])
    return np.array([[x, low[:, 1].min(), z] for z in (np.percentile(low[:, 2], 4), np.percentile(low[:, 2], 96))]) - rig.rest[foot]


def plant_feet(rig, clip, turns, at, legs, loop, travel):
    n, worst = len(turns), 0.0
    wanted, excess = {}, np.zeros(n)
    ahead = np.array([0, 0, travel])
    for i, (s, (hip, knee, ankle)) in enumerate(legs.items()):
        sole = np.einsum("nab,kb->nka", turns[:, ankle], soles(rig, s)) + at[:, None, ankle]
        low = sole[:, :, 1].argmin(1)
        down = clip["contact"][:, i].copy()
        shift = np.zeros((n, 3))
        laps = 3 if loop else 1  # a loop has no beginning: go round until the correction repeats
        held = np.zeros(3)
        rows = []
        for f in range(laps * n):
            now, before = f % n, (f - 1) % n
            if f and (loop or now):
                step = sole[now, low[now]] - sole[before, low[now]] + (ahead if now == 0 else 0)
                held = held - step * [1, 0, 1] if down[now] and down[before] else held * 0.8
            rows.append(held.copy())
        shift = np.array(rows[-n:])
        shift[:, [0, 2]] = smooth(shift[:, [0, 2]], 1.0, loop)
        reach = 0.12 * rig.height
        shift *= np.minimum(1, reach / np.maximum(np.linalg.norm(shift, axis=1, keepdims=True), 1e-9))
        lowest = sole[:, :, 1].min(1)
        weight = smooth(down.astype(float), 1.2, loop)
        shift[:, 1] = np.where(lowest < 0, -lowest, -lowest * weight)
        shift[:, 1] = np.maximum(smooth(shift[:, 1], 0.8, loop), -lowest)
        wanted[s] = at[:, ankle] + shift
        worst = max(worst, float(np.linalg.norm(shift, axis=1).max() / rig.height))
        length = np.linalg.norm(rig.rest[knee] - rig.rest[hip]) + np.linalg.norm(rig.rest[ankle] - rig.rest[knee])
        far = np.linalg.norm(wanted[s] - at[:, hip], axis=1)
        excess = np.maximum(excess, np.where(weight > 0.3, far - 0.995 * length, 0))
    root = at[:, 0].copy()
    root[:, 1] -= smooth(np.maximum(excess, 0), 2, loop)
    at = rig.place(turns, root)
    for s, (hip, knee, ankle) in legs.items():
        a, b = np.linalg.norm(rig.rest[knee] - rig.rest[hip]), np.linalg.norm(rig.rest[ankle] - rig.rest[knee])
        H, K, A = at[:, hip], at[:, knee], at[:, ankle]
        line = wanted[s] - H
        d = np.clip(np.linalg.norm(line, axis=1), abs(a - b) * 1.02 + 1e-6, (a + b) * 0.9995)[:, None]
        line /= np.maximum(np.linalg.norm(line, axis=1, keepdims=True), 1e-9)
        bend = K - H
        front = turns[:, rig.where["hips"]] @ np.array([0, 0, 1.0])
        bend = bend - np.sum(bend * line, 1, keepdims=True) * line
        bend += (front - np.sum(front * line, 1, keepdims=True) * line) * 0.05 * a  # a straight leg bends forward
        bend /= np.maximum(np.linalg.norm(bend, axis=1, keepdims=True), 1e-9)
        along = (a * a - b * b + d * d) / (2 * d)
        knee_new = H + along * line + np.sqrt(np.maximum(a * a - along**2, 0)) * bend
        foot_new = H + d * line
        up, down = between(K - H, knee_new - H), between(A - K, foot_new - knee_new)
        leg, shin, foot = rig.below(hip), rig.below(knee), rig.below(ankle)
        turns[:, leg & ~shin] = up[:, None] @ turns[:, leg & ~shin]
        turns[:, shin & ~foot] = down[:, None] @ turns[:, shin & ~foot]
    return rig.place(turns, root), worst


def put(rig, name, clip, **options):
    """Writes the clip into the file under this name and returns what the player needs to know."""
    turns, root, scale, moved = retarget(clip, rig, **options)
    fps, n, info = clip["info"]["fps"], len(turns), clip["info"]
    travel = info["travel"] * scale
    root = root.copy()
    root[:, 2] -= np.arange(n) / n * travel
    if info["loop"]:  # the seam is written out: the last key is the first one
        turns, root = np.concatenate([turns, turns[:1]]), np.concatenate([root, root[:1]])
    turn = yaw(np.float64(rig.front))
    world = turn @ turns @ turn.T
    root = (root + [0, rig.floor, 0]) @ turn.T
    local = world.copy()
    for j, p in enumerate(rig.parents):
        if p >= 0:
            local[:, j] = t(world[:, p]) @ world[:, j]
    rig.add_clip(name, local, root, fps)
    seconds = (len(turns) - 1) / fps
    record = {"seconds": round(seconds, 3), "fps": fps, "loop": info["loop"], "speed": round(travel / (n / fps), 4)}
    rig.extras.setdefault("clips", {})[name] = record
    return {**record, "foot_shift": round(moved, 3), **{k: info[k] for k in ("source", "text", "steps", "seed", "take", "gap", "slide", "shake") if k in info}}


def choose(name, takes, loop):
    """All the takes, cut as a loop or as a single action, the best first."""
    found = []
    for i, take in enumerate(takes):
        clip = close_loop(take, PHRASE.get(name, 0.7 if re.search(r"walk|run|jog|step|sneak|march", take["info"]["text"]) else 2)) if loop else single_shot(take)
        clip["info"]["take"] = i
        found.append((score(clip), i, clip))
    return [clip for *_, clip in sorted(found, key=lambda f: f[:2])]


def _known(word, shelf=()):
    """The name of the clip for "walks", "waving", "dance"; None when there is none."""
    word = re.sub(r"^(a|the)\s+\w+\s+", "", word.strip().lower()).replace(" ", "_")
    root = re.sub(r"(ing|s)$", "", word)
    return next((n for w in (word, root, root + "e", root[:-1], re.sub(r"e$", "", root)) for n in (*shelf, *USUAL) if n == w), None)


def parse(text, shelf=()):
    """`walk; wave=A person waves.:4` -> {name: (sentence or None, seconds, loop)}."""
    wanted, items = {}, []
    for item in filter(None, (i.strip() for i in text.split(";"))):
        parts = [_known(p, shelf) for p in re.split(r",\s*(?:and\s+|then\s+)?|\s+and\s+|\s+then\s+", item)] if "=" not in item else [None]
        items += parts if all(parts) else [item]  # "walks and waves" -> the clips walk and wave
    for item in items:
        name, _, sentence = item.rpartition("=") if "=" in item else ("", "", item)
        if re.fullmatch(r"[a-z_0-9]+", sentence):
            name, sentence = name or sentence, sentence if name else None
        length = re.search(r":(\d+(\.\d+)?)$", sentence or "")
        seconds = float(length[1]) if length else None
        sentence = sentence[: length.start()] if length else sentence
        if sentence in shelf:  # wave=wave_3: another take under the usual name
            wanted[name] = (sentence, 0, False, True)
            continue
        name = (name or "_".join([w for w in re.findall(r"[a-z]+", sentence.lower()) if w not in {"a", "an", "the", "person", "and", "in", "with"}][:3])).strip()
        usual = USUAL.get(name, (None, 5, bool(re.search(r"walk|run|jog|danc|step|march|swim|clap|sway", sentence or ""))))
        if sentence and not re.match(r"(a|an|the|someone)\b", sentence, re.I):
            sentence = f"A person {sentence}"  # what the model was trained on
        wanted[name] = (sentence or usual[0], min(seconds or usual[1], 10), usual[2], sentence is None)
        if wanted[name][0] is None and name not in shelf:
            raise SystemExit(f"no clip and no sentence for {name!r}; known: {', '.join(USUAL)}")
    return wanted


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--asset", nargs="*", default=[], help="rigged.glb of rig.py; several get the same clips, each in its own folder")
    parser.add_argument("--motion", default="idle; walk; wave; jump", help="see above")
    parser.add_argument("--out", required=False, help="folder")
    parser.add_argument("--library", help="clips.npz or a folder of clips: what is found there needs no model; clips.npz next to this file by default")
    parser.add_argument("--loop", default="", help="names that must loop, separated by commas; --once: names that must not")
    parser.add_argument("--once", default="")
    parser.add_argument("--takes", type=int, default=4)
    parser.add_argument("--steps", type=int, default=50)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--generate", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.generate:
        return run_model(args.generate)
    begin, out = time.time(), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    beside = Path(__file__).with_name("clips.npz")
    shelf = load_clips(args.library or beside) if args.library or beside.exists() else {}
    wanted = parse("; ".join(shelf or USUAL) if args.motion == "all" else args.motion, shelf)
    for name in wanted:
        looping = wanted[name][2] and name not in args.once.split(",") or name in args.loop.split(",")
        wanted[name] = (*wanted[name][:2], looping, wanted[name][3])
    clips = {name: shelf[w[0] if w[0] in shelf else name] for name, w in wanted.items() if w[3] and (name in shelf or w[0] in shelf)}
    missing, times = {name: w[:3] for name, w in wanted.items() if name not in clips}, None
    if missing:
        made, times = generate(missing, args.takes, args.steps, args.seed)
        for name, takes in made.items():
            clips[name], *others = ranked = choose(name, takes, missing[name][2])
            for part, content in (("clips", {name: clips[name]}), ("takes", {f"{name}_{i + 1}": c for i, c in enumerate(ranked)} if others else {})):
                (out / part).mkdir(exist_ok=True)
                if content:
                    save_library(out / part / f"{name}.npz", content)
    for asset in args.asset:
        start = time.time()
        folder = out if len(args.asset) == 1 else out / Path(asset).parent.name
        folder.mkdir(parents=True, exist_ok=True)
        rig = Rig(asset)
        record = {name: put(rig, name, clips[name]) for name in wanted}
        rig.save(folder / "animated.glb")
        (folder / "clips.json").write_text(json.dumps(dict(asset=str(asset), clips=record, model=times), indent=1))
        print(f"{folder / 'animated.glb'}: {', '.join(record)} in {time.time() - start:.1f} s", flush=True)
    print(f"done in {time.time() - begin:.0f} s", flush=True)


if __name__ == "__main__":
    main()
