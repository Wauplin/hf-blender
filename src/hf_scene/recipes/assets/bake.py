"""On the CPU: the textures of the light mesh, from the voxels (colour, metal, roughness) and from the fine mesh (normals)."""

from concurrent.futures import ThreadPoolExecutor

import numpy as np

AT_ONCE = 4_000_000  # pixels tried by one thread


def covered(points: np.ndarray, faces: np.ndarray, width: int, height: int):
    """The pixels whose centre is in a triangle: their rank (row x width + column), the face, the weights of its three corners.
    A pixel comes once for each triangle that covers it."""
    a, b, c = (points[faces[:, i]].astype(np.float32) for i in range(3))
    limit = np.array([width, height])
    low = np.clip(np.floor(np.minimum(np.minimum(a, b), c)), 0, limit - 1).astype(np.int64)
    high = np.clip(np.ceil(np.maximum(np.maximum(a, b), c)), 1, limit).astype(np.int64)
    double_area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    boxes = np.where(np.abs(double_area) > 1e-9, np.maximum(high - low, 0).prod(1), 0)
    ends = np.cumsum(boxes)
    parts = np.split(np.arange(len(faces)), np.searchsorted(ends, np.arange(AT_ONCE, ends[-1], AT_ONCE)))

    def part(which):
        face = np.repeat(which, boxes[which])
        rank = np.arange(len(face)) - np.repeat(np.cumsum(boxes[which]) - boxes[which], boxes[which])
        across = (high - low)[face, 0]
        x, y = low[face, 0] + rank % across, low[face, 1] + rank // across
        p = np.stack([x + 0.5, y + 0.5], 1).astype(np.float32) - a[face]
        ab, ac = (b - a)[face], (c - a)[face]
        wb = (p[:, 0] * ac[:, 1] - ac[:, 0] * p[:, 1]) / double_area[face]
        wc = (ab[:, 0] * p[:, 1] - p[:, 0] * ab[:, 1]) / double_area[face]
        inside = (wb >= -1e-4) & (wc >= -1e-4) & (wb + wc <= 1.0001)
        wb, wc = wb[inside], wc[inside]
        return (y * width + x)[inside], face[inside], np.stack([1 - wb - wc, wb, wc], 1)

    with ThreadPoolExecutor(8) as pool:
        return tuple(np.concatenate(columns) for columns in zip(*pool.map(part, parts), strict=True))


def between(values: np.ndarray, faces: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """Values of the points, at places inside the faces."""
    return np.einsum("nk,nkc->nc", weights, values[faces])


def unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)


def normals_of(points: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Smooth normals. Points at the same place share theirs, so that no seam of the texture shows."""
    _, place = np.unique(np.round(points / (np.ptp(points) * 1e-5)).astype(np.int64), axis=0, return_inverse=True)
    corners, place = points[faces], place.ravel()[faces]
    across = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    total = np.stack(
        [np.bincount(place.ravel(), np.repeat(across[:, i], 3), minlength=len(points)) for i in range(3)], 1
    )
    result = np.empty_like(points)
    result[faces] = unit(total)[place]
    return result.astype(np.float32)


def tangents_of(points: np.ndarray, faces: np.ndarray, uv: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """The direction in which the texture runs at each point, and on which side its other axis is. As glTF wants them."""
    p, q = points[faces], uv[faces]
    e1, e2, d1, d2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
    area = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    area = np.where(np.abs(area) < 1e-20, 1e-20, area)[:, None]
    along, other = (d2[:, 1:] * e1 - d1[:, 1:] * e2) / area, (d1[:, :1] * e2 - d2[:, :1] * e1) / area
    along, other = (
        np.stack([np.bincount(faces.ravel(), np.repeat(v[:, i], 3), minlength=len(points)) for i in range(3)], 1)
        for v in (along, other)
    )
    along = unit(along - normals * (normals * along).sum(1, keepdims=True))
    side = np.where((np.cross(normals, along) * other).sum(1) < 0, -1, 1)
    return np.concatenate([along, side[:, None]], 1).astype(np.float32)


def nearest(points: np.ndarray, places: np.ndarray, count: int = 4):
    """The nearest points to each place, and their weights."""
    from scipy.spatial import cKDTree

    distance, which = cKDTree(points, balanced_tree=False, compact_nodes=False).query(places, k=count, workers=-1)
    weights = 1 / np.maximum(distance, 1e-6).astype(np.float32) ** 2
    return which, weights


def textures(light: dict, fine: dict, voxels: dict, size: int) -> dict:
    """{"colour", "rough_metal", "normal"}: arrays [size, size, 3] of bytes. `light` has points, faces, uv, normals, tangents."""
    faces = light["faces"]
    texel, face, weights = covered(light["uv"] * size, faces, size, size)
    texel, first = np.unique(texel, return_index=True)
    corners, weights = faces[face[first]], weights[first]
    places = between(light["points"], corners, weights)
    with ThreadPoolExecutor(2) as pool:
        materials = pool.submit(materials_at, places, voxels)
        bumps = pool.submit(bumps_at, places, light, fine, corners, weights)
        materials, bumps = materials.result(), bumps.result()
    # colour, metal, roughness -> colour, then what glTF reads: nothing, roughness, metal
    layers = np.concatenate([materials[:, :3], np.zeros((len(texel), 1)), materials[:, [4, 3]], bumps * 0.5 + 0.5], 1)
    layers = spread(texel, (layers.clip(0, 1) * 255).round().astype(np.uint8), size)
    return {"colour": layers[..., :3], "rough_metal": layers[..., 3:6], "normal": layers[..., 6:]}


def materials_at(places: np.ndarray, voxels: dict) -> np.ndarray:
    centres = (voxels["cells"].astype(np.float32) + 0.5) / voxels["size"] - 0.5
    which, weights = nearest(centres, places)
    weights /= weights.sum(1, keepdims=True)
    return np.einsum("nk,nkc->nc", weights, voxels["values"][which].astype(np.float32) / 255)


def bumps_at(places: np.ndarray, light: dict, fine: dict, corners: np.ndarray, weights: np.ndarray) -> np.ndarray:
    """The normals of the fine mesh as seen from the light one."""
    up = unit(between(light["normals"], corners, weights))
    along = between(light["tangents"], corners, weights)
    side = np.sign(along[:, 3:])
    along = unit(along[:, :3] - up * (up * along[:, :3]).sum(1, keepdims=True))
    which, weights = nearest(fine["points"], places)
    normals = fine["normals"][which].astype(np.float32)
    weights = weights * np.maximum(np.einsum("nkc,nc->nk", normals, up), 0)  # not the other side of a thin part
    real = np.einsum("nk,nkc->nc", weights, normals)
    real[weights.sum(1) <= 0] = up[weights.sum(1) <= 0]
    real = unit(real)
    return np.stack([(real * axis).sum(1) for axis in (along, side * np.cross(up, along), up)], 1)


def spread(texel: np.ndarray, values: np.ndarray, size: int) -> np.ndarray:
    """An image of these texels. The empty ones take the nearest colour, so that no seam shows between two pieces."""
    from scipy.ndimage import distance_transform_edt

    empty = np.ones(size * size, bool)
    empty[texel] = False
    image = np.zeros((size * size, values.shape[1]), np.uint8)
    image[texel] = values
    row, column = distance_transform_edt(empty.reshape(size, size), return_distances=False, return_indices=True)
    return image.reshape(size, size, -1)[row, column]
