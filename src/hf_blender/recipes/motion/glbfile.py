"""Just enough of glTF 2.0 for the scripts of this folder: read a GLB, add arrays to it, write it. Needs numpy only."""

import json
import struct
from pathlib import Path

import numpy as np

TYPES = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
SIZES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class Glb:
    """Just enough of glTF 2.0 to read the triangles of a file and to add a skin to it."""

    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[:4] != b"glTF":
            raise SystemExit(f"{path} is not a GLB file")
        size = struct.unpack_from("<I", data, 12)[0]
        self.json = json.loads(data[20 : 20 + size])
        start = 20 + size
        self.bin = bytearray(data[start + 8 : start + 8 + struct.unpack_from("<I", data, start)[0]]) if len(data) > start else bytearray()
        packed = {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_mesh_quantization"} & set(self.json.get("extensionsRequired", []))
        if packed:
            raise SystemExit(f"{path} uses {', '.join(packed)}: open it in Blender and export it again without compression")

    def read(self, index):
        accessor = self.json["accessors"][index]
        kind, width = np.dtype(TYPES[accessor["componentType"]]), SIZES[accessor["type"]]
        view = self.json["bufferViews"][accessor["bufferView"]]
        offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        stride = view.get("byteStride") or kind.itemsize * width
        rows = np.ndarray((accessor["count"], width), kind, self.bin, offset, (stride, kind.itemsize))
        values = np.array(rows)
        if accessor.get("normalized"):
            values = values.astype(np.float32) / np.iinfo(kind).max
        return values

    def add(self, values, kind, shape, target=None):
        values = np.ascontiguousarray(values, dtype=kind)
        self.bin += b"\0" * (-len(self.bin) % 4)
        view = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": values.nbytes}
        if target:
            view["target"] = target
        self.bin += values.tobytes()
        self.json.setdefault("bufferViews", []).append(view)
        code = next(c for c, t in TYPES.items() if np.dtype(t) == np.dtype(kind))
        accessor = {"bufferView": len(self.json["bufferViews"]) - 1, "componentType": code, "count": len(values), "type": shape}
        if kind == "<f4" and shape in ("SCALAR", "VEC3"):
            low, high = values.reshape(len(values), -1).min(0), values.reshape(len(values), -1).max(0)
            accessor["min"], accessor["max"] = low.tolist(), high.tolist()
        self.json.setdefault("accessors", []).append(accessor)
        return len(self.json["accessors"]) - 1

    def facts(self):
        """What the file says of itself: the extras of its nodes together (front, kind, clips)."""
        return {k: v for node in self.json.get("nodes", []) for k, v in node.get("extras", {}).items()}

    def drop_unused(self):
        """Forgets the arrays that nothing uses any more: the points before the skeleton, for example."""
        doc = self.json
        slots = [(p["attributes"], k) for m in doc["meshes"] for p in m["primitives"] for k in p["attributes"]]
        slots += [(p, "indices") for m in doc["meshes"] for p in m["primitives"] if "indices" in p] + [(s, "inverseBindMatrices") for s in doc.get("skins", [])]
        kept = sorted({box[k] for box, k in slots})
        for box, k in slots:
            box[k] = kept.index(box[k])
        doc["accessors"] = [doc["accessors"][i] for i in kept]
        slots = [(a, "bufferView") for a in doc["accessors"] if "bufferView" in a] + [(i, "bufferView") for i in doc.get("images", []) if "bufferView" in i]
        kept, out = sorted({box[k] for box, k in slots}), bytearray()
        for box, k in slots:
            box[k] = kept.index(box[k])
        doc["bufferViews"] = [doc["bufferViews"][i] for i in kept]
        for view in doc["bufferViews"]:
            out += b"\0" * (-len(out) % 4)
            start = view.get("byteOffset", 0)
            view["byteOffset"] = len(out)
            out += self.bin[start : start + view["byteLength"]]
        self.bin = out

    def save(self, path):
        self.bin += b"\0" * (-len(self.bin) % 4)
        self.json["buffers"] = [{"byteLength": len(self.bin)}]
        text = json.dumps(self.json, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        head = struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(self.bin))
        Path(path).write_bytes(head + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(self.bin), b"BIN\0") + self.bin)

    def parts(self):
        """Every triangle primitive of the scene with its place in the world: (node, primitive, points, faces)."""
        nodes, found = self.json.get("nodes", []), []

        def visit(index, parent):
            node = nodes[index]
            world = parent @ local_matrix(node)
            if "mesh" in node:
                for primitive in self.json["meshes"][node["mesh"]]["primitives"]:
                    if primitive.get("mode", 4) != 4:
                        continue
                    points = self.read(primitive["attributes"]["POSITION"]).astype(np.float64)
                    faces = self.read(primitive["indices"]).reshape(-1, 3) if "indices" in primitive else np.arange(len(points)).reshape(-1, 3)
                    found.append((index, primitive, points @ world[:3, :3].T + world[:3, 3], faces.astype(np.int64), world))
            for child in node.get("children", []):
                visit(child, world)

        for root in self.json["scenes"][self.json.get("scene", 0)]["nodes"]:
            visit(root, np.eye(4))
        return found


def local_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])  # fmt: skip
    matrix = np.eye(4)
    matrix[:3, :3] = turn * np.array(node.get("scale", (1, 1, 1)))
    matrix[:3, 3] = node.get("translation", (0, 0, 0))
    return matrix
