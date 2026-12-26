"""Part of kit.asset: a model that sings. The words of the song move the head, the body and the arms."""

import json
import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

from ._asset_math import about, apply, between, blur, frame_rate, inv, mix, mul, smooth
from ._asset_model import MARGIN, SIDES, play, pose, write, write_keys
from ._asset_walk import hang_arms, legs, squash, stand

VOWELS = {"a": (0.85, 1.0), "o": (0.6, 0.95), "e": (1.0, 0.6), "i": (1.05, 0.42), "y": (1.0, 0.42), "u": (0.5, 0.55)}  # width, height


def sing(model, words, start=None, amount=1.0, mouth=False):
    """Sings with the whole body: the head nods and the body bobs on every sung word, arms open and the chin goes up on the long ones,
    and it leans to the other side every few words. For anything: with a skeleton the feet stay on the floor, a lamp or a toaster
    squashes and stretches.

    `words`: `ctx.words`, [(text, first frame, last frame)]. Also the captions of a song, a file or its list of words, whose seconds
    count from the frame `start` (the first of the scene by default). `amount`: 0.5 for a shy singer, 1.5 for a loud one.
    `mouth=True` also draws a cartoon mouth, see `mouth`. Returns the frame of the last word."""
    spans = word_frames(model, words, start)
    if not spans:
        print(f"{model.name}: no words to sing in this shot")
        return model.first
    if mouth:
        draw_mouth(model, spans)
    beat, held, side, on = _delivery(model, spans)
    beat, held, side = beat * amount, held * amount, side * amount
    if legs(model) and "hips" in model.at:
        _with_the_body(model, beat, held, side, on)
    else:
        _with_the_whole(model, beat, held, side)
    return int(spans[-1][1])


def word_frames(model, words, start=None):
    """[(first frame, last frame, text)] of the words, from any of the forms that `sing` takes."""
    if isinstance(words, (str, Path)):
        words = json.loads(Path(words).read_text())
    words = words.get("words", []) if isinstance(words, dict) else words
    start, fps, found = model.first if start is None else start, frame_rate(), []
    for word in words:
        if isinstance(word, dict):
            text, a, b = word["text"], start + word["start"] * fps, start + word["end"] * fps
        elif isinstance(word[0], str):
            text, a, b = word  # scene frames
        else:
            a, b, text = start + word[0] * fps, start + word[1] * fps, word[2]
        if any(c.isalnum() for c in text):
            found.append((a, max(b, a + 2), text))
    return sorted(found)


def _delivery(model, spans):
    """How the words are sung, per frame: (a pulse on each word, long notes, the side to lean to from -1 to 1, singing at all)."""
    f, fps = model.frames, frame_rate()
    beat, held, side, on = (np.zeros(model.count) for _ in range(4))
    lines = [[spans[0]]]
    for before, span in zip(spans, spans[1:]):
        lines.append([span]) if span[0] - before[1] > 0.45 * fps or len(lines[-1]) >= 4 else lines[-1].append(span)
    for number, line in enumerate(lines):
        around = smooth((f - line[0][0]) / (0.3 * fps) + 0.7) * smooth((line[-1][1] - f) / (0.4 * fps) + 1)
        on = np.maximum(on, around)
        side += around * (1 if number % 2 else -1)
    last = -math.inf
    for a, b, _ in spans:
        long = b - a > 0.55 * fps
        t = (f - a) / fps
        if a - last > 0.2 * fps:  # words that rush by share one nod
            pulse = smooth(t / 0.1 + 0.6) * np.exp(-np.maximum(t - 0.05, 0) / 0.16)
            beat, last = np.maximum(beat, pulse * (0.5 if long else 1)), a
        if long:
            held = np.maximum(held, smooth((t - 0.05) / 0.25) * smooth((b - f) / (0.3 * fps) + 0.6))
    return blur(beat, 1), held, blur(side, max(2, round(0.12 * fps))), on


