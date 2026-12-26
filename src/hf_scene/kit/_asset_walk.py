"""Part of kit.asset: along a path. Steps with feet that stand still on the floor, hops, glides."""

import math

import bpy
import numpy as np

from ._asset_math import about, apply, between, blur, frame_rate, inv, mix, mul, smooth, yawed
from ._asset_model import SIDES, pose, sample, since, write


def curve_of(path):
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


class Track:
    def __init__(self, path, turning):
        self.points = curve_of(path)
        steps = np.linalg.norm(np.diff(self.points, axis=0), axis=1)
        self.along = np.concatenate([[0], np.cumsum(steps)])
        self.length = self.along[-1]
        even = np.linspace(0, self.length, 400)
        at = np.stack([np.interp(even, self.along, self.points[:, i]) for i in range(3)], -1)
        ahead = np.gradient(at, axis=0)
        self.even, self.yaws = even, np.unwrap(np.arctan2(ahead[:, 0], -ahead[:, 1]))
        self.yaws = blur(self.yaws, int(np.clip(turning / max(self.length, 1e-6) * 400, 1, 150)))

    def at(self, s):
        return np.stack([np.interp(s, self.along, self.points[:, i]) for i in range(3)], -1), np.interp(s, self.even, self.yaws)


def walk(model, path, first=None, last=None, clip="walk", gait=None, pace=1.0, ease=0.4, **steps):
    """Walks along a path on the floor (points, or a curve object) and turns with it. Returns the last frame.

    Uses the clip of the file when there is one, played at the speed at which the feet do not slide. `gait` ("walk", "trot",
    "bound", "tiptoe") computes the steps instead, on the path itself: for animals, and for a biped without clips.
    Without `last`, the model takes the time that looks natural, divided by `pace`. `ease`: seconds to start and to stop.
    What has no legs hops along the path."""
    first = model.first if first is None else first
    if not legs(model) and clip not in model.clips:
        return _hop_along(model, path, first, last, pace)
    track, fps, f = Track(path, 0.5 * model.height), frame_rate(), model.frames
    walks = clip in model.clips and model.clips[clip]["speed"] > 0 and not gait
    if walks:
        natural = model.clips[clip]["speed"]
    else:
        plan = _plan(model, gait or "walk", steps)
        natural = plan["stride"] / plan["cycle"]
    ramp = max(1, round(ease * fps))
    if last is None:
        last = first + max(2 * ramp + 2, math.ceil(track.length / (natural * pace) * fps + ramp))
    x = np.clip((f - first) / (last - first), 0, 1)
    share = min(ramp / (last - first), 0.5)
    weight = smooth(x / share) * smooth((1 - x) / share)
    dense = np.linspace(0, 1, 4000)
    speed = smooth(dense / share) * smooth((1 - dense) / share)
    done = np.concatenate([[0], np.cumsum((speed[1:] + speed[:-1]) / 2)])
    needed = track.length / (done[-1] / 3999 * (last - first) / fps)  # metres per second at full speed
    travelled = np.interp(x, dense, done / done[-1]) * track.length
    if not 0.6 < needed / natural < 1.6:
        print(f"{model.name}: this path asks for {needed:.2f} m/s, its natural pace is {natural:.2f}: the legs will look {'hurried' if needed > natural else 'slow'}")
    place, yaw = track.at(travelled)
    active = since(model, first)
    model.place[active], model.yaw[active] = place[active], yaw[active]
    if walks:
        clip = model.clips[clip]
        turn, slide = sample(clip, np.maximum(f - first, 0) / fps * needed / natural)
        still = sample(model.clips["idle"], (f - first) / fps) if "idle" in model.clips else (model.turn.copy(), model.slide.copy())
        after = active if active.all() else active & (f != first)  # the frame before belongs to the last action
        if not active.all():  # and melts into this one
            still = mix(model.turn, still[0], smooth((f - first) / 8)[:, None, None]), model.slide + (still[1] - model.slide) * smooth((f - first) / 8)[:, None]
        for value, moving, resting in ((model.turn, turn, still[0]), (model.slide, slide, still[1])):
            w = weight.reshape(-1, *[1] * (value.ndim - 1))
            mixed = mix(resting, moving, w) if value.ndim == 3 else resting + (moving - resting) * w
            value[after] = mixed[after]
    else:
        _steps(model, track, first, last, x, dense, done / done[-1], plan, active)
    write(model)
    return int(last)


