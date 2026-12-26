"""Part of kit.asset: motion on the spot. It adds to what the model does already."""

import math

import bpy
import numpy as np

from ._asset_math import about, apply, between, frame_rate, inv, mix, mul, smooth, yawed
from ._asset_model import SIDES, pose, since, write
from ._asset_walk import hang_arms, legs, squash, stand, under


def spin(model, first=None, last=None, turns=1.0):
    """Full turns on the spot, on top of what the model does: with a "jump" clip or a hop it reads best."""
    first, last = model.first if first is None else first, model.last if last is None else last
    x = np.clip((model.frames - first) / (last - first), 0, 1)
    model.yaw += 2 * np.pi * turns * smooth(x)
    write(model)
    return int(last)


def breathe(model, first=None, last=None, seconds=3.2, amount=0.012):
    """A sign of life for anything that stands still."""
    f = model.frames
    w = model.window(first, last, 10)
    squash(model, amount * np.sin(2 * np.pi * (f - f[0]) / frame_rate() / seconds) * w)


def groove(model, beats=None, last=None, amount=1.0, bars=2, bpm=100):
    """Dances to the beats of a song (their frames, `ctx.beats` in a film): dips on the beat, sways from side to side, one side per
    beat. Without them, at `bpm`. With legs the feet stay on the floor and the knees bend; without, the whole body squashes and leans."""
    if beats is None or len(beats) < 2:
        beats = np.arange(beats[0] if beats else model.first, model.start + model.count, 60 / bpm * frame_rate())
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
                model.turn[:, model.at[n]] = mul(about(axis, angle), model.turn[:, model.at[n]])
        if "upper_arm_L" in model.at and "idle" not in model.clips:
            hang_arms(model, np.pi * count, np.clip(w, 0, 1), 1.0, since(model, beats[0] - 4))
        for s, sign in zip(SIDES, (1, -1)):
            for n, angle in ((f"upper_arm_{s}", 0.35), (f"forearm_{s}", 0.5)):
                if n in model.at:
                    model.turn[:, model.at[n]] = mul(about((1, 0, 0), -angle * (0.5 * w + 0.5 * sign * side)), model.turn[:, model.at[n]])
        stand(model, beats[0] - 4, last)
        return int(last)
    model.lean[:, 1] += 0.09 * side
    model.yaw += 0.16 * turnabout
    _bend(model, 0.25 * side, axis=(0, 1, 0))
    squash(model, -0.09 * dip + 0.035 * w)
    return int(last)


def sway(model, first=None, last=None, seconds=3.0, angle=8.0, axis=(0, 1, 0)):
    """Bends from side to side from the foot up: plants, lamps, balloons, anything rigged with rig(model, "up").
    Without bones it leans as a whole."""
    first, last = model.span(first, last)
    f = model.frames
    wave = np.sin(2 * np.pi * (f - first) / frame_rate() / seconds) + 0.3 * np.sin(2 * np.pi * (f - first) / frame_rate() / seconds * 2.3 + 1)
    bent = np.radians(angle) * wave * model.window(first, last, 12)
    if trunk_of(model):
        _bend(model, bent, axis)
    else:
        model.lean[:, 1] += bent
    write(model)


def trunk_of(model):
    return [j for j, n in enumerate(model.names) if n.startswith(("spine_", "neck_")) or n == "head"]


def _bend(model, total, axis):
    """Shares a rotation between the joints of the trunk."""
    trunk = trunk_of(model)
    for j in trunk:
        model.turn[:, j] = mul(about(axis, np.asarray(total) / len(trunk)), model.turn[:, j])


def swim(model, first=None, last=None, seconds=0.9, angle=26.0, wave=0.9, vertical=False):
    """A wave runs from the head to the tail and grows on the way. For fish, snakes, tadpoles, dragons; `vertical` for a dolphin.
    It needs bones: those of its file, or rig(model, "long")."""
    if not model.names:
        raise ValueError(f"{model.name} has no bones: kit.asset.rig({model.name}, 'long') makes some, right after load")
    first, last = model.span(first, last)
    f = model.frames
    middle = [j for j in range(len(model.names)) if not _limb(model.names[j])]
    along = model.rest[:, 1]  # the model looks at -Y: the tail has the largest y
    lo, hi = along[middle].min(), along[middle].max()
    w = model.window(first, last, 8)
    phase = 2 * np.pi * (f - first) / frame_rate() / seconds
    wanted = np.tile([1.0, 0, 0, 0], (model.count, len(model.names), 1))
    for j in middle:
        x = (along[j] - lo) / max(hi - lo, 1e-9)
        size = np.radians(angle) * (0.18 + 0.82 * x**1.4)
        wanted[:, j] = about((1, 0, 0) if vertical else (0, 0, 1), size * np.sin(phase - 2 * np.pi * wave * x) * w)
    for j in middle:
        p = model.parents[j]
        while p >= 0 and p not in middle:
            p = model.parents[p]
        turn = wanted[:, j] if p < 0 else mul(inv(wanted[:, p]), wanted[:, j])
        model.turn[:, j] = mul(turn, model.turn[:, j])
    for j, name in enumerate(model.names):  # the fins on the sides paddle a little
        if _limb(name) and (model.parents[j] in middle or model.parents[j] < 0):
            side = np.sign(model.rest[j][0]) or 1
            model.turn[:, j] = mul(about((0, 1, 0), side * 0.25 * np.sin(phase * 0.5) * w), model.turn[:, j])
    write(model)


def _limb(name):
    return name.startswith(("wing_", "clavicle_", "upper_arm_", "forearm_", "hand_", "finger_", "thigh_", "shin_", "foot_", "toe_", "ear_", "extra_"))