def _with_the_body(model, beat, held, side, on):
    first = model.start
    if np.abs(model.turn[..., 1:]).max() < 1e-6:  # nothing moves it yet
        if "idle" in model.clips:
            play(model, "idle")
        elif "upper_arm_L" in model.at:
            hang_arms(model, model.frames * 0.0, on * 0, 1.0, np.ones(model.count, bool))
    calm = _calm(model)  # legs that walk, dance or kick keep their steps and their arms: only the head and the back sing
    leg = np.mean([model.rest[t][2] - model.rest[a][2] for _, t, _, a in legs(model)])
    two = len(legs(model)) == 2
    model.slide += np.stack([0.10 * leg * side, 0 * beat, -leg * (0.13 * beat - 0.03 * held)], -1) * calm[:, None]
    spine = [n for n in model.names if n.startswith("spine_")]
    _lean(model, ["hips"], (0, 1, 0), 0.06 * side * two)
    _lean(model, spine, (1, 0, 0), (0.10 * beat - 0.16 * held) * (1 if two else 0.3))
    _lean(model, spine, (0, 1, 0), 0.10 * side * two)
    _head(model, 0.30 * beat - 0.30 * held, 0.13 * side)
    if two:
        for s, sign in zip(SIDES, (1, -1)):
            mine = np.clip(sign * side, 0, 1.2)  # the arm of this line; both on a long note
            _gesture(model, s, sign, np.clip(0.75 * mine + 0.12 * on, 0, 1) * calm, np.clip(held, 0, 1) * calm, beat * calm)
    stand(model, first, share=calm)


