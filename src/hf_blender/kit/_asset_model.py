"""Part of kit.asset: a GLB as arrays (joints, clips, motion per frame), and the keyframes written from them."""

import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

from ._asset_math import about, apply, frame_rate, inv, mix, mul, smooth, unit, yawed

MARGIN = 30  # frames written before and after the scene: transitions of a film, motion blur
SIDES = ("L", "R")


class Model:
    """What `load` returns. `root` is an empty on the floor under the model.

    names, rest, parents: the joints, in metres, model facing -Y with its left at +X. clips: {name: dict}.
    turn (frames, joints, wxyz), slide (frames, 3), place (frames, 3), yaw, lean (frames, 2), scale (frames, 3): its motion.
    free (frames, joints, 3): only for files whose joints also travel (those of animate_video.py), else None.
    """

    def frame(self, number):
        return int(np.clip(round(number) - self.start, 0, self.count - 1))

    @property
    def frames(self):
        return np.arange(self.start, self.start + self.count)

    def span(self, first, last):
        """What was asked, or everything: the scene and the frames around it."""
        return self.start if first is None else first, self.start + self.count - 1 if last is None else last

    def window(self, first, last, ease=0):
        """Weight of an action per frame: 0 outside of first..last, softened over `ease` frames on both sides."""
        first, last = self.span(first, last)
        f = self.frames
        if not ease:
            return ((f >= first) & (f <= last)).astype(float)
        return smooth((f - first) / ease) * smooth((last - f) / ease)


def load(path, height=None, at=(0, 0, 0), facing=0.0, size=None, front=None, name=None):
    """A GLB on the floor at `at`, `height` metres high (1 by default); or `size`: its longest side, for what is long and low.
    `facing`: 0 looks at -Y, where the camera usually is, 90 at +X (degrees).

    `front`: where the model looks inside its own file, in degrees around the vertical from +Z of glTF, when the file does not say
    it or is wrong: try 90, 180, 270."""
    path = Path(path)
    if path.is_dir():  # ctx.asset("lamp") in a film is the folder of the asset
        path /= f"{path.name}.glb"
    if not path.is_file():
        raise FileNotFoundError(f"no model at {path}")
    scene = bpy.context.scene
    before = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before[0]]
    actions = [a for a in bpy.data.actions if a not in before[1]]
    arm = next((o for o in new if o.type == "ARMATURE"), None)
    if arm:
        shapes = {b.custom_shape for b in arm.pose.bones if b.custom_shape}
        for bone in arm.pose.bones:
            bone.custom_shape = None
        for shape in shapes:
            new.remove(shape)
            bpy.data.objects.remove(shape)
    model = Model()
    model.name = name or path.stem
    model.rig, model.meshes = arm, [o for o in new if o.type == "MESH"]
    info = {k: v for o in new for k, v in o.items()}
    front = float(info.get("front", 0.0) if front is None else front)
    model.kind = info.get("kind", "")
    raw = _read_clips(model, actions) if arm else {}
    for obj in new:
        if obj.animation_data:
            obj.animation_data_clear()
    if arm:
        for bone in arm.pose.bones:
            bone.rotation_mode = "QUATERNION"
            bone.matrix_basis.identity()
    bpy.context.view_layer.update()
    points = points_of(model.meshes)
    lo, hi = points.min(0), points.max(0)
    size = size / (hi - lo).max() if size else (height or 1.0) / (hi[2] - lo[2])
    height = size * (hi[2] - lo[2])
    root = bpy.data.objects.new(f"{model.name} root", None)
    root.empty_display_size = 0.2 * height
    scene.collection.objects.link(root)
    middle = (lo + hi) / 2
    fit = Matrix.Rotation(-math.radians(front), 4, "Z") @ Matrix.Scale(size, 4) @ Matrix.Translation((-middle[0], -middle[1], -lo[2]))
    for obj in new:
        if obj.parent is None:
            obj.parent, obj.matrix_world = root, fit @ obj.matrix_world
    bpy.context.view_layer.update()
    model.root, model.height, model.size = root, height, size
    model.first, model.last = scene.frame_start, scene.frame_end
    model.start = scene.frame_start - MARGIN
    model.count = scene.frame_end - scene.frame_start + 1 + 2 * MARGIN
    model.place = np.tile(np.array([*at, 0.0][:3], float), (model.count, 1))
    model.yaw, model.lean = np.full(model.count, math.radians(facing)), np.zeros((model.count, 2))
    model.scale = np.ones((model.count, 3))
    read_joints(model)
    clips = info.get("clips", {})
    model.clips, model.moved = {}, False
    for key, clip in raw.items():
        known = dict(clips[key]) if key in clips else {"loop": True, "speed": 0.0}
        to_model = model.to_model
        model.clips[key] = {
            "turn": mul(mul(to_model, clip["turn"]), inv(to_model)), "slide": apply(to_model, clip["slide"]) * model.unit,
            "free": None if clip["free"] is None else apply(to_model, clip["free"]) * model.unit,
            "fps": clip["fps"], "loop": bool(known.get("loop", True)), "speed": float(known.get("speed", 0)) * size,
        }  # fmt: skip
    write(model)
    return model


