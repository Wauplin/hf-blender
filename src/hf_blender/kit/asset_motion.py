"""Generated 3D models that move: the clips of a rigged file, steps that follow a path, and motion made in code.

    robot = asset_motion.load("robot/animated.glb", height=1.2)              # on the floor, facing -Y, clips read
    asset_motion.play(robot, [(101, "idle"), (150, "wave")])                 # goes back to idle by itself
    asset_motion.walk(robot, [(0, 0), (2, -1), (4, -1)], 260)                # feet do not slide; returns the last frame

    fox = asset_motion.load("fox/rigged.glb", height=0.8)                    # a skeleton without clips is enough for:
    asset_motion.walk(fox, [(-2, 0), (2, 0)], 101, 200, gait="trot")         # steps computed on the path, 2, 4 or more legs
    asset_motion.springs(fox)                                                # tail and ears follow with a delay

    fish = asset_motion.load("fish.glb", height=0.4)                         # no skeleton at all: a simple one is made here
    asset_motion.rig(fish, "long")                                           # or "up", "wings", "wheels"
    asset_motion.swim(fish, 101, 340)

    box = asset_motion.load("toaster.glb")                                   # and what needs no skeleton
    asset_motion.hop(box, [(101, (0, 0)), (125, (1, 0)), (149, (2, 0))])     # squash, stretch, land
    asset_motion.groove(box, beats=[101, 115, 130], last=200)                # moves to the beats of a song

Every function adds to the motion of the model between two frames and writes plain keyframes, one per frame: any frame can be
rendered alone, on any machine, with motion blur. Call `load` after the frame range of the scene is set.
Files of `rig.py` and `animate.py` know the names of their bones, where the model looks and the speed of its clips; with other
files only the parts that need no names work, unless their bones are named like ours. Needs bpy and numpy, nothing else.
"""

import math
from pathlib import Path

import bpy
import numpy as np

SIDES = ("L", "R")
MARGIN = 3  # frames written before and after the scene, for motion blur


# ---------------------------------------------------------------- rotations: arrays of quaternions (w, x, y, z)


def _mul(a, b):
    aw, ax, ay, az = np.moveaxis(np.asarray(a, float), -1, 0)
    bw, bx, by, bz = np.moveaxis(np.asarray(b, float), -1, 0)
    return np.stack([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw], -1)  # fmt: skip


def _inv(q):
    return np.asarray(q) * [1, -1, -1, -1]


def _turn(axis, angle):
    """Rotation by `angle` (radians, may be an array) around an axis."""
    axis, angle = np.asarray(axis, float), np.asarray(angle, float)
    axis = axis / np.maximum(np.linalg.norm(axis, axis=-1, keepdims=True), 1e-12)
    return np.concatenate([np.cos(angle / 2)[..., None], np.sin(angle / 2)[..., None] * axis * np.ones((*angle.shape, 1))], -1)


def _apply(q, v):
    u, w = q[..., 1:], q[..., :1]
    twice = 2 * np.cross(u, v)
    return v + w * twice + np.cross(u, twice)


def _between(a, b):
    """The smallest rotation from the directions a to the directions b."""
    a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)
    b = b / np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1e-12)
    q = np.concatenate([1 + np.sum(a * b, -1, keepdims=True), np.cross(a, b)], -1)
    q[q[..., 0] < 1e-6] = (0, 0, 0, 1)
    return _unit(q)


def _unit(q):
    return q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)


def _mix(a, b, weight):
    """From a to b, the short way."""
    b = np.where(np.sum(a * b, -1, keepdims=True) < 0, -b, b)
    return _unit(a + (b - a) * weight)


def _smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _blur(values, radius):
    """A soft moving average over the frames."""
    if radius < 1:
        return values
    kernel = np.hanning(2 * radius + 3)[1:-1]
    padded = np.concatenate([np.repeat(values[:1], radius, 0), values, np.repeat(values[-1:], radius, 0)])
    flat = padded.reshape(len(padded), -1)
    done = np.stack([np.convolve(c, kernel / kernel.sum(), "valid") for c in flat.T], -1)
    return done.reshape(values.shape)


# ---------------------------------------------------------------- the model


class Model:
    """What `load` returns. `root` is an empty on the floor under the model: put it where you like, before you add motion.

    names, rest, parents: the joints, in metres, model facing -Y with its left at +X. clips: {name: dict}.
    turn (frames, joints, wxyz), slide (frames, 3), place (frames, 3), yaw, lean (frames, 2), scale (frames, 3): its motion.
    free (frames, joints, 3): only for files whose joints also travel (those of animate_video.py), else None.
    """

    def frame(self, number):
        return int(np.clip(round(number) - self.start, 0, self.count - 1))

    @property
    def frames(self):
        return np.arange(self.start, self.start + self.count)

    def window(self, first, last, ease=0):
        """Weight of an action per frame: 0 outside of first..last, softened over `ease` frames on both sides."""
        f = self.frames
        if not ease:
            return ((f >= first) & (f <= last)).astype(float)
        return _smooth((f - first) / ease) * _smooth((last - f) / ease)


def load(path, height=1.0, at=(0, 0, 0), facing=0.0, front=None, name=None):
    """A GLB on the floor at `at`, `height` metres high. `facing`: 0 looks at -Y, 90 at +X (degrees).

    `front`: where the model looks inside its own file, in degrees around the vertical from +Z of glTF. Files of rig.py know it;
    for the others the usual +Z is assumed."""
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
    model.name = name or Path(path).stem
    model.rig, model.meshes = arm, [o for o in new if o.type == "MESH"]
    info = {k: v for o in new for k, v in o.items()} if arm else {}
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
    points = _points(model.meshes)
    lo, hi = points.min(0), points.max(0)
    size = height / (hi[2] - lo[2])
    root = bpy.data.objects.new(f"{model.name} root", None)
    root.empty_display_size = 0.2 * height
    scene.collection.objects.link(root)
    from mathutils import Matrix

    middle = (lo + hi) / 2
    fit = Matrix.Rotation(-math.radians(front), 4, "Z") @ Matrix.Scale(size, 4) @ Matrix.Translation((-middle[0], -middle[1], -lo[2]))
    for obj in new:
        if obj.parent is None:
            obj.parent, obj.matrix_world = root, fit @ obj.matrix_world
    bpy.context.view_layer.update()
    model.root, model.height, model.size = root, height, size
    model.start = scene.frame_start - MARGIN
    model.count = scene.frame_end - scene.frame_start + 1 + 2 * MARGIN
    model.place = np.tile(np.array([*at, 0.0][:3], float), (model.count, 1))
    model.yaw, model.lean = np.full(model.count, math.radians(facing)), np.zeros((model.count, 2))
    model.scale = np.ones((model.count, 3))
    _joints(model)
    clips = info.get("clips", {})
    model.clips, model.moved = {}, False
    for key, clip in raw.items():
        known = dict(clips[key]) if key in clips else {"loop": True, "speed": 0.0}
        to_model = model.to_model
        model.clips[key] = {
            "turn": _mul(_mul(to_model, clip["turn"]), _inv(to_model)), "slide": _apply(to_model, clip["slide"]) * model.unit,
            "free": None if clip["free"] is None else _apply(to_model, clip["free"]) * model.unit,
            "fps": clip["fps"], "loop": bool(known.get("loop", True)), "speed": float(known.get("speed", 0)) * size,
        }  # fmt: skip
    write(model)
    return model


def _joints(model):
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


def _yaw_quat(angle):
    return _turn((0, 0, 1), np.asarray(angle, float))


def _points(meshes):
    out = []
    for obj in meshes:
        co = np.empty(len(obj.data.vertices) * 3, np.float32)
        obj.data.vertices.foreach_get("co", co)
        m = np.array(obj.matrix_world)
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
            turn[:, j] = _mul(_mul(axes[j], _unit(basis)), _inv(axes[j]))
            place = np.stack([_sample(c, times) if (c := curves.get((path + "location", i))) else np.zeros(count) for i in range(3)], -1)
            if bone.parent is None:
                slide += _apply(axes[j], place)
            else:
                free[:, j] = _apply(axes[j], place)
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
            whole[:, j] = _mul(whole[:, p], turn[:, j])
            own = 0 if model.free is None else model.free[:, j]
            place[:, j] = place[:, p] + _apply(whole[:, p], model.rest[j] - model.rest[p] + own)
    return whole, place


