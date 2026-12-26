"""On the CPU: the picture to judge an asset by, next to the photo it comes from."""

import numpy as np
from bake import between, covered, unit
from PIL import Image

BACKGROUND = (236, 233, 228)
LENS = 25.0  # degrees
TILE = 380  # pixels of one view, to compare takes: four fit in what a model sees at once
RADIUS = 0.7  # of any asset, at most: it is made in a cube of 1
LIGHTS = [((0.45, 0.75, 0.6), 0.75), ((-0.8, 0.25, 0.45), 0.3)]  # from the camera: right, up, towards it; strength


def sheet(light: dict, images: dict, photo: Image.Image, side: int = 640) -> Image.Image:
    """The input, then the asset from its front, its left, its back, its right, and from high up."""
    views = [draw(light, images, turn, 12, side) for turn in (20, 90, 180, 270)]
    views.append(draw(light, images, 35, 50, side))
    first = Image.new("RGB", (side, side), BACKGROUND)
    photo = photo.copy()
    photo.thumbnail((side, side), Image.LANCZOS)
    first.paste(photo, ((side - photo.width) // 2, (side - photo.height) // 2), photo if photo.mode == "RGBA" else None)
    result = Image.new("RGB", (side * 3, side * 2), BACKGROUND)
    for i, view in enumerate([first, *views]):
        result.paste(view, (side * (i % 3), side * (i // 3)))
    return result


def front_back(light: dict, images: dict) -> Image.Image:
    """The front above, the back below, always at the same scale: every asset is made in the same cube. See shared/sheet.py."""
    result = Image.new("RGB", (TILE, 2 * TILE), BACKGROUND)
    for i, turn in enumerate((20, 200)):
        result.paste(draw(light, images, turn, 12, TILE, RADIUS), (0, i * TILE))
    return result


def draw(light: dict, images: dict, turn: float, height: float, side: int, radius: float | None = None) -> Image.Image:
    """The asset from `turn` degrees around it (0: its front, 90: from +x) and `height` degrees above. Twice as large, then
    reduced: soft edges. `radius`: how far from its middle the picture reaches, else to its farthest point."""
    size = side * 2
    points, faces = light["points"], light["faces"]
    right, up, towards = camera(turn, height)
    centre = (points.min(0) + points.max(0)) / 2
    radius = radius or np.linalg.norm(points - centre, axis=1).max()
    far = radius / np.sin(np.radians(LENS / 2))
    local = (points - centre) @ np.stack([right, up, towards], 1)
    depth = far - local[:, 2]
    scale = size / 2 / np.tan(np.radians(LENS / 2)) / depth
    screen = np.stack([size / 2 + local[:, 0] * scale, size / 2 - local[:, 1] * scale], 1)
    corners = screen[faces]
    a, b = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    faces = faces[a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0] < 0]  # those that look at the camera
    pixel, face, weights = covered(screen, faces, size, size)
    near = np.argsort((depth[faces[face]] * weights).sum(1), kind="stable")
    pixel, first = np.unique(pixel[near], return_index=True)
    corners, weights = faces[face[near][first]], weights[near][first]
    colour = shade(light, images, corners, weights, np.stack([right, up, towards]))
    image = np.full((size * size, 3), BACKGROUND, np.uint8)
    image[pixel] = colour
    return Image.fromarray(image.reshape(size, size, 3)).resize((side, side), Image.LANCZOS)


def camera(turn: float, height: float):
    t, h = np.radians(turn), np.radians(height)
    towards = np.array([np.sin(t) * np.cos(h), np.sin(h), np.cos(t) * np.cos(h)])
    right = np.array([np.cos(t), 0, -np.sin(t)])
    return right, np.cross(towards, right), towards


def shade(light: dict, images: dict, corners: np.ndarray, weights: np.ndarray, axes: np.ndarray) -> np.ndarray:
    size = len(images["colour"])
    uv = (between(light["uv"], corners, weights) * size).astype(int).clip(0, size - 1)
    colour, rough_metal, bump = (
        images[name][uv[:, 1], uv[:, 0]] / 255.0 for name in ("colour", "rough_metal", "normal")
    )
    up = unit(between(light["normals"], corners, weights))
    along = between(light["tangents"], corners, weights)
    other = np.sign(along[:, 3:]) * np.cross(up, along[:, :3])
    bump = bump * 2 - 1
    normal = unit(bump[:, :1] * along[:, :3] + bump[:, 1:2] * other + bump[:, 2:] * up) @ axes.T
    linear, rough, metal = colour**2.2, rough_metal[:, 1:2], rough_metal[:, 2:]
    base = 0.45 + 0.15 * normal[:, 1:2]  # the sky is brighter than the ground
    shine = np.zeros_like(rough)
    for direction, strength in LIGHTS:
        direction = np.array(direction) / np.linalg.norm(direction)
        base = base + strength * np.maximum(normal @ direction, 0)[:, None]
        half = unit((direction + [0, 0, 1])[None])[0]
        sharp = 2 / np.maximum(rough, 0.15) ** 4
        shine += strength * np.maximum(normal @ half, 0)[:, None] ** sharp * (1 - rough) ** 2
    result = linear * base * (1 - 0.3 * metal) + shine * (0.35 * (1 - metal) + linear * 2 * metal)
    return (result.clip(0, 1) ** (1 / 2.2) * 255).round().astype(np.uint8)