def read_joints(model):
    """Names, parents and rest places of the joints; and the change from the axes of the armature to those of the model."""
    arm = model.rig
    model.names, model.parents, model.rest = [], np.zeros(0, int), np.zeros((0, 3))
    if arm:
        bones = list(arm.data.bones)  # parents come first
        model.names = [b.name for b in bones]
        model.parents = np.array([model.names.index(b.parent.name) if b.parent else -1 for b in bones])
        world = model.root.matrix_world.inverted() @ arm.matrix_world
        model.rest = np.array([world @ b.head_local for b in bones])
        model.unit = world.to_scale()[0]
        model.to_model = np.array(world.to_quaternion())
        model.bone_axes = np.array([b.matrix_local.to_quaternion() for b in bones])
    model.at = {n: i for i, n in enumerate(model.names)}
    model.turn = np.zeros((model.count, len(model.names), 4))
    model.turn[..., 0] = 1
    model.slide = np.zeros((model.count, 3))
    model.free = None


def points_of(meshes):
    out = []
    for obj in meshes:
        co = np.empty(len(obj.data.vertices) * 3, np.float32)
        obj.data.vertices.foreach_get("co", co)
        m = np.array(obj.matrix_world)
        out.append(co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
    return np.concatenate(out)


def places(model):
    """Where the points of the model are at the current frame, as it is seen: (n, 3), in the world."""
    graph, out = bpy.context.evaluated_depsgraph_get(), []
    for obj in model.meshes:
        seen = obj.evaluated_get(graph)
        co = np.empty(len(seen.data.vertices) * 3, np.float32)
        seen.data.vertices.foreach_get("co", co)
        m = np.array(seen.matrix_world)
        out.append(co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3])
    return np.concatenate(out)