def aim(model, joint, whole):
    """Gives a joint this rotation in the space of the model, whatever its parents do."""
    j = model.at[joint] if isinstance(joint, str) else joint
    p = model.parents[j]
    model.turn[:, j] = whole if p < 0 else _mul(_inv(pose(model)[0][:, p]), whole)


def write(model):
    """Writes the motion as keyframes. The functions of this file call it."""
    frames = model.frames.astype(np.float32)
    root = model.root
    root.rotation_mode = "QUATERNION"
    whole = _mul(_yaw_quat(model.yaw), _mul(_turn((1, 0, 0), model.lean[:, 0]), _turn((0, 1, 0), model.lean[:, 1])))
    _keys(root, "location", frames, model.place)
    _keys(root, "rotation_quaternion", frames, _same_side(whole))
    _keys(root, "scale", frames, model.scale)
    if not model.rig:
        return
    back = _inv(model.to_model)
    for j, name in enumerate(model.names):
        q = _mul(_mul(back, model.turn[:, j]), model.to_model)  # axes of the armature
        q = _mul(_mul(_inv(model.bone_axes[j]), q), model.bone_axes[j])  # axes of the bone
        if np.abs(q[:, 1:]).max() > 1e-5:
            _keys(model.rig, f'pose.bones["{name}"].rotation_quaternion', frames, _same_side(q))
        if model.parents[j] < 0 and np.abs(model.slide).max() > 1e-6:
            local = _apply(_inv(model.bone_axes[j]), _apply(back, model.slide) / model.unit)
            _keys(model.rig, f'pose.bones["{name}"].location', frames, local)
        elif model.free is not None and np.abs(model.free[:, j]).max() > 1e-6:
            local = _apply(_inv(model.bone_axes[j]), _apply(back, model.free[:, j]) / model.unit)
            _keys(model.rig, f'pose.bones["{name}"].location', frames, local)


def _same_side(q):
    q = q.copy()
    flip = np.cumprod(np.where(np.sum(q[1:] * q[:-1], -1) < 0, -1, 1))
    q[1:] *= flip[:, None]
    return q


def _keys(block, path, frames, values):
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


# ---------------------------------------------------------------- the clips of the file


def sample(clip, seconds):
    """The pose of a clip at these times, (turn, slide): goes round if it is a loop, else holds its last pose."""
    a, share = _when(clip, seconds)
    return _mix(clip["turn"][a], clip["turn"][a + 1], share[..., None]), clip["slide"][a] * (1 - share) + clip["slide"][a + 1] * share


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
        raise KeyError(f"{model.name} has no clip {name!r}; it has: {', '.join(model.clips) or 'none (run animate.py)'}")
    return model.clips[name]


def _fps():
    return bpy.context.scene.render.fps / bpy.context.scene.render.fps_base


def play(model, plan, last=None, blend=8, rest="idle"):
    """Clips one after the other, melted into each other over `blend` frames: `[(101, "idle"), (160, "wave"), (240, "dance", 1.2)]`,
    the third value is a speed. A clip that plays once is followed by `rest`, when the model has it. Returns the last frame."""
    steps = []
    plan = [(f, _clip(model, n), *(more or [1.0])) for f, n, *more in plan]
    for i, (frame, clip, speed) in enumerate(plan):
        steps.append((frame, clip, speed))
        ends = frame + (len(clip["turn"]) - 1) / clip["fps"] / speed * _fps()
        limit = plan[i + 1][0] if i + 1 < len(plan) else math.inf
        if not clip["loop"] and rest in model.clips and ends < limit:
            steps.append((ends - blend, model.clips[rest], 1.0))
    last = model.frames[-1] if last is None else last
    f = model.frames
    for i, (frame, clip, speed) in enumerate(steps):
        turn, slide = sample(clip, (f - frame) / _fps() * speed)
        weight = (f >= frame).astype(float) if i == 0 else _smooth((f - frame) / blend)
        weight = weight * (f <= last)
        model.turn = _mix(model.turn, turn, weight[:, None, None])
        model.slide += (slide - model.slide) * weight[:, None]
        _blend_free(model, clip, (f - frame) / _fps() * speed, weight)
    write(model)
    return int(last)


# ---------------------------------------------------------------- along a path


def _curve(path):
    """A path as many points (n, 3), smooth through the given ones; also takes a curve object."""
    if hasattr(path, "type"):
        mesh = path.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        return np.array([path.matrix_world @ v.co for v in mesh.vertices])
    points = np.array([[*p, 0.0][:3] for p in path], float)
    if len(points) < 3:
        return np.linspace(points[0], points[-1], 200)
    ends = np.concatenate([[2 * points[0] - points[1]], points, [2 * points[-1] - points[-2]]])
    out = []
    for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:]):
        x = np.linspace(0, 1, 60, endpoint=False)[:, None]
        out.append(0.5 * (2 * b + (c - a) * x + (2 * a - 5 * b + 4 * c - d) * x**2 + (3 * b - a - 3 * c + d) * x**3))
    return np.concatenate([*out, points[-1:]])


class _Track:
    def __init__(self, path, turning):
        self.points = _curve(path)
        steps = np.linalg.norm(np.diff(self.points, axis=0), axis=1)
        self.along = np.concatenate([[0], np.cumsum(steps)])
        self.length = self.along[-1]
        even = np.linspace(0, self.length, 400)
        at = np.stack([np.interp(even, self.along, self.points[:, i]) for i in range(3)], -1)
        ahead = np.gradient(at, axis=0)
        self.even, self.yaws = even, np.unwrap(np.arctan2(ahead[:, 0], -ahead[:, 1]))
        self.yaws = _blur(self.yaws, int(np.clip(turning / max(self.length, 1e-6) * 400, 1, 150)))

    def at(self, s):
        return np.stack([np.interp(s, self.along, self.points[:, i]) for i in range(3)], -1), np.interp(s, self.even, self.yaws)


def _since(model, first):
    """The frames that an action may set: from its first one; all of them if it is the first action of the model."""
    active = model.frames >= first if model.moved else np.ones(model.count, bool)
    model.moved = True
    return active


def walk(model, path, first, last=None, clip="walk", gait=None, pace=1.0, ease=0.4, **steps):
    """Walks along a path on the floor (points, or a curve object) and turns with it. Returns the last frame.

    Uses the clip of the file when there is one, played at the speed at which the feet do not slide. `gait` ("walk", "trot",
    "bound", "tiptoe") computes the steps instead, on the path itself: for animals, and for a biped without clips.
    Without `last`, the model takes the time that looks natural, divided by `pace`. `ease`: seconds to start and to stop."""
    track, fps, f = _Track(path, 0.5 * model.height), _fps(), model.frames
    walks = clip in model.clips and model.clips[clip]["speed"] > 0 and not gait
    if walks:
        natural = model.clips[clip]["speed"]
    elif legs(model):
        plan = _plan(model, gait or "walk", steps)
        natural = plan["stride"] / plan["cycle"]
    else:
        raise ValueError(f"{model.name} has no legs with names: use glide, hop or roll")
    ramp = max(1, round(ease * fps))
    if last is None:
        last = first + max(2 * ramp + 2, math.ceil(track.length / (natural * pace) * fps + ramp))
    x = np.clip((f - first) / (last - first), 0, 1)
    share = min(ramp / (last - first), 0.5)
    weight = _smooth(x / share) * _smooth((1 - x) / share)
    dense = np.linspace(0, 1, 4000)
    speed = _smooth(dense / share) * _smooth((1 - dense) / share)
    done = np.concatenate([[0], np.cumsum((speed[1:] + speed[:-1]) / 2)])
    needed = track.length / (done[-1] / 3999 * (last - first) / fps)  # metres per second at full speed
    travelled = np.interp(x, dense, done / done[-1]) * track.length
    if not 0.6 < needed / natural < 1.6:
        print(f"{model.name}: this path asks for {needed:.2f} m/s, its natural pace is {natural:.2f}: the legs will look {'hurried' if needed > natural else 'slow'}")
    place, yaw = track.at(travelled)
    active = _since(model, first)
    model.place[active], model.yaw[active] = place[active], yaw[active]
    if walks:
        clip = model.clips[clip]
        turn, slide = sample(clip, np.maximum(f - first, 0) / fps * needed / natural)
        still = sample(model.clips["idle"], (f - first) / fps) if "idle" in model.clips else (model.turn.copy(), model.slide.copy())
        after = active if active.all() else active & (f != first)  # the frame before belongs to the last action
        for value, moving, resting in ((model.turn, turn, still[0]), (model.slide, slide, still[1])):
            w = weight.reshape(-1, *[1] * (value.ndim - 1))
            mixed = _mix(resting, moving, w) if value.ndim == 3 else resting + (moving - resting) * w
            value[after] = mixed[after]
    else:
        _steps(model, track, first, last, x, dense, done / done[-1], plan, active)
    write(model)
    return int(last)


