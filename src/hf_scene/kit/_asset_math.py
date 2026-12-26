"""Part of kit.asset: rotations as arrays of quaternions (w, x, y, z), and soft curves over the frames."""

import bpy
import numpy as np


def mul(a, b):
    aw, ax, ay, az = np.moveaxis(np.asarray(a, float), -1, 0)
    bw, bx, by, bz = np.moveaxis(np.asarray(b, float), -1, 0)
    return np.stack([aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw], -1)  # fmt: skip


def inv(q):
    return np.asarray(q) * [1, -1, -1, -1]


def about(axis, angle):
    """Rotation by `angle` (radians, may be an array) around an axis."""
    axis, angle = np.asarray(axis, float), np.asarray(angle, float)
    axis = axis / np.maximum(np.linalg.norm(axis, axis=-1, keepdims=True), 1e-12)
    return np.concatenate([np.cos(angle / 2)[..., None], np.sin(angle / 2)[..., None] * axis * np.ones((*angle.shape, 1))], -1)


def apply(q, v):
    u, w = q[..., 1:], q[..., :1]
    twice = 2 * np.cross(u, v)
    return v + w * twice + np.cross(u, twice)


def between(a, b):
    """The smallest rotation from the directions a to the directions b."""
    a = a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)
    b = b / np.maximum(np.linalg.norm(b, axis=-1, keepdims=True), 1e-12)
    q = np.concatenate([1 + np.sum(a * b, -1, keepdims=True), np.cross(a, b)], -1)
    q[q[..., 0] < 1e-6] = (0, 0, 0, 1)
    return unit(q)


def unit(q):
    return q / np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-12)


def mix(a, b, weight):
    """From a to b, the short way."""
    b = np.where(np.sum(a * b, -1, keepdims=True) < 0, -b, b)
    return unit(a + (b - a) * weight)


def yawed(angle):
    """Rotation around the vertical."""
    return about((0, 0, 1), np.asarray(angle, float))


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def blur(values, radius):
    """A soft moving average over the frames."""
    if radius < 1:
        return values
    kernel = np.hanning(2 * radius + 3)[1:-1]
    padded = np.concatenate([np.repeat(values[:1], radius, 0), values, np.repeat(values[-1:], radius, 0)])
    flat = padded.reshape(len(padded), -1)
    done = np.stack([np.convolve(c, kernel / kernel.sum(), "valid") for c in flat.T], -1)
    return done.reshape(values.shape)


def frame_rate():
    return bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