def _read_clips(model, actions):
    """The clips of the file as arrays: rotation of every joint against its parent, in the axes of the armature."""
    arm, fps, found = model.rig, bpy.context.scene.render.fps / bpy.context.scene.render.fps_base, {}
    bones = list(arm.data.bones)
    axes = np.array([b.matrix_local.to_quaternion() for b in bones])
    tracks = [(t.name, s.action, s.action_slot) for t in (arm.animation_data.nla_tracks if arm.animation_data else []) for s in t.strips]
    for title, action, slot in tracks:
        curves = {}
        for layer in action.layers:
            for strip in layer.strips:
                bag = strip.channelbag(slot)
                for curve in bag.fcurves if bag else []:
                    curves[(curve.data_path, curve.array_index)] = curve
        if not curves:
            continue
        lo, hi = action.frame_range
        rate = 30.0
        count = max(2, round((hi - lo) / fps * rate) + 1)
        times = lo + np.arange(count) * fps / rate
        turn, slide, free = np.zeros((count, len(bones), 4)), np.zeros((count, 3)), np.zeros((count, len(bones), 3))
        turn[..., 0] = 1
        for j, bone in enumerate(bones):
            path = f'pose.bones["{bone.name}"].'
            basis = np.zeros((count, 4))
            for i in range(4):
                curve = curves.get((path + "rotation_quaternion", i))
                basis[:, i] = _sample(curve, times) if curve else (i == 0)
            turn[:, j] = mul(mul(axes[j], unit(basis)), inv(axes[j]))
            place = np.stack([_sample(c, times) if (c := curves.get((path + "location", i))) else np.zeros(count) for i in range(3)], -1)
            if bone.parent is None:
                slide += apply(axes[j], place)
            else:
                free[:, j] = apply(axes[j], place)
        size = max(np.ptp([b.head_local for b in bones], axis=0).max(), 1e-9)
        found[title] = {"turn": turn, "slide": slide, "free": free if np.abs(free).max() > 1e-3 * size else None, "fps": rate}
    for action in actions:
        action.use_fake_user = False
    return found


def _sample(curve, times):
    co = np.empty(len(curve.keyframe_points) * 2, np.float32)
    curve.keyframe_points.foreach_get("co", co)
    return np.interp(times, co[::2], co[1::2])


def pose(model, turn=None, slide=None):
    """Forward kinematics: (rotation of every joint, place of every joint), both in the space of the model."""
    turn = model.turn if turn is None else turn
    slide = model.slide if slide is None else slide
    whole, place = np.empty_like(turn), np.empty((*turn.shape[:2], 3))
    for j, p in enumerate(model.parents):
        if p < 0:
            whole[:, j], place[:, j] = turn[:, j], model.rest[j] + slide
        else:
            whole[:, j] = mul(whole[:, p], turn[:, j])
            own = 0 if model.free is None else model.free[:, j]
            place[:, j] = place[:, p] + apply(whole[:, p], model.rest[j] - model.rest[p] + own)
    return whole, place


def write(model):
    """Writes the motion as keyframes, one per frame. Every function that moves a model ends with it."""
    frames = model.frames.astype(np.float32)
    root = model.root
    root.rotation_mode = "QUATERNION"
    whole = mul(yawed(model.yaw), mul(about((1, 0, 0), model.lean[:, 0]), about((0, 1, 0), model.lean[:, 1])))
    write_keys(root, "location", frames, model.place)
    write_keys(root, "rotation_quaternion", frames, _same_side(whole))
    write_keys(root, "scale", frames, model.scale)
    if not model.rig:
        return
    back = inv(model.to_model)
    for j, name in enumerate(model.names):
        q = mul(mul(back, model.turn[:, j]), model.to_model)  # axes of the armature
        q = mul(mul(inv(model.bone_axes[j]), q), model.bone_axes[j])  # axes of the bone
        if np.abs(q[:, 1:]).max() > 1e-5:
            write_keys(model.rig, f'pose.bones["{name}"].rotation_quaternion', frames, _same_side(q))
        if model.parents[j] < 0 and np.abs(model.slide).max() > 1e-6:
            local = apply(inv(model.bone_axes[j]), apply(back, model.slide) / model.unit)
            write_keys(model.rig, f'pose.bones["{name}"].location', frames, local)
        elif model.free is not None and np.abs(model.free[:, j]).max() > 1e-6:
            local = apply(inv(model.bone_axes[j]), apply(back, model.free[:, j]) / model.unit)
            write_keys(model.rig, f'pose.bones["{name}"].location', frames, local)


def _same_side(q):
    q = q.copy()
    flip = np.cumprod(np.where(np.sum(q[1:] * q[:-1], -1) < 0, -1, 1))
    q[1:] *= flip[:, None]
    return q