# ---------------------------------------------------------------- steps computed on the path

GAITS = {  # when each foot lands in the cycle (front left, front right, back left, back right), share of the cycle on the floor
    "walk": ((0.25, 0.75, 0.0, 0.5), 0.66),
    "trot": ((0.0, 0.5, 0.5, 0.0), 0.52),
    "bound": ((0.0, 0.07, 0.5, 0.57), 0.32),
    "tiptoe": ((0.25, 0.75, 0.0, 0.5), 0.7),
}
STRIDES = {"walk": 1.35, "trot": 1.7, "bound": 2.3, "tiptoe": 0.8}  # lengths of the leg


def legs(model):
    """[(code, thigh, shin, foot)] for every leg whose joints have names; the code is L, R, FL, BR, 1L ..."""
    found = []
    for j, name in enumerate(model.names):
        if name.startswith("thigh_") and name.count("_") == 1:
            code = name[6:]
            shin, foot = model.at.get(f"shin_{code}"), model.at.get(f"foot_{code}")
            if shin is not None and foot is not None:
                found.append((code, j, shin, foot))
    return found


def _plan(model, gait, asked):
    limbs = legs(model)
    long = np.mean([np.linalg.norm(model.rest[s] - model.rest[t]) + np.linalg.norm(model.rest[a] - model.rest[s]) for _, t, s, a in limbs])
    four = len(limbs) > 2
    offsets, duty = GAITS[gait]
    stride = asked.get("stride", STRIDES[gait]) * long
    cycle = asked.get("cycle", {"walk": 1.0, "trot": 0.6, "bound": 0.5, "tiptoe": 0.9}[gait] * (long / 0.45) ** 0.35)
    if "stride" not in asked and gait != "bound":  # legs that are straight in the file cannot take long steps without a bow
        for _, t, s, a in limbs:
            leg = np.linalg.norm(model.rest[s] - model.rest[t]) + np.linalg.norm(model.rest[a] - model.rest[s])
            reach = math.sqrt(max((0.995 * leg) ** 2 - (model.rest[t][2] - model.rest[a][2] - 0.13 * leg) ** 2, 0)) - abs(model.rest[t][1] - model.rest[a][1])
            stride = min(stride, max(2 * reach / duty, 0.6 * long))
        cycle *= math.sqrt(stride / (STRIDES[gait] * long))  # short steps are quick steps
    when = {}
    for code, *_ in limbs:
        if not four:
            when[code] = 0.0 if code == "L" else 0.5
        elif code[:1] in "FB":
            when[code] = offsets[("FL", "FR", "BL", "BR").index(code)]
        else:  # six legs or more: neighbours alternate
            when[code] = 0.5 * ((int(code[:-1]) + (code[-1] == "R")) % 2)
    return {"legs": limbs, "long": long, "stride": stride, "cycle": cycle, "duty": duty, "when": when, "gait": gait, "four": four,
            "lift": asked.get("lift", 0.16 if gait != "bound" else 0.25) * long, "sway": asked.get("sway", 1.0)}  # fmt: skip


def _steps(model, track, first, last, x, dense, share, plan, active):
    """The feet stand still on the path while they are down; everything else follows from that."""
    f = model.frames
    cycles = max(1, round(track.length / plan["stride"]))
    phase = x * cycles
    on = _smooth((f - first) / 8) * _smooth((last - f) / 8)
    travelled = lambda p: np.interp(np.clip(p / cycles, 0, 1), dense, share) * track.length  # noqa: E731
    whole = 2 * np.pi * phase
    up = np.array([0, 0, 1.0])
    model.turn[f >= first], model.slide[f >= first] = (1, 0, 0, 0), 0
    beats = 2 if not plan["four"] or plan["gait"] == "trot" else 1 if plan["gait"] == "bound" else 2
    bob = 0.03 * plan["long"] * np.cos(beats * whole) * on
    if plan["gait"] == "bound":  # highest while no foot is down
        bob = 0.09 * plan["long"] * np.cos(2 * (whole - 2 * np.pi * 0.42)) * on
    sway = 0.05 * plan["long"] * np.sin(whole) * on * (not plan["four"]) * plan["sway"]
    model.slide[:, 2] += (bob - 0.035 * plan["long"]) * on
    model.slide[:, 0] += sway

    def add(name, axis, angle):
        if name in model.at:
            j = model.at[name]
            model.turn[:, j] = _mul(_turn(axis, np.asarray(angle) * on), model.turn[:, j])

    spine = [n for n in model.names if n.startswith("spine_")]
    amount = plan["sway"]
    if plan["four"]:
        rock = 0.10 if plan["gait"] == "bound" else 0.02
        add("hips", (1, 0, 0), rock * np.sin(whole + 0.6))
        for n in spine:
            add(n, up, 0.10 * amount / len(spine) * np.sin(whole))
            add(n, (1, 0, 0), -1.6 * rock / len(spine) * np.sin(whole + 0.6))
        for n in ("neck_1", "head"):
            add(n, (1, 0, 0), 0.05 * amount * np.sin(beats * whole + 0.8))
            add(n, up, -0.04 * amount * np.sin(whole))
        tail = [n for n in model.names if n.startswith("tail_")]
        for i, n in enumerate(tail):
            add(n, up, 0.5 * amount / len(tail) * np.sin(whole - 0.7 * i))
    else:
        add("hips", up, 0.10 * amount * np.sin(whole + np.pi / 2))
        for n in spine:
            add(n, up, -0.2 * amount / max(len(spine), 1) * np.sin(whole + np.pi / 2))
            add(n, (1, 0, 0), 0.06 * amount / max(len(spine), 1))
        add("head", (1, 0, 0), 0.03 * amount * np.cos(2 * whole + 0.5))
        _hang_arms(model, whole, on, amount, active)

    body, yaw = track.at(np.interp(x, dense, share) * track.length)
    feet = {}
    for code, thigh, shin, foot in plan["legs"]:
        start, duty = plan["when"][code], plan["duty"]
        rest = model.rest[foot]
        p = phase - start
        k, part = np.floor(p), p - np.floor(p)
        stand = []
        for step in (k, k + 1):  # where the foot stands in this cycle, and in the next one
            middle, turned = track.at(travelled(step + start + duty / 2))
            stand.append((middle + _apply(_yaw_quat(turned), rest * [1, 1, 0]), turned))
        swing = np.clip((part - duty) / (1 - duty), 0, 1)
        go = _smooth(swing)
        spot = stand[0][0] + (stand[1][0] - stand[0][0]) * go[:, None]
        far = np.linalg.norm(stand[1][0] - stand[0][0], axis=1)
        high = np.sin(np.pi * swing ** 0.8) * plan["lift"] * np.clip(far / (0.5 * plan["stride"]), 0, 1)
        toe = 0.45 * np.sin(2 * np.pi * swing ** 0.7) * np.clip(far / (0.5 * plan["stride"]), 0, 1)
        paw = max([rest[1] - model.rest[j][1] for j in range(foot, len(model.names)) if _under(model, j, foot)] + [0.7 * rest[2]])
        spot[:, 2] += rest[2] + high + paw * np.sin(np.maximum(toe, 0))  # the toes leave the floor last, not through it
        heading = stand[0][1] + (stand[1][1] - stand[0][1]) * go
        local = _apply(_yaw_quat(-yaw), spot - body)
        feet[code] = (local, _mul(_yaw_quat(heading - yaw), _turn((1, 0, 0), toe)))
    active = f >= first
    reach_feet(model, {c: (np.where(active[:, None], a, model.rest[model.at[f"foot_{c}"]]), np.where(active[:, None], q, [1.0, 0, 0, 0])) for c, (a, q) in feet.items()}, most=0.12 if plan["gait"] == "bound" else 0.3)