def _hop_along(model, path, first, last, pace):
    track = Track(path, 0.5 * model.height)
    count = max(1, round(track.length / (0.8 * model.height)))
    last = last or first + max(count, round(count * 0.62 * frame_rate() / pace))
    places = [track.at(track.length * i / count)[0] for i in range(count + 1)]
    return hop(model, [(round(first + (last - first) * i / count), place) for i, place in enumerate(places)])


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
    on = smooth((f - first) / 8) * smooth((last - f) / 8)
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
            model.turn[:, j] = mul(about(axis, np.asarray(angle) * on), model.turn[:, j])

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
        hang_arms(model, whole, on, amount, active)

    body, yaw = track.at(np.interp(x, dense, share) * track.length)
    feet = {}
    for code, _, _, foot in plan["legs"]:
        start, duty = plan["when"][code], plan["duty"]
        rest = model.rest[foot]
        p = phase - start
        k, part = np.floor(p), p - np.floor(p)
        stand = []
        for step in (k, k + 1):  # where the foot stands in this cycle, and in the next one
            middle, turned = track.at(travelled(step + start + duty / 2))
            stand.append((middle + apply(yawed(turned), rest * [1, 1, 0]), turned))
        swing = np.clip((part - duty) / (1 - duty), 0, 1)
        go = smooth(swing)
        spot = stand[0][0] + (stand[1][0] - stand[0][0]) * go[:, None]
        far = np.linalg.norm(stand[1][0] - stand[0][0], axis=1)
        high = np.sin(np.pi * swing ** 0.8) * plan["lift"] * np.clip(far / (0.5 * plan["stride"]), 0, 1)
        toe = 0.45 * np.sin(2 * np.pi * swing ** 0.7) * np.clip(far / (0.5 * plan["stride"]), 0, 1)
        paw = max([rest[1] - model.rest[j][1] for j in range(foot, len(model.names)) if under(model, j, foot)] + [0.7 * rest[2]])
        spot[:, 2] += rest[2] + high + paw * np.sin(np.maximum(toe, 0))  # the toes leave the floor last, not through it
        heading = stand[0][1] + (stand[1][1] - stand[0][1]) * go
        local = apply(yawed(-yaw), spot - body)
        feet[code] = (local, mul(yawed(heading - yaw), about((1, 0, 0), toe)))
    active = f >= first
    reach_feet(model, {c: (np.where(active[:, None], a, model.rest[model.at[f"foot_{c}"]]), np.where(active[:, None], q, [1.0, 0, 0, 0])) for c, (a, q) in feet.items()}, most=0.12 if plan["gait"] == "bound" else 0.3)


def hang_arms(model, whole, on, amount, active):
    """From the A or T pose of the file to arms that hang, before and after the action too, and swing against the legs."""
    for s, sign in zip(SIDES, (1, -1)):
        if f"upper_arm_{s}" not in model.at or f"forearm_{s}" not in model.at:
            continue
        a, b = model.at[f"upper_arm_{s}"], model.at.get(f"hand_{s}", model.at[f"forearm_{s}"])
        arm = model.rest[b] - model.rest[a]
        wide = np.radians(18)
        down = between(arm, np.array([sign * math.sin(wide), 0, -math.cos(wide)]))
        model.turn[:, a] = np.where(active[:, None], down, model.turn[:, a])
        swing = -sign * np.sin(whole + np.pi / 2) * 0.45 * amount * on
        model.turn[:, a] = mul(about((1, 0, 0), swing), model.turn[:, a])
        e = model.at[f"forearm_{s}"]
        model.turn[:, e] = mul(about((1, 0, 0), -(0.25 + 0.2 * np.sin(whole * 1 + (0 if sign < 0 else np.pi))) * amount * on), model.turn[:, e])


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
    model.slide[:, 2] -= blur(np.max([around[i : i + model.count] for i in range(7)], 0), 3)  # low enough before the step needs it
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
        upper = between(np.broadcast_to(model.rest[shin] - model.rest[thigh], middle.shape), middle - hip)
        lower = between(apply(upper, model.rest[foot] - model.rest[shin]), hip + d * line - middle)
        lower = mul(lower, upper)
        top = whole[:, model.parents[thigh]] if model.parents[thigh] >= 0 else np.tile([1.0, 0, 0, 0], (model.count, 1))
        model.turn[:, thigh] = mul(inv(top), upper)
        for joint in range(thigh + 1, foot):  # joints between two of ours stay stiff
            if joint != shin and under(model, joint, thigh) and under(model, foot, joint):
                model.turn[:, joint] = (1, 0, 0, 0)
        model.turn[:, shin] = mul(inv(upper), lower)
        model.turn[:, foot] = mul(inv(lower), turned)


