"""On the CPU: puts the object on its feet, turns it to the front, writes the GLB. glTF: metres, y up, the front looks at +z."""

import io
import json
import struct

import numpy as np

FLOAT, INTEGER, POINTS, INDICES = 5126, 5125, 34962, 34963


def around_x(degrees: float) -> np.ndarray:
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def around_y(degrees: float) -> np.ndarray:
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def around_z(degrees: float) -> np.ndarray:
    c, s = np.cos(np.radians(degrees)), np.sin(np.radians(degrees))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def stand(points: np.ndarray):
    """The model leaves the object as the camera saw it, often from above. Finds the tilt, and the small roll, that put it on its
    feet: the largest base under its centre of mass. Returns the rotation, and {"tilt", "roll", "base", "sink"}."""
    from scipy.spatial import ConvexHull

    outline = points[ConvexHull(points).vertices]
    middle, size = points.mean(0), np.ptp(points, 0).max()

    def base(tilt, roll):
        """A bottom that the photo does not show often bulges: three tolerances, so that its rim counts too."""
        turn = around_x(tilt) @ around_z(roll)
        turned, centre, total = outline @ turn.T, (turn @ middle)[[0, 2]], 0
        for tolerance, weight in ((0.01, 0.15), (0.025, 0.2), (0.05, 0.65)):
            contact = turned[turned[:, 1] < turned[:, 1].min() + tolerance * size][:, [0, 2]]
            if len(contact) < 3 or np.linalg.matrix_rank(contact - contact[0], tol=1e-4 * size) < 2:
                continue
            hull = ConvexHull(contact)
            steady = (hull.equations[:, :2] @ centre + hull.equations[:, 2]).max() < 0.03 * size
            total += weight * hull.volume * (1 if steady else 0.2)
        return total * (1 - 0.02 * abs(roll)), tilt, roll

    _, tilt, roll = max(base(tilt, roll) for tilt in range(5, -61, -1) for roll in range(-8, 9, 2))
    near = [(t, r) for t in np.arange(tilt - 1, tilt + 1.01, 0.25) for r in np.arange(roll - 2, roll + 2.01, 0.5)]
    best, tilt, roll = max(base(*angles) for angles in near)
    turn = around_x(tilt) @ around_z(roll)
    found = {"tilt": float(tilt), "roll": float(roll), "base": round(float(best / size**2), 4)}
    return turn, {**found, "sink": bulge(outline @ turn.T, size)}


def bulge(outline: np.ndarray, size: float) -> float:
    """How far a rounded bottom must go into the ground for the object to stand on what it really stands on."""
    from scipy.spatial import ConvexHull

    height, areas = outline[:, 1] - outline[:, 1].min(), []
    levels = np.arange(1, 11) * 0.005
    for level in levels:
        contact = outline[height < level * size][:, [0, 2]]
        areas.append(ConvexHull(contact, qhull_options="QJ").volume if len(contact) > 3 else 0)
    deep = next(i for i, area in enumerate(areas) if area >= 0.6 * areas[-1]) * 0.005
    return float(deep * size) if deep > 0.016 else 0.0


def boxy(points: np.ndarray, faces: np.ndarray) -> tuple[float, float]:
    """(turn, strength): the turn around the vertical, at most 45 degrees, that lines the walls of the object up with the axes, and
    how much its walls agree on it: 0 for a ball, 1 for a box."""
    corners = points[faces]
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    area = np.linalg.norm(normal, axis=1)
    wall = np.hypot(normal[:, 0], normal[:, 2]) > 0.8 * area
    angle = np.arctan2(normal[wall, 0], normal[wall, 2])  # from +z towards +x
    total = (area[wall] * np.exp(4j * angle)).sum() / max(area[wall].sum(), 1e-12)
    return float(-np.degrees(np.angle(total)) / 4), float(abs(total))


def stats(points: np.ndarray, faces: np.ndarray) -> dict:
    """Whether the surface is closed, and in how many pieces it is. Points at the same place count as one."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    _, place = np.unique(np.round(points / (np.ptp(points) * 1e-6)).astype(np.int64), axis=0, return_inverse=True)
    faces = place.ravel()[faces]
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    _, count = np.unique(edges[:, 0] * (faces.max() + 1) + edges[:, 1], return_counts=True)
    size = (faces.max() + 1,) * 2
    pieces, _ = connected_components(coo_matrix((np.ones(len(edges)), edges.T), shape=size), directed=False)
    return {"open_edges": int((count == 1).sum()), "pieces": int(pieces)}


def write(light: dict, images: dict, extras: dict, quality: int = 92) -> bytes:
    """One mesh, one material, its textures as JPEG: read by every viewer, and by Blender."""
    from PIL import Image

    chunks, views, accessors = [], [], []

    def view(data: bytes, **more) -> int:
        views.append({"buffer": 0, "byteOffset": sum(map(len, chunks)), "byteLength": len(data), **more})
        chunks.append(data + b"\0" * (-len(data) % 4))
        return len(views) - 1

    def accessor(array: np.ndarray, kind: str, component: int, target: int, **more) -> int:
        number = view(array.tobytes(), target=target)
        count = array.size if kind == "SCALAR" else len(array)
        accessors.append({"bufferView": number, "componentType": component, "count": count, "type": kind, **more})
        return len(accessors) - 1

    points = light["points"].astype(np.float32)
    bounds = {"min": points.min(0).tolist(), "max": points.max(0).tolist()}
    attributes = {
        "POSITION": accessor(points, "VEC3", FLOAT, POINTS, **bounds),
        "NORMAL": accessor(light["normals"].astype(np.float32), "VEC3", FLOAT, POINTS),
        "TANGENT": accessor(light["tangents"].astype(np.float32), "VEC4", FLOAT, POINTS),
        "TEXCOORD_0": accessor(light["uv"].astype(np.float32), "VEC2", FLOAT, POINTS),
    }
    indices = accessor(light["faces"].astype(np.uint32), "SCALAR", INTEGER, INDICES)
    pictures = []
    for name in ("colour", "rough_metal", "normal"):
        file = io.BytesIO()
        Image.fromarray(images[name]).save(file, "JPEG", quality=quality, subsampling=0)
        pictures.append({"bufferView": view(file.getvalue()), "mimeType": "image/jpeg", "name": name})
    material = {
        "name": "asset",
        "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 1}},
        "normalTexture": {"index": 2},
    }
    primitive = {"attributes": attributes, "indices": indices, "material": 0}
    document = {
        "asset": {"version": "2.0", "generator": "hf-blender"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": "asset", "mesh": 0, "extras": extras}],
        "meshes": [{"name": "asset", "primitives": [primitive]}],
        "materials": [material],
        "textures": [{"source": i, "sampler": 0} for i in range(3)],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
        "images": pictures,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": sum(map(len, chunks))}],
    }
    text = json.dumps(document, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    body = b"".join(chunks)
    head = struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(body))
    return b"".join(
        [head, struct.pack("<I4s", len(text), b"JSON"), text, struct.pack("<I4s", len(body), b"BIN\0"), body]
    )