def _hang_arms(model, whole, on, amount, active):
    """From the A or T pose of the file to arms that hang, before and after the action too, and swing against the legs."""
    for s, sign in (("L", 1), ("R", -1)):
        if f"upper_arm_{s}" not in model.at or f"forearm_{s}" not in model.at:
            continue
        a, b = model.at[f"upper_arm_{s}"], model.at.get(f"hand_{s}", model.at[f"forearm_{s}"])
        arm = model.rest[b] - model.rest[a]
        wide = np.radians(18)
        down = _between(arm, np.array([sign * math.sin(wide), 0, -math.cos(wide)]))
        model.turn[:, a] = np.where(active[:, None], down, model.turn[:, a])
        swing = -sign * np.sin(whole + np.pi / 2) * 0.45 * amount * on
        model.turn[:, a] = _mul(_turn((1, 0, 0), swing), model.turn[:, a])
        e = model.at[f"forearm_{s}"]
        model.turn[:, e] = _mul(_turn((1, 0, 0), -(0.25 + 0.2 * np.sin(whole * 1 + (0 if sign < 0 else np.pi))) * amount * on), model.turn[:, e])


def reach_feet(model, feet, most=0.5):
    """Bends the legs so that the feet are where they should be: {code: (places of the ankle, rotations)} in the space of the model.
    The body goes down when a leg is too short, by at most `most` of the length of the leg."""
    limbs = {c: rest for c, *rest in legs(model)}
    _, place = pose(model)
    low = np.zeros(model.count)
    for code, (target, _) in feet.items():
        thigh, shin, foot = limbs[code]
        long = np.linalg.norm(model.rest[shin] - model.rest[thigh]) + np.linalg.norm(model.rest[foot] - model.rest[shin])
        gap = target - place[:, thigh]
        flat = np.linalg.norm(gap[:, :2], axis=1)
        allowed = np.sqrt(np.maximum((0.995 * long) ** 2 - flat**2, 0))
        low = np.maximum(low, np.minimum(-gap[:, 2] - allowed, most * long))
    around = np.pad(np.maximum(low, 0), 3, "edge")
    model.slide[:, 2] -= _blur(np.max([around[i : i + model.count] for i in range(7)], 0), 3)  # low enough before the step needs it
    whole, place = pose(model)
    ahead = np.array([0, -1.0, 0])
    for code, (target, turned) in feet.items():
        thigh, shin, foot = limbs[code]
        a, b = np.linalg.norm(model.rest[shin] - model.rest[thigh]), np.linalg.norm(model.rest[foot] - model.rest[shin])
        hip = place[:, thigh]
        line = target - hip
        d = np.clip(np.linalg.norm(line, axis=1, keepdims=True), abs(a - b) * 1.02 + 1e-6, (a + b) * 0.9995)
        line = line / np.maximum(np.linalg.norm(line, axis=1, keepdims=True), 1e-9)
        straight = model.rest[foot] - model.rest[thigh]
        straight /= np.linalg.norm(straight)
        knee = model.rest[shin] - model.rest[thigh]
        knee = knee - (knee @ straight) * straight  # the way it bends already
        if np.linalg.norm(knee) < 0.06 * (a + b):
            knee = knee + ahead * 0.06 * (a + b) * (1 if code[:1] != "F" else -1)
        bend = knee - np.sum(knee * line, 1, keepdims=True) * line
        bend /= np.maximum(np.linalg.norm(bend, axis=1, keepdims=True), 1e-9)
        along = (a * a - b * b + d * d) / (2 * d)
        middle = hip + along * line + np.sqrt(np.maximum(a * a - along**2, 0)) * bend
        upper = _between(np.broadcast_to(model.rest[shin] - model.rest[thigh], middle.shape), middle - hip)
        lower = _between(_apply(upper, model.rest[foot] - model.rest[shin]), hip + d * line - middle)
        lower = _mul(lower, upper)
        top = whole[:, model.parents[thigh]] if model.parents[thigh] >= 0 else np.tile([1.0, 0, 0, 0], (model.count, 1))
        model.turn[:, thigh] = _mul(_inv(top), upper)
        for joint in range(thigh + 1, foot):  # joints between two of ours stay stiff
            if joint != shin and _under(model, joint, thigh) and _under(model, foot, joint):
                model.turn[:, joint] = (1, 0, 0, 0)
        model.turn[:, shin] = _mul(_inv(upper), lower)
        model.turn[:, foot] = _mul(_inv(lower), turned)


def _under(model, joint, top):
    while joint >= 0:
        if joint == top:
            return True
        joint = model.parents[joint]
    return False


def stand(model, first=None, last=None):
    """Keeps the feet where they are in the file while the body moves: call it after what moves the body."""
    feet = {c: (np.tile(model.rest[foot], (model.count, 1)), np.tile([1.0, 0, 0, 0], (model.count, 1))) for c, _, _, foot in legs(model)}
    before = model.turn.copy(), model.slide.copy()
    reach_feet(model, feet)
    w = model.window(model.frames[0] if first is None else first, model.frames[-1] if last is None else last)
    model.turn = _mix(before[0], model.turn, w[:, None, None])
    model.slide = before[1] + (model.slide - before[1]) * w[:, None]
    write(model)


# ---------------------------------------------------------------- without steps


def glide(model, path, first, last, ease="smooth", lean=0.12, float_height=0.0):
    """Flies, swims or slides along a path (3D points are fine), looks ahead and leans into the turns."""
    track, f = _Track(path, model.height), model.frames
    x = np.clip((f - first) / (last - first), 0, 1)
    s = (_smooth(x) if ease == "smooth" else 0.75 * x + 0.25 * _smooth(x)) * track.length
    place, yaw = track.at(s)
    ahead = np.gradient(place, axis=0)
    flat = np.linalg.norm(ahead[:, :2], axis=1)
    climb = np.where(flat > 1e-6, np.arctan2(ahead[:, 2], np.maximum(flat, 1e-6)), 0)
    active = _since(model, first)
    model.place[active], model.yaw[active] = (place + [0, 0, float_height])[active], yaw[active]
    model.lean[active, 0] = _blur(-0.7 * climb, 5)[active]
    model.lean[active, 1] = np.clip(_blur(np.gradient(yaw) * _fps(), 6) * lean, -0.5, 0.5)[active]
    write(model)
    return int(last)


def squash(model, amount, first=None, last=None):
    """Makes the model taller (amount > 0) or flatter, with the same volume. `amount` is a number or one per frame."""
    z = 1 + np.broadcast_to(np.asarray(amount, float), (model.count,))
    model.scale *= np.stack([1 / np.sqrt(z), 1 / np.sqrt(z), z], -1)
    write(model)