def _calm(model):
    """1 where the legs stand still, 0 where another motion uses them."""
    busy = np.zeros(model.count)
    for _, thigh, *_ in legs(model):
        for j in {thigh, max(model.parents[thigh], 0)}:
            q = model.turn[:, j]
            step = 2 * np.arccos(np.clip(np.abs(np.sum(q[1:] * q[:-1], -1)), 0, 1)) * frame_rate()  # radians per second
            busy[1:] = np.maximum(busy[1:], step)
    moved = np.linalg.norm(np.diff(model.place, axis=0), axis=1) * frame_rate() / model.height
    busy[1:] = np.maximum(busy[1:], moved)
    around = np.pad(busy, MARGIN // 3, "edge")
    reach = 2 * (MARGIN // 3) + 1
    return 1 - blur(smooth(np.array([around[i : i + reach].max() for i in range(model.count)]) / 0.8 - 0.3), 5)


def _with_the_whole(model, beat, held, side):
    trunk = [n for n in model.names if n.startswith(("spine_", "neck_")) or n == "head"]
    _lean(model, trunk, (1, 0, 0), 0.35 * beat - 0.35 * held)
    _lean(model, trunk, (0, 1, 0), 0.2 * side)
    model.lean[:, 0] += (0.13 * beat - 0.17 * held) * (0.4 if trunk else 1)
    model.lean[:, 1] += 0.10 * side
    model.yaw += 0.16 * side
    squash(model, 0.13 * held - 0.12 * beat)


def _lean(model, joints, axis, angle):
    """Shares an angle, in radians, between joints. x: positive looks down; y: positive leans to its left."""
    for name in joints:
        j = model.at[name]
        model.turn[:, j] = mul(about(axis, np.asarray(angle) / len(joints)), model.turn[:, j])


def _head(model, down, side):
    chain = [n for n in ("neck_1", "head") if n in model.at] or [n for n in model.names if n.startswith("spine_")][-1:]
    _lean(model, chain, (1, 0, 0), down)
    _lean(model, chain, (0, 1, 0), side)


def _gesture(model, s, sign, lift, wide, beat):
    """An arm that opens in front of the body, and higher and wider on a long note. It never crosses the body."""
    if f"upper_arm_{s}" not in model.at or f"forearm_{s}" not in model.at:
        return
    shoulder, elbow = model.at[f"upper_arm_{s}"], model.at[f"forearm_{s}"]
    hand = model.at.get(f"hand_{s}")
    bones = [(shoulder, model.rest[elbow] - model.rest[shoulder], (0.62, -0.42, -0.66), (0.88, -0.30, 0.02))]
    if hand is not None:
        bones.append((elbow, model.rest[hand] - model.rest[elbow], (0.50, -0.72, 0.25), (0.72, -0.42, 0.62)))
    weight = np.maximum(lift, wide)[:, None]
    for j, bone, low, high in bones:
        whole, _ = pose(model)
        goal = np.array(low) + (np.array(high) - low) * wide[:, None] + np.array([0, 0, 0.35]) * beat[:, None] * (j == elbow)
        now = apply(whole[:, j], bone)
        turned = mul(mix(np.tile([1.0, 0, 0, 0], (model.count, 1)), between(now, goal * [sign, 1, 1]), weight), whole[:, j])
        model.turn[:, j] = mul(inv(whole[:, model.parents[j]]), turned)


def nod(model, frames, degrees=16.0):
    """Nods at these frames: a yes, or the beats of a song. What has no head bows a little."""
    f, fps, down = model.frames, frame_rate(), np.zeros(model.count)
    for frame in frames:
        t = (f - frame) / fps
        down = np.maximum(down, smooth(t / 0.14 + 0.8) * smooth(1.2 - t / 0.35))
    if "head" in model.at:
        _head(model, math.radians(degrees) * down, 0)
    else:
        model.lean[:, 0] += math.radians(degrees) * 0.6 * down
    write(model)


# ---------------------------------------------------------------- a mouth


def mouth(model, words, start=None, at=None, size=0.085, inside="#6B1420", tongue="#E9737C", teeth=True):
    """Draws a cartoon mouth on the face, open on each syllable of the words (as for `sing`), gone in between.

    Look at one frame before you keep it: a generated model has no inside of a mouth, so this is a drawing laid on the skin. It suits a
    plain face (a robot, a blob, a toaster); on a face that has a mouth of its own, or a muzzle, `sing` alone looks better. The place
    is a guess: correct it with `at`=(to its left, above the floor), shares of the height. `size`: its width, share of the height."""
    return draw_mouth(model, word_frames(model, words, start), at, size, inside, tongue, teeth)


def draw_mouth(model, spans, at=None, size=0.085, inside="#6B1420", tongue="#E9737C", teeth=True):
    head = "head" if "head" in model.at else None
    if model.rig:  # the face is measured and the mouth fixed in the rest pose
        pose_of, model.rig.data.pose_position = model.rig.data.pose_position, "REST"
    target, place, normal = _face(model, at or _mouth_place(model, head))
    lips = bpy.data.objects.new(f"{model.name} mouth", _mouth_shape(model, inside, tongue, teeth))
    holder = bpy.data.objects.new(f"{model.name} mouth place", None)
    holder.empty_display_size = 0.02 * model.height
    for obj in (lips, holder):
        bpy.context.scene.collection.objects.link(obj)
    aim = Vector((normal.x * 0.5, normal.y, normal.z * 0.5)).to_track_quat("Z", "Y").to_matrix().to_4x4()
    _hold(model, holder, head, model.root.matrix_world @ Matrix.Translation(place + normal * 0.02 * model.height) @ aim)
    if model.rig:
        model.rig.data.pose_position = pose_of
    lips.parent = holder
    wrap = lips.modifiers.new("On the face", "SHRINKWRAP")
    wrap.target, wrap.wrap_method, wrap.use_project_z = target, "PROJECT", True
    wrap.use_negative_direction, wrap.use_positive_direction = True, True
    wrap.project_limit, wrap.offset = 0.15 / size, 0.004 / size  # in the space of the mouth, which is `size` heights wide
    lips.visible_shadow = False
    wide, high = _visemes(model, spans)
    width = size * model.height / max(holder.matrix_world.to_scale()[0], 1e-9)
    write_keys(lips, "scale", model.frames.astype(np.float32), np.stack([width * wide, width * np.maximum(0.75 * high, 0.002), np.full(model.count, width)], -1))
    return lips


def _visemes(model, spans):
    """Width and height of the mouth per frame: one opening per syllable, shaped by its vowel."""
    f = model.frames
    wide, high = np.full(model.count, 0.6), np.zeros(model.count)
    for a, b, word in spans:
        letters = [c for c in word.lower() if c.isalpha()]
        vowels = [c for i, c in enumerate(letters) if c in VOWELS and (i == 0 or letters[i - 1] not in VOWELS)] or ["e"]
        slot = (b - a) / len(vowels)
        for i, vowel in enumerate(vowels):
            begin, end = a + i * slot, a + (i + 1) * slot
            shape = smooth((f - begin) / min(2.5, slot / 2)) * smooth((end - f) / min(3.0, slot / 2))
            w, h = VOWELS[vowel]
            high, wide = np.maximum(high, h * shape), wide + (w - wide) * shape
    return wide, high


def _mouth_place(model, head):
    low = model.rest[model.at[head]][2] / model.height if head else 0.4
    arms = [model.rest[model.at[n]][2] / model.height for n in ("upper_arm_L", "upper_arm_R") if n in model.at]
    if arms and low - max(arms) > 0.2:  # no neck, the face is on the body: the mouth is between the arms
        return 0.0, max(arms)
    return 0.0, low + 0.16 * (1 - low)


def _face(model, spot):
    """(object, place, normal) of the skin at a spot of the front, in the space of the model."""
    bpy.context.view_layer.update()  # the places written by the functions called before
    root, hit = model.root.matrix_world.copy(), None
    ray = Vector((spot[0] * model.height, -10 * model.height, spot[1] * model.height))
    for obj in model.meshes:
        back = (root.inverted() @ obj.matrix_world).inverted()
        found, place, normal, _ = obj.ray_cast(back @ ray, (back.to_3x3() @ Vector((0, 1, 0))).normalized())
        if found:
            place, normal = back.inverted() @ place, (back.inverted().to_3x3() @ normal).normalized()
            if hit is None or place.y < hit[1].y:
                hit = obj, place, normal
    if hit is None:
        raise ValueError(f"no face at {spot}: move the mouth with at=")
    return hit


def _hold(model, holder, head, where):
    """Fixes the mouth to the head."""
    holder.parent = model.root
    if head:
        holder.parent, holder.parent_type, holder.parent_bone = model.rig, "BONE", head
    bpy.context.view_layer.update()
    holder.matrix_world = where


def _mouth_shape(model, inside, tongue, teeth):
    """A smile that is open: flat above, round below, one unit wide and high, with teeth and a tongue painted on it."""
    rings, count, points, places = 8, 48, [(0, 0, 0)], [(0.5, 0.5)]
    for r in range(1, rings + 1):
        for k in range(count):
            a = 2 * math.pi * k / count
            x, y = math.copysign(abs(math.cos(a)) ** 0.8, math.cos(a)), math.sin(a)
            y = 0.62 * y if y > 0 else y  # flatter above
            points.append((x * r / rings / 2, y * r / rings / 2, 0))
            places.append((0.5 + points[-1][0], 0.5 + points[-1][1]))
    faces = [(0, 1 + k, 1 + (k + 1) % count) for k in range(count)]
    faces += [(1 + (r - 1) * count + k, 1 + r * count + k, 1 + r * count + (k + 1) % count, 1 + (r - 1) * count + (k + 1) % count) for r in range(1, rings) for k in range(count)]
    mesh = bpy.data.meshes.new(f"{model.name} mouth")
    mesh.from_pydata(points, [], faces)
    layer = mesh.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.array([places[loop.vertex_index] for loop in mesh.loops], np.float32).ravel())
    material = bpy.data.materials.new(f"{model.name} mouth")
    tree = material.node_tree
    shader, image = tree.nodes["Principled BSDF"], tree.nodes.new("ShaderNodeTexImage")
    image.image = _painting(f"{model.name} mouth", inside, tongue, teeth)
    shader.inputs["Roughness"].default_value = 0.55
    tree.links.new(image.outputs["Color"], shader.inputs["Base Color"])
    mesh.materials.append(material)
    return mesh


def _painting(name, inside, tongue, teeth, size=256):
    y, x = np.mgrid[0:size, 0:size] / (size - 1) - 0.5
    colour = lambda text: np.array([int(text[i : i + 2], 16) for i in (1, 3, 5)]) / 255  # noqa: E731
    picture = np.ones((size, size, 4), np.float32)
    picture[..., :3] = colour(inside)
    soft = lambda d: np.clip(d * size / 2 + 0.5, 0, 1)[..., None]  # noqa: E731
    lick = soft(0.24 - np.hypot(x / 1.35, y + 0.42))
    picture[..., :3] = picture[..., :3] * (1 - lick) + colour(tongue) * lick
    if teeth:
        row = soft(y - 0.17)
        picture[..., :3] = picture[..., :3] * (1 - row) + 0.96 * row
    image = bpy.data.images.new(name, size, size)
    image.pixels.foreach_set(picture.ravel())
    image.pack()
    return image
