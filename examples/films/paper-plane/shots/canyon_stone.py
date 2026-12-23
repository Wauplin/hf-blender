"""A red stone with a hole in it: the souvenir of the canyon."""

import math

import craft
import numpy as np
from craft import Nodes, fbm


def sample(at, size):
    material, tree, shader = craft.principled("Red stone", "#A84F2C", roughness=0.9)
    n = Nodes(tree)
    z = n.split(n.coordinates())[2]
    band = n.noise(n.join(0.0, 0.0, n.math("ADD", n.math("MULTIPLY", z, 7.0), n.noise(n.coordinates(), 2.0, 3))), 1.0, 3)
    n.put(shader.inputs["Base Color"], n.ramp(band, [(0.35, "#7C2F1C"), (0.48, "#C2653A"), (0.55, "#E6B27C"), (0.65, "#9A4226")]))
    n.put(shader.inputs["Normal"], n.bump(n.noise(n.coordinates(), 9, 6), 0.5, 0.05))
    t, a = np.linspace(-0.1, 1.1, 90), np.arange(48) * 2 * math.pi / 48
    angle = math.pi * t
    spine = np.stack([np.cos(angle), t * 0, np.sin(angle) * 1.05], 1)
    way = np.stack([np.cos(angle), t * 0, np.sin(angle)], 1)
    T, A = np.meshgrid(t * 6, a, indexing="ij")
    thick = (0.36 + 0.28 * np.abs(np.cos(angle)) ** 2)[:, None] * (0.6 + 0.8 * fbm(T, np.cos(A) + 3, np.sin(A) + 3, octaves=5, seed=5))
    v = spine[:, None] + (np.cos(A)[..., None] * way[:, None] + np.sin(A)[..., None] * np.array([0, 1.25, 0])) * thick[..., None]
    stone = craft.mesh("Souvenir stone", v.reshape(-1, 3), craft.grid_faces(90, 48, True), material)
    stone.location, stone.scale, stone.rotation_euler = at, (size,) * 3, (0, 0, 0.5)