def hop(model, landings, height=None, soft=0.18, turn=True):
    """Jumps from landing to landing: `[(frame, (x, y)), ...]`. Squashes before, stretches in the air, squashes on landing.
    For anything without legs: a toaster, a blob, a mushroom. `soft`: how much it squashes, 0.05 for a stone, 0.3 for jelly."""
    f, fps = model.frames.astype(float), _fps()
    z = np.zeros(model.count)
    stretch = np.zeros(model.count)
    before = _since(model, landings[0][0]) & (f < landings[0][0])
    model.place[before] = np.array([*landings[0][1], 0.0][:3])
    for (a, start), (b, end) in zip(landings, landings[1:]):
        start, end = np.array([*start, 0.0][:3]), np.array([*end, 0.0][:3])
        far = np.linalg.norm(end - start)
        ready = min(0.28 * (b - a), 0.16 * fps)
        off = a + ready
        x = np.clip((f - off) / (b - off), 0, 1)
        top = height if height is not None else max(0.35 * model.height, 0.3 * far)
        inside = (f >= a) & (f <= b)
        air = 4 * x * (1 - x) * top
        model.place[inside] = (start + (end - start) * x[:, None])[inside] + np.stack([0 * air, 0 * air, air], -1)[inside]
        model.place[f > b] = end
        if turn and far > 1e-3:
            toward = math.atan2(end[0] - start[0], -(end[1] - start[1]))
            now = model.yaw[model.frame(a)]
            toward = now + (toward - now + math.pi) % (2 * math.pi) - math.pi
            model.yaw[f >= a] = (now + (toward - now) * _smooth((f - a) / ready))[f >= a]
            tilt = 0.18 * np.cos(np.pi * x) * _smooth(x * 6) * _smooth((1 - x) * 6)
            model.lean[inside, 0] -= tilt[inside]
        z += inside * np.sin(np.pi * np.clip((f - a) / ready, 0, 1)) * -soft * (f <= off)
        speed = np.abs(1 - 2 * x) * (x > 0) * (x < 1)
        stretch += inside * speed * soft * 0.7
        t = np.maximum(f - b, 0) / fps
        z += (f > b) * -soft * np.sin(2 * np.pi * 3.2 * t) * np.exp(-7 * t) * 1.25  # lands, and rings
    squash(model, np.clip(z + stretch, -0.45, 0.45))
    return int(landings[-1][0])


def spin(model, first, last, turns=1.0):
    """Full turns on the spot, on top of what the model does: with a "jump" clip or a hop it reads best."""
    x = np.clip((model.frames - first) / (last - first), 0, 1)
    model.yaw += 2 * np.pi * turns * _smooth(x)
    write(model)
    return int(last)


def breathe(model, first=None, last=None, seconds=3.2, amount=0.012):
    """A sign of life for anything that stands still."""
    f = model.frames
    w = model.window(first if first is not None else f[0], last if last is not None else f[-1], 10)
    squash(model, amount * np.sin(2 * np.pi * (f - f[0]) / _fps() / seconds) * w)


def groove(model, beats, last=None, amount=1.0, bars=2):
    """Dances to the beats of a song (their frames): dips on the beat, sways from side to side, one side per beat.
    With legs the feet stay on the floor and the knees bend; without, the whole body squashes and leans."""
    beats = np.asarray(sorted(beats), float)
    last = last or beats[-1] + (beats[-1] - beats[-2])
    f = model.frames.astype(float)
    count = np.interp(f, beats, np.arange(len(beats)), left=0, right=len(beats) - 1)
    after = np.minimum((f - beats[np.clip(np.searchsorted(beats, f, "right") - 1, 0, len(beats) - 1)]) / np.diff(beats).mean(), 1)
    w = model.window(beats[0] - 4, last, 6) * amount
    dip = (0.5 + 0.5 * np.cos(2 * np.pi * np.clip(after, 0, 1))) * w  # 1 on the beat
    side = np.sin(np.pi * (count + 0.0) + np.pi / 2) * w  # changes with each beat
    turnabout = np.sin(np.pi * count / bars) * w
    if legs(model) and "hips" in model.at:
        long = np.mean([model.rest[t][2] - model.rest[a][2] for _, t, _, a in legs(model)])
        model.slide += np.stack([0.14 * long * side, 0 * side, -0.11 * long * dip], -1)
        spine = [n for n in model.names if n.startswith("spine_")] or ["hips"]
        moves = [("hips", (0, 1, 0), 0.10 * side), ("hips", (0, 0, 1), 0.18 * turnabout), ("head", (1, 0, 0), 0.14 * dip), ("head", (0, 1, 0), 0.12 * side)]
        moves += [(n, (0, 1, 0), -0.22 * side / len(spine)) for n in spine]
        for n, axis, angle in moves:
            if n in model.at:
                model.turn[:, model.at[n]] = _mul(_turn(axis, angle), model.turn[:, model.at[n]])
        if "upper_arm_L" in model.at and "idle" not in model.clips:
            _hang_arms(model, np.pi * count, np.clip(w, 0, 1), 1.0, _since(model, beats[0] - 4))
        for s, sign in (("L", 1), ("R", -1)):
            for n, angle in ((f"upper_arm_{s}", 0.35), (f"forearm_{s}", 0.5)):
                if n in model.at:
                    model.turn[:, model.at[n]] = _mul(_turn((1, 0, 0), -angle * (0.5 * w + 0.5 * sign * side)), model.turn[:, model.at[n]])
        stand(model, beats[0] - 4, last)
        return int(last)
    model.lean[:, 1] += 0.09 * side
    model.yaw += 0.16 * turnabout
    _bend(model, 0.25 * side, axis=(0, 1, 0))
    squash(model, -0.09 * dip + 0.035 * w)
    return int(last)


def sway(model, first, last, seconds=3.0, angle=8.0, axis=(0, 1, 0)):
    """Bends from side to side from the foot up: plants, lamps, balloons, anything rigged with rig(model, "up")."""
    f = model.frames
    wave = np.sin(2 * np.pi * (f - first) / _fps() / seconds) + 0.3 * np.sin(2 * np.pi * (f - first) / _fps() / seconds * 2.3 + 1)
    _bend(model, np.radians(angle) * wave * model.window(first, last, 12), axis)
    write(model)


def _bend(model, total, axis):
    """Shares a rotation between the joints of the trunk."""
    trunk = [j for j, n in enumerate(model.names) if n.startswith(("spine_", "neck_")) or n == "head"]
    for j in trunk:
        model.turn[:, j] = _mul(_turn(axis, np.asarray(total) / len(trunk)), model.turn[:, j])


def swim(model, first, last, seconds=0.9, angle=26.0, wave=0.9, vertical=False):
    """A wave runs from the head to the tail and grows on the way. For fish, snakes, tadpoles, dragons; `vertical` for a dolphin."""
    f = model.frames
    middle = [j for j in range(len(model.names)) if not _limb(model.names[j])]
    along = model.rest[:, 1]  # the model looks at -Y: the tail has the largest y
    lo, hi = along[middle].min(), along[middle].max()
    w = model.window(first, last, 8)
    phase = 2 * np.pi * (f - first) / _fps() / seconds
    wanted = np.tile([1.0, 0, 0, 0], (model.count, len(model.names), 1))
    for j in middle:
        x = (along[j] - lo) / max(hi - lo, 1e-9)
        size = np.radians(angle) * (0.18 + 0.82 * x**1.4)
        wanted[:, j] = _turn((1, 0, 0) if vertical else (0, 0, 1), size * np.sin(phase - 2 * np.pi * wave * x) * w)
    for j in middle:
        p = model.parents[j]
        while p >= 0 and p not in middle:
            p = model.parents[p]
        turn = wanted[:, j] if p < 0 else _mul(_inv(wanted[:, p]), wanted[:, j])
        model.turn[:, j] = _mul(turn, model.turn[:, j])
    for j, name in enumerate(model.names):  # the fins on the sides paddle a little
        if _limb(name) and (model.parents[j] in middle or model.parents[j] < 0):
            side = np.sign(model.rest[j][0]) or 1
            model.turn[:, j] = _mul(_turn((0, 1, 0), side * 0.25 * np.sin(phase * 0.5) * w), model.turn[:, j])
    write(model)


def _limb(name):
    return name.startswith(("wing_", "clavicle_", "upper_arm_", "forearm_", "hand_", "finger_", "thigh_", "shin_", "foot_", "toe_", "ear_", "extra_"))