def under(model, joint, top):
    while joint >= 0:
        if joint == top:
            return True
        joint = model.parents[joint]
    return False


def stand(model, first=None, last=None, share=1.0):
    """Keeps the feet where they are in the file while the body moves: call it after what moves the body. `share`: how much, one number
    or one per frame."""
    feet = {c: (np.tile(model.rest[foot], (model.count, 1)), np.tile([1.0, 0, 0, 0], (model.count, 1))) for c, _, _, foot in legs(model)}
    before = model.turn.copy(), model.slide.copy()
    reach_feet(model, feet)
    w = model.window(first, last) * share
    model.turn = mix(before[0], model.turn, w[:, None, None])
    model.slide = before[1] + (model.slide - before[1]) * w[:, None]
    write(model)


def glide(model, path, first=None, last=None, ease="smooth", lean=0.12):
    """Flies, swims or slides along a path (3D points are fine), looks ahead and leans into the turns."""
    first, last = model.first if first is None else first, model.last if last is None else last
    track, f = Track(path, model.height), model.frames
    x = np.clip((f - first) / (last - first), 0, 1)
    s = (smooth(x) if ease == "smooth" else 0.75 * x + 0.25 * smooth(x)) * track.length
    place, yaw = track.at(s)
    ahead = np.gradient(place, axis=0)
    flat = np.linalg.norm(ahead[:, :2], axis=1)
    climb = np.where(flat > 1e-6, np.arctan2(ahead[:, 2], np.maximum(flat, 1e-6)), 0)
    active = since(model, first)
    model.place[active], model.yaw[active] = place[active], yaw[active]
    model.lean[active, 0] = blur(-0.7 * climb, 5)[active]
    model.lean[active, 1] = np.clip(blur(np.gradient(yaw) * frame_rate(), 6) * lean, -0.5, 0.5)[active]
    write(model)
    return int(last)


def squash(model, amount):
    """Makes the model taller (amount > 0) or flatter, with the same volume. `amount` is a number or one per frame."""
    z = 1 + np.broadcast_to(np.asarray(amount, float), (model.count,))
    model.scale *= np.stack([1 / np.sqrt(z), 1 / np.sqrt(z), z], -1)
    write(model)


def hop(model, landings=None, height=None, soft=0.18, turn=True):
    """Jumps from landing to landing: `[(frame, (x, y)), ...]`, or of frames alone to stay on the spot (the beats of a song);
    without them, once per second. Squashes before, stretches in the air, squashes on landing.
    For anything without legs: a toaster, a blob, a mushroom. `soft`: how much it squashes, 0.05 for a stone, 0.3 for jelly."""
    f, fps = model.frames.astype(float), frame_rate()
    if landings is None:
        landings = np.arange(model.first, model.last, round(0.8 * fps)).tolist()
    if np.isscalar(landings[0]):
        landings = [(frame, model.place[model.frame(frame)].copy()) for frame in landings]
    z = np.zeros(model.count)
    stretch = np.zeros(model.count)
    before = since(model, landings[0][0]) & (f < landings[0][0])
    model.place[before] = landings[0][1] if len(landings[0][1]) == 3 else [*landings[0][1], 0.0]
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
            model.yaw[f >= a] = (now + (toward - now) * smooth((f - a) / ready))[f >= a]
            tilt = 0.18 * np.cos(np.pi * x) * smooth(x * 6) * smooth((1 - x) * 6)
            model.lean[inside, 0] -= tilt[inside]
        z += inside * np.sin(np.pi * np.clip((f - a) / ready, 0, 1)) * -soft * (f <= off)
        speed = np.abs(1 - 2 * x) * (x > 0) * (x < 1)
        stretch += inside * speed * soft * 0.7
        t = np.maximum(f - b, 0) / fps
        z += (f > b) * -soft * np.sin(2 * np.pi * 3.2 * t) * np.exp(-7 * t) * 1.25  # lands, and rings
    squash(model, np.clip(z + stretch, -0.45, 0.45))
    return int(landings[-1][0])