def write_keys(block, path, frames, values):
    data = block.animation_data or block.animation_data_create()
    if not data.action:
        data.action = bpy.data.actions.new(f"{block.name} motion")
    for index in range(values.shape[1]):
        curve = data.action.fcurve_ensure_for_datablock(block, path, index=index)
        points = curve.keyframe_points
        if len(points) != len(frames):
            points.clear()
            points.add(len(frames))
            points.foreach_set("interpolation", [1] * len(frames))  # 1 is LINEAR
        points.foreach_set("co", np.column_stack([frames, values[:, index]]).astype(np.float32).ravel())
        curve.update()


def sample(clip, seconds):
    """The pose of a clip at these times, (turn, slide): goes round if it is a loop, else holds its last pose."""
    a, share = _when(clip, seconds)
    return mix(clip["turn"][a], clip["turn"][a + 1], share[..., None]), clip["slide"][a] * (1 - share) + clip["slide"][a + 1] * share


def _when(clip, seconds):
    count, x = len(clip["turn"]), np.asarray(seconds, float) * clip["fps"]
    x = np.mod(x, count - 1) if clip["loop"] else np.clip(x, 0, count - 1)
    a = np.minimum(x.astype(int), count - 2)
    return a, (x - a)[:, None]


def _blend_free(model, clip, seconds, weight):
    """The same for joints that travel."""
    if clip["free"] is None and model.free is None:
        return
    if model.free is None:
        model.free = np.zeros((model.count, len(model.names), 3))
    a, share = _when(clip, seconds)
    free = 0 if clip["free"] is None else clip["free"][a] * (1 - share[..., None]) + clip["free"][a + 1] * share[..., None]
    model.free += (free - model.free) * weight[:, None, None]


def _clip(model, name):
    if name not in model.clips:
        raise KeyError(f"{model.name} has no clip {name!r}; it has: {', '.join(model.clips) or 'none'} (hf blender asset animate adds some)")
    return model.clips[name]


def play(model, plan, last=None, blend=8, rest="idle"):
    """`"dance"`, or clips one after the other, melted into each other over `blend` frames: `[(101, "idle"), (160, "wave"), (240, "dance", 1.2)]`,
    the third value is a speed. A clip that plays once is followed by `rest`, when the model has it. Returns the last frame."""
    steps, moving = [], bool(np.abs(model.turn[..., 1:]).max(initial=0) > 1e-6)
    plan = [(model.first, plan)] if isinstance(plan, str) else plan
    plan = [(f, _clip(model, n), *(more or [1.0])) for f, n, *more in plan]
    for i, (frame, clip, speed) in enumerate(plan):
        steps.append((frame, clip, speed))
        ends = frame + (len(clip["turn"]) - 1) / clip["fps"] / speed * frame_rate()
        limit = plan[i + 1][0] if i + 1 < len(plan) else math.inf
        if not clip["loop"] and rest in model.clips and ends < limit:
            steps.append((ends - blend, model.clips[rest], 1.0))
    last = model.span(None, last)[1]
    f = model.frames
    for i, (frame, clip, speed) in enumerate(steps):
        turn, slide = sample(clip, (f - frame) / frame_rate() * speed)
        weight = smooth((f - frame) / blend) if i or moving else np.ones(model.count)  # nothing before: its first pose holds
        weight = weight * (f <= last)
        model.turn = mix(model.turn, turn, weight[:, None, None])
        model.slide += (slide - model.slide) * weight[:, None]
        _blend_free(model, clip, (f - frame) / frame_rate() * speed, weight)
    model.moved = True
    write(model)
    return int(last)


def since(model, first):
    """The frames that an action may set: from its first one; also those before when it is the first action, or starts with the scene."""
    active = model.frames >= first if model.moved and first > model.first else np.ones(model.count, bool)
    model.moved = True
    return active