def flap(model, first, last, seconds=0.55, angle=38.0, lift=0.06, glide=0.0):
    """Beats the wings: the tips follow with a delay, the body rises when the wings go down. `glide`: share of time without beats.
    The wings must be spread in the model: folded ones cannot be opened."""
    f, w = model.frames, model.window(first, last, 6)
    phase = 2 * np.pi * (f - first) / _fps() / seconds
    if glide:
        long = seconds / max(1 - glide, 0.05) * 3
        w = w * _smooth(1.5 * (np.sin(2 * np.pi * (f - first) / _fps() / long) + 1 - 2 * glide) + 0.5)
    found = False
    for s, sign in (("L", 1), ("R", -1)):
        chain = [j for j, n in enumerate(model.names) if n.startswith(f"wing_{s}_")]
        chain = chain or [model.at[n] for n in (f"upper_arm_{s}", f"forearm_{s}", f"hand_{s}") if n in model.at]
        for i, j in enumerate(chain):
            found = True
            share = np.radians(angle) * (0.75 if i == 0 else 0.45 / max(len(chain) - 1, 1))
            beat = np.sin(phase - 0.75 * i) + (0.18 if i == 0 else 0)
            model.turn[:, j] = _mul(_turn((0, 1, 0), -sign * share * beat * w), model.turn[:, j])
    if not found:
        raise ValueError(f"{model.name} has no wings with names: rig(model, 'wings') makes them")
    model.place[:, 2] += -lift * model.height * np.sin(phase - 0.5) * w * -1
    write(model)


def look(model, target, first, last, ease=10, limit=70):
    """Turns the head, and a little the neck, towards a place in the world, or an object."""
    j = model.at["head"]
    goal = np.array(target.matrix_world.translation if hasattr(target, "matrix_world") else target, float)
    whole, place = pose(model)
    here = _apply(_yaw_quat(-model.yaw), goal - model.place) - place[:, j]
    side, tilt = np.arctan2(here[:, 0], -here[:, 1]), np.arctan2(here[:, 2], np.linalg.norm(here[:, :2], axis=1))
    limit = np.radians(limit)
    turn = _mul(_yaw_quat(np.clip(side, -limit, limit)), _turn((1, 0, 0), -np.clip(tilt, -0.6, 0.6)))
    w = model.window(first, last, ease)[:, None]
    chain = [k for k in (model.at.get("neck_1"), j) if k is not None]
    for k in chain:
        model.turn[:, k] = _mul(_mix(np.tile([1.0, 0, 0, 0], (model.count, 1)), turn, w / len(chain)), model.turn[:, k])
    write(model)


def turn_joint(model, joint, axis, keys):
    """Turns one joint by hand: `{frame: degrees}` around an axis of the model (x to its left, -y ahead, z up). Lamps, lids, jaws."""
    j = model.at[joint]
    frames, values = zip(*sorted(keys.items()))
    x = np.interp(model.frames, frames, np.arange(len(frames)))
    k = np.minimum(x.astype(int), max(len(frames) - 2, 0))
    values = np.array([*values, values[-1]], float)
    angle = values[k] + (values[k + 1] - values[k]) * _smooth(x - k)
    model.turn[:, j] = _mul(_turn(axis, np.radians(angle)), model.turn[:, j])
    write(model)


def springs(model, joints=("tail_", "ear_", "extra_", "head_end"), stiffness=9.0, damping=0.35, limit=50.0):
    """Loose parts follow the body with a delay and swing: tails, ears, antennas, scarves. Call it last.
    `joints`: names, or how they start. `stiffness` is about how many times per second they swing, `limit` how far a whole tail or
    ear may bend, in degrees."""
    bearing = {j for j, n in enumerate(model.names) if n.startswith(("hips", "thigh", "shin", "upper_arm", "spine", "neck")) or n == "head"}
    loose = [j for j, n in enumerate(model.names) if n.startswith(tuple(joints)) and model.parents[j] >= 0 and not any(_under(model, b, j) for b in bearing)]
    children = {j: [c for c, p in enumerate(model.parents) if p == j] for j in loose}
    steps, dt = 4, 1 / _fps() / 4
    turned = _yaw_quat(model.yaw)
    for j in loose:  # parents come first
        kids = children[j]
        tip = np.mean([model.rest[c] for c in kids], 0) if kids else model.rest[j] + (model.rest[j] - model.rest[model.parents[j]])
        arm = tip - model.rest[j]
        long = np.linalg.norm(arm)
        if long < 1e-6:
            continue
        whole, place = pose(model)
        base = _apply(turned, place[:, j]) * model.scale + model.place
        aim_at = _apply(_mul(turned, whole[:, j]), arm)
        x, v, now = base[0] + aim_at[0], np.zeros(3), []
        k, c = (2 * np.pi * stiffness / 4) ** 2, 2 * damping * (2 * np.pi * stiffness / 4)
        for i in range(-20, model.count):
            a, b = max(i - 1, 0), max(i, 0)
            for s in range(steps):
                q = (s + 1) / steps
                root, goal = base[a] + (base[b] - base[a]) * q, aim_at[a] + (aim_at[b] - aim_at[a]) * q
                v += (k * (root + goal - x) - c * v) * dt
                x = x + v * dt
                away = x - root
                x = root + away * long / max(np.linalg.norm(away), 1e-9)
            if i >= 0:
                now.append(x - base[i])
        bent = _between(aim_at, np.array(now))
        line, p = 1, model.parents[j]
        while p in loose:
            line, p = line + 1, model.parents[p]
        k = j
        while any(c in loose for c in children.get(k, [])):
            line, k = line + 1, next(c for c in children[k] if c in loose)
        angle = 2 * np.arccos(np.clip(bent[:, 0], -1, 1))
        most = math.radians(limit) / line
        still = np.tile([1.0, 0, 0, 0], (model.count, 1))
        bent = _mix(still, bent, (most * np.tanh(angle / most) / np.maximum(angle, 1e-9))[:, None])
        full = _mul(_inv(turned), _mul(bent, _mul(turned, whole[:, j])))
        model.turn[:, j] = _mul(_inv(whole[:, model.parents[j]]), full)
    write(model)


# ---------------------------------------------------------------- a mouth that sings

VOWELS = {"a": (0.85, 1.0), "o": (0.6, 0.9), "e": (1.0, 0.6), "i": (1.05, 0.4), "y": (1.0, 0.4), "u": (0.45, 0.5)}  # width, height