def flap(model, first=None, last=None, seconds=0.55, angle=38.0, lift=0.06, glide=0.0):
    """Beats the wings: the tips follow with a delay, the body rises when the wings go down. `glide`: share of time without beats.
    The wings must be spread in the model: folded ones cannot be opened."""
    first, last = model.span(first, last)
    f, w = model.frames, model.window(first, last, 6)
    phase = 2 * np.pi * (f - first) / frame_rate() / seconds
    if glide:
        long = seconds / max(1 - glide, 0.05) * 3
        w = w * smooth(1.5 * (np.sin(2 * np.pi * (f - first) / frame_rate() / long) + 1 - 2 * glide) + 0.5)
    found = False
    for s, sign in zip(SIDES, (1, -1)):
        chain = [j for j, n in enumerate(model.names) if n.startswith(f"wing_{s}_")]
        chain = chain or [model.at[n] for n in (f"upper_arm_{s}", f"forearm_{s}", f"hand_{s}") if n in model.at]
        for i, j in enumerate(chain):
            found = True
            share = np.radians(angle) * (0.75 if i == 0 else 0.45 / max(len(chain) - 1, 1))
            beat = np.sin(phase - 0.75 * i) + (0.18 if i == 0 else 0)
            model.turn[:, j] = mul(about((0, 1, 0), -sign * share * beat * w), model.turn[:, j])
    if not found:
        raise ValueError(f"{model.name} has no wings with names: rig(model, 'wings') makes them")
    model.place[:, 2] += -lift * model.height * np.sin(phase - 0.5) * w * -1
    write(model)


def look(model, target, first=None, last=None, ease=10, limit=70):
    """Turns the head, and a little the neck, towards a place in the world, or an object. What has no head turns as a whole."""
    goal = np.array(target.matrix_world.translation if hasattr(target, "matrix_world") else target, float)
    if "head" not in model.at:
        away = goal - model.place
        turn = (np.arctan2(away[:, 0], -away[:, 1]) - model.yaw + np.pi) % (2 * np.pi) - np.pi
        model.yaw += turn * model.window(first, last, ease)
        return write(model)
    j = model.at["head"]
    whole, place = pose(model)
    here = apply(yawed(-model.yaw), goal - model.place) - place[:, j]
    side, tilt = np.arctan2(here[:, 0], -here[:, 1]), np.arctan2(here[:, 2], np.linalg.norm(here[:, :2], axis=1))
    limit = np.radians(limit)
    turn = mul(yawed(np.clip(side, -limit, limit)), about((1, 0, 0), -np.clip(tilt, -0.6, 0.6)))
    w = model.window(first, last, ease)[:, None]
    chain = [k for k in (model.at.get("neck_1"), j) if k is not None]
    for k in chain:
        model.turn[:, k] = mul(mix(np.tile([1.0, 0, 0, 0], (model.count, 1)), turn, w / len(chain)), model.turn[:, k])
    write(model)


def turn_joint(model, joint, axis, keys):
    """Turns one joint by hand: `{frame: degrees}` around an axis of the model (x to its left, -y ahead, z up). Lamps, lids, jaws."""
    j = model.at[joint]
    frames, values = zip(*sorted(keys.items()))
    x = np.interp(model.frames, frames, np.arange(len(frames)))
    k = np.minimum(x.astype(int), max(len(frames) - 2, 0))
    values = np.array([*values, values[-1]], float)
    angle = values[k] + (values[k + 1] - values[k]) * smooth(x - k)
    model.turn[:, j] = mul(about(axis, np.radians(angle)), model.turn[:, j])
    write(model)


def springs(model, joints=("tail_", "ear_", "extra_", "head_end"), stiffness=9.0, damping=0.35, limit=50.0):
    """Loose parts follow the body with a delay and swing: tails, ears, antennas, scarves. Call it last.
    `joints`: names, or how they start. `stiffness` is about how many times per second they swing, `limit` how far a whole tail or
    ear may bend, in degrees."""
    bearing = {j for j, n in enumerate(model.names) if n.startswith(("hips", "thigh", "shin", "upper_arm", "spine", "neck")) or n == "head"}
    loose = [j for j, n in enumerate(model.names) if n.startswith(tuple(joints)) and model.parents[j] >= 0 and not any(under(model, b, j) for b in bearing)]
    children = {j: [c for c, p in enumerate(model.parents) if p == j] for j in loose}
    steps, dt = 4, 1 / frame_rate() / 4
    turned = yawed(model.yaw)
    for j in loose:  # parents come first
        kids = children[j]
        tip = np.mean([model.rest[c] for c in kids], 0) if kids else model.rest[j] + (model.rest[j] - model.rest[model.parents[j]])
        arm = tip - model.rest[j]
        long = np.linalg.norm(arm)
        if long < 1e-6:
            continue
        whole, place = pose(model)
        base = apply(turned, place[:, j]) * model.scale + model.place
        aim_at = apply(mul(turned, whole[:, j]), arm)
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
        bent = between(aim_at, np.array(now))
        line, p = 1, model.parents[j]
        while p in loose:
            line, p = line + 1, model.parents[p]
        k = j
        while any(c in loose for c in children.get(k, [])):
            line, k = line + 1, next(c for c in children[k] if c in loose)
        angle = 2 * np.arccos(np.clip(bent[:, 0], -1, 1))
        most = math.radians(limit) / line
        still = np.tile([1.0, 0, 0, 0], (model.count, 1))
        bent = mix(still, bent, (most * np.tanh(angle / most) / np.maximum(angle, 1e-9))[:, None])
        full = mul(inv(turned), mul(bent, mul(turned, whole[:, j])))
        model.turn[:, j] = mul(inv(whole[:, model.parents[j]]), full)
    write(model)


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