def sing(model, words, start, mouth=None, size=0.13, colour=(0.05, 0.01, 0.015), nod=4.0, closed=0.0):
    """Puts a cartoon mouth on the face and moves it with the words: `[(begin, end, "word"), ...]` in seconds after the frame `start`,
    as in the captions of a song. Generated models have no mouth that opens: a dark shape that lies on the face reads better than
    a skin that is pulled. `mouth`: (to its left, above the floor), shares of the height; without it, a guess from the place of the
    head: look at one frame and correct it. `size`: its width, share of the height. The mouth follows the head. `closed`: how open it
    stays between two words: 0 shows the face as it is, 0.08 leaves a line on a face that has no mouth of its own."""
    from mathutils import Matrix, Vector

    fps, f = _fps(), model.frames
    wide, high = np.full(model.count, 0.55), np.zeros(model.count)
    beat = np.zeros(model.count)
    for begin, end, word in words:
        letters = [c for c in word.lower() if c.isalpha()]
        groups = [c for i, c in enumerate(letters) if c in VOWELS and (i == 0 or letters[i - 1] not in VOWELS)] or ["e"]
        slot = (end - begin) / len(groups)
        for i, vowel in enumerate(groups):
            a, b = start + (begin + i * slot) * fps, start + (begin + (i + 1) * slot) * fps
            shape = _smooth((f - a) / min(2.5, (b - a) / 2)) * _smooth((b - f) / min(3.0, (b - a) / 2))
            w, h = VOWELS[vowel]
            high = np.maximum(high, h * shape)
            wide += (w - wide) * shape
            beat = np.maximum(beat, shape)
    head = "head" if "head" in model.at else model.names[-1] if model.names else None
    bpy.context.view_layer.update()  # the places written by the functions called before
    root = model.root.matrix_world.copy()
    if mouth is None:
        low = model.rest[model.at[head]][2] / model.height if head else 0.4
        arms = [model.rest[model.at[n]][2] / model.height for n in ("upper_arm_L", "upper_arm_R") if n in model.at]
        ball = bool(arms) and low - max(arms) > 0.2  # no neck, the face is on the body: the mouth is between the arms
        mouth = (0.0, max(arms) if ball else low + 0.1 * (1 - low))
    x, z = mouth[0] * model.height, mouth[1] * model.height
    ray = Vector((x, -10 * model.height, z))
    hit = None
    for obj in model.meshes:
        back = (root.inverted() @ obj.matrix_world).inverted()
        found, place, normal, _ = obj.ray_cast(back @ ray, (back.to_3x3() @ Vector((0, 1, 0))).normalized())
        if found:
            place, normal = back.inverted() @ place, (back.inverted().to_3x3() @ normal).normalized()
            if hit is None or place.y < hit[1].y:
                hit = obj, place, normal
    if hit is None:
        raise ValueError(f"no face at {mouth}: move the mouth")
    target, place, normal = hit
    rings, count = 5, 28
    points = [(0, 0, 0)] + [(math.cos(2 * math.pi * k / count) * r / rings / 2, math.sin(2 * math.pi * k / count) * r / rings / 2, 0) for r in range(1, rings + 1) for k in range(count)]
    faces = [(0, 1 + k, 1 + (k + 1) % count) for k in range(count)]
    faces += [(1 + (r - 1) * count + k, 1 + r * count + k, 1 + r * count + (k + 1) % count, 1 + (r - 1) * count + (k + 1) % count) for r in range(1, rings) for k in range(count)]
    mesh = bpy.data.meshes.new(f"{model.name} mouth")
    mesh.from_pydata(points, [], faces)
    material = bpy.data.materials.new(f"{model.name} mouth")
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value, shader.inputs["Roughness"].default_value = (*colour, 1), 0.6
    mesh.materials.append(material)
    lips = bpy.data.objects.new(f"{model.name} mouth", mesh)
    bpy.context.scene.collection.objects.link(lips)
    holder = bpy.data.objects.new(f"{model.name} mouth place", None)
    holder.empty_display_size = 0.02 * model.height
    bpy.context.scene.collection.objects.link(holder)
    aim_at = Vector((normal.x * 0.5, normal.y, normal.z * 0.5)).to_track_quat("Z", "Y").to_matrix().to_4x4()
    where = root @ Matrix.Translation(place + normal * 0.02 * model.height) @ aim_at
    scene = bpy.context.scene
    now = scene.frame_current
    if model.rig and head:
        rest = model.rig.data.pose_position
        model.rig.data.pose_position = "REST"  # the face was measured there
        bpy.context.view_layer.update()
        holder.parent, holder.parent_type, holder.parent_bone = model.rig, "BONE", head
        bpy.context.view_layer.update()
        holder.matrix_world = where
        model.rig.data.pose_position = rest
    else:
        holder.parent = model.root
        bpy.context.view_layer.update()
        holder.matrix_world = where
    lips.parent = holder
    wrap = lips.modifiers.new("On the face", "SHRINKWRAP")
    wrap.target, wrap.wrap_method, wrap.use_project_z = target, "PROJECT", True
    wrap.use_negative_direction, wrap.use_positive_direction = True, True
    wrap.project_limit, wrap.offset = 0.15 * model.height, 0.004 * model.height
    width = size * model.height / max(holder.matrix_world.to_scale()[0], 1e-9)
    _keys(lips, "scale", f.astype(np.float32), np.stack([width * wide, width * np.maximum(closed + 0.8 * high, 0.002), np.full(model.count, width)], -1))
    if head and nod:
        w = _blur(beat, 2)
        model.turn[:, model.at[head]] = _mul(_turn((1, 0, 0), -np.radians(nod) * w), model.turn[:, model.at[head]])
        write(model)
    scene.frame_set(now)
    return lips


# ---------------------------------------------------------------- a simple skeleton for a model without one


def rig(model, kind, bones=6, wheels=None):
    """Gives simple bones to a model, in place of those of its file, with weights that change so slowly that the skin cannot tear.

    "long"    a chain from head to tail: fish, snake, boat, caterpillar -> swim
    "up"      a chain from the floor to the top: plant, lamp, bottle, ghost -> sway, groove, look (its top is `head`)
    "wings"   a body and two bones per side: bird with spread wings, butterfly, manta -> flap
    "wheels"  the wheels of a car are cut out and turn: found at the four places where it touches the floor, or given as
              `wheels=[(x, y, z, radius), ...]` in metres, model facing -Y -> roll
    """
    if model.moved:
        raise ValueError(f"{model.name} moves already: call rig() right after load()")
    if model.rig:  # ours replaces the skeleton of the file
        bpy.context.view_layer.update()
        for obj in model.meshes:
            where = obj.matrix_world.copy()
            obj.parent = model.root
            obj.matrix_world = where
            obj.vertex_groups.clear()
            for modifier in [m for m in obj.modifiers if m.type == "ARMATURE"]:
                obj.modifiers.remove(modifier)
        bpy.data.objects.remove(model.rig)
        model.rig, model.clips = None, {}
    points = _points(model.meshes)
    inverse = np.array(model.root.matrix_world.inverted())
    points = points @ inverse[:3, :3].T + inverse[:3, 3]
    lo, hi = points.min(0), points.max(0)
    middle = (lo + hi) / 2
    if kind in ("long", "up"):
        axis = 1 if kind == "long" else 2
        ends = np.linspace(lo[axis], hi[axis], bones + 1)
        places = [np.array([0.0, e, middle[2]]) if kind == "long" else np.array([middle[0], middle[1], e]) for e in ends]
        names = [*["hips"], *[f"spine_{i}" for i in range(1, bones - 1)], "head"] if kind == "up" else ["head", *[f"spine_{i}" for i in range(1, bones)]]
        x = (points[:, axis] - ends[0]) / (ends[1] - ends[0]) - 0.5
        a = np.clip(np.floor(x), 0, bones - 1).astype(int)
        b = np.minimum(a + 1, bones - 1)
        share = np.where(x < 0, 0, _smooth(x - np.floor(x)))
        weights = np.zeros((len(points), bones))
        weights[np.arange(len(points)), a] += 1 - share
        weights[np.arange(len(points)), b] += share
        parents, places, model.kind = [i - 1 for i in range(bones)], places[:-1], kind
    elif kind == "wings":
        out = np.abs(points[:, 0] - middle[0])
        span = out.max()
        counts = np.array([np.ptp(points[(out > e) & (out < e + span / 12), 2]) if ((out > e) & (out < e + span / 12)).any() else 0 for e in np.linspace(0, span, 12, endpoint=False)])
        thin = np.nonzero(counts < 0.5 * counts.max())[0]
        inner = span * (thin[0] if len(thin) and thin[0] > 0 else 3) / 12
        outer = inner + 0.45 * (span - inner)
        soft = 0.35 * inner
        wing = _smooth((out - inner + soft) / (2 * soft))
        tip = _smooth((out - outer + soft) / (2 * soft))
        left = points[:, 0] > middle[0]
        weights = np.stack([1 - wing, (wing - tip * wing) * left, tip * wing * left, (wing - tip * wing) * ~left, tip * wing * ~left], 1)
        strip = points[(out > inner) & (out < outer)]
        y, z = (np.median(strip[:, 1]), np.median(strip[:, 2])) if len(strip) else middle[1:]
        names, parents = ["hips", "wing_L_1", "wing_L_2", "wing_R_1", "wing_R_2"], [-1, 0, 1, 0, 3]
        places = [middle, *[np.array([middle[0] + s * e, y, z]) for s in (1, -1) for e in (inner, outer)]]
    elif kind == "wheels":
        wheels = wheels or find_wheels(points)
        names, parents, places = ["hips"], [-1], [middle]
        weights = np.zeros((len(points), 1 + len(wheels)))
        for i, (x, y, z, radius, *wide) in enumerate(wheels):
            names.append(f"wheel_{i + 1}")
            parents.append(0)
            places.append(np.array([x, y, z]))
            half = 1.1 * wide[0] if wide else 0.42 * radius
            inside = (np.hypot(points[:, 1] - y, points[:, 2] - z) < radius * 1.05) & (np.abs(points[:, 0] - x) < half)
            weights[inside, i + 1] = 1
        weights[:, 0] = 1 - weights[:, 1:].max(1)
        weights = _cut(model, weights)
        model.wheels = [w[3] for w in wheels]
    else:
        raise ValueError(f"unknown skeleton {kind!r}: long, up, wings or wheels")
    _armature(model, names, parents, places, weights)
    if kind == "wheels":
        _fill_wheels(model, wheels)
    return model


def _armature(model, names, parents, places, weights):
    data = bpy.data.armatures.new(f"{model.name} bones")
    arm = bpy.data.objects.new(f"{model.name} rig", data)
    bpy.context.scene.collection.objects.link(arm)
    arm.parent = model.root
    bpy.context.view_layer.update()
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    made = []
    for name, parent, place in zip(names, parents, places):
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = place, place + np.array([0, 0, 0.1 * model.height])
        bone.parent = made[parent] if parent >= 0 else None
        made.append(bone)
    bpy.ops.object.mode_set(mode="OBJECT")
    first = 0
    for obj in model.meshes:
        part = np.round(weights[first : first + len(obj.data.vertices)] * 50).astype(int)
        first += len(obj.data.vertices)
        for j, name in enumerate(names):
            group = obj.vertex_groups.new(name=name)
            for level in np.unique(part[:, j]):
                if level:
                    group.add(np.nonzero(part[:, j] == level)[0].tolist(), level / 50, "REPLACE")
        modifier = obj.modifiers.new("Bones", "ARMATURE")
        modifier.object = arm
    model.rig = arm
    for bone in arm.pose.bones:
        bone.rotation_mode = "QUATERNION"
    _joints(model)


def find_wheels(points):
    """Where the model touches the floor at four places: (x, y, z, radius) of each wheel. The radius is the one of the circle that
    follows the lower edge of the wheel."""
    lo, hi = points.min(0), points.max(0)
    high, middle, found = hi[2] - lo[2], (lo + hi) / 2, []
    low = points[points[:, 2] < lo[2] + 0.05 * high]
    for sx in (-1, 1):
        for sy in (-1, 1):
            foot = low[(np.sign(low[:, 0] - middle[0]) == sx) & (np.sign(low[:, 1] - middle[1]) == sy)]
            if len(foot) < 5:
                raise ValueError("no wheels found: give wheels=[(x, y, z, radius), ...]")
            x, wide = (foot[:, 0].min() + foot[:, 0].max()) / 2, np.ptp(foot[:, 0]) / 2
            y, floor = (foot[:, 1].min() + foot[:, 1].max()) / 2, foot[:, 2].min()
            slab = points[np.abs(points[:, 0] - x) < 1.1 * wide]
            best = None
            for radius in np.linspace(0.08, 0.45, 75) * high:
                bins = np.linspace(-0.85, 0.85, 14) * radius
                gap = []
                for a, b in zip(bins, bins[1:]):
                    column = slab[(slab[:, 1] - y >= a) & (slab[:, 1] - y < b), 2]
                    if len(column):
                        gap.append(abs(column.min() - floor - (radius - math.sqrt(radius**2 - ((a + b) / 2) ** 2))))
                cost = np.mean(gap) / radius if len(gap) > 6 else math.inf
                if best is None or cost < best[0]:
                    best = (cost, radius)
            found.append((float(x), float(y), float(floor + best[1]), float(best[1]), float(wide)))
            face = points[(points[:, 0] - x) * sx > 0.4 * wide]  # the outer side of the wheel, where the body rarely reaches
            face = face[(np.abs(face[:, 1] - y) < 0.4 * high) & (face[:, 2] < floor + 0.4 * high)]
            if len(face) > 10:
                found[-1] = (*found[-1][:3], min(found[-1][3], float(np.ptp(face[:, 1]) / 2)), float(wide))
    radius = float(np.median([w[3] for w in found]))
    return [(x, y, lo[2] + radius, radius, wide) for x, y, _, _, wide in found]


def _cut(model, weights):
    """Separates the faces at the edge of each wheel, so that nothing is pulled when it turns."""
    import bmesh

    first, out = 0, []
    for obj in model.meshes:
        count = len(obj.data.vertices)
        owner = weights[first : first + count].argmax(1)
        first += count
        mesh = bmesh.new()
        mesh.from_mesh(obj.data)
        mesh.verts.ensure_lookup_table()
        mark = mesh.faces.layers.int.new("wheel")
        for face in mesh.faces:
            ids = [owner[v.index] for v in face.verts]
            face[mark] = int(ids[0]) if len(set(ids)) == 1 else 0
        edges = [e for e in mesh.edges if len({f[mark] for f in e.link_faces}) > 1]
        bmesh.ops.split_edges(mesh, edges=edges)
        table = np.zeros((len(mesh.verts), weights.shape[1]))
        for i, vertex in enumerate(mesh.verts):
            table[i, vertex.link_faces[0][mark] if vertex.link_faces else 0] = 1
        mesh.to_mesh(obj.data)
        mesh.free()
        out.append(table)
    return np.concatenate(out)


def _fill_wheels(model, wheels):
    """A dark drum in each wheel: the mesh of a generated car is one skin, and the cut leaves gaps that would show the sky."""
    material = bpy.data.materials.new(f"{model.name} drum")
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value, shader.inputs["Roughness"].default_value = (0.02, 0.02, 0.022, 1), 0.8
    for i, (x, y, z, radius, *wide) in enumerate(wheels):
        half, count = 0.8 * (wide[0] if wide else 0.4 * radius), 40
        ring = [(s * half, 0.95 * radius * math.cos(2 * math.pi * k / count), 0.95 * radius * math.sin(2 * math.pi * k / count)) for s in (-1, 1) for k in range(count)]
        mesh = bpy.data.meshes.new(f"{model.name} drum {i + 1}")
        sides = [(k, (k + 1) % count, count + (k + 1) % count, count + k) for k in range(count)]
        mesh.from_pydata([(x + a, y + b, z + c) for a, b, c in ring], [], [*sides, tuple(range(count))[::-1], tuple(range(count, 2 * count))])
        mesh.materials.append(material)
        drum = bpy.data.objects.new(mesh.name, mesh)
        bpy.context.scene.collection.objects.link(drum)
        drum.parent = model.root
        group = drum.vertex_groups.new(name=f"wheel_{i + 1}")
        group.add(list(range(len(ring))), 1.0, "REPLACE")
        drum.modifiers.new("Bones", "ARMATURE").object = model.rig
        model.meshes.append(drum)


def roll(model, path, first, last, ease="smooth", bounce=0.012):
    """Drives along a path on its wheels: they turn by the distance, the body leans in the bends and shakes a little."""
    glide(model, path, first, last, ease, lean=0.03)
    model.lean[:, 0] = 0
    moved = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(model.place, axis=0), axis=1))])
    speed = np.gradient(moved)
    shake = np.sin(moved / model.height * 9) + 0.6 * np.sin(moved / model.height * 23 + 1)
    model.slide[:, 2] += bounce * model.height * shake * np.clip(speed / max(speed.max(), 1e-9), 0, 1)
    model.turn[:, 0] = _turn((1, 0, 0), _blur(np.gradient(speed), 3) / max(model.height, 1e-9) * 1.5)  # noses down when it brakes
    for j, name in enumerate(model.names):
        if name.startswith("wheel_"):
            angle = moved / model.wheels[int(name[6:]) - 1]
            model.turn[:, j] = _mul(_inv(model.turn[:, 0]), _turn((1, 0, 0), angle))
    write(model)
    return int(last)


# ---------------------------------------------------------------- many of them


def crowd(model, places, facing=0.0):
    """Copies that share one motion and one mesh in memory: `[(x, y), ...]` or `[(x, y, degrees), ...]`.
    For a crowd that is not in step, load the model three or four times with other start frames and give each its share."""
    group = bpy.data.collections.new(f"{model.name} group")
    for obj in [model.root, model.rig, *model.meshes]:
        if obj:
            for home in list(obj.users_collection):
                home.objects.unlink(obj)
            group.objects.link(obj)
    out = []
    for x, y, *turn in places:
        copy = bpy.data.objects.new(f"{model.name} copy", None)
        copy.instance_type, copy.instance_collection = "COLLECTION", group
        copy.location = (x, y, 0)
        copy.rotation_euler.z = math.radians(turn[0] if turn else facing)
        bpy.context.scene.collection.objects.link(copy)
        out.append(copy)
    return out
