"""From the dense mesh of TRELLIS.2 to a light textured one: what `o_voxel.postprocess.to_glb` does, cut in two.

`lighten` needs the GPU (about 5 s). `paint` is work for the CPU (unwrapping, baking, filling), which the original runs
while it holds the GPU: 15 to 30 s of a caller's day of ZeroGPU for nothing.
"""

from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import torch
import trimesh
from PIL import Image


def lighten(mesh, layout: dict, faces: int) -> dict:
    """Closes the small holes, rebuilds a clean surface, simplifies it and cuts it in charts. Colours are read at the points of
    the dense mesh."""
    import cumesh
    from flex_gemm.ops.grid_sample import grid_sample_3d

    grid = round(1 / mesh.voxel_size)
    light = cumesh.CuMesh()
    light.init(mesh.vertices.cuda(), mesh.faces.cuda())
    light.fill_holes(max_hole_perimeter=3e-2)
    points, _ = light.read()
    colours = grid_sample_3d(
        mesh.attrs,
        torch.cat([torch.zeros_like(mesh.coords[:, :1]), mesh.coords], dim=-1),
        shape=torch.Size([1, mesh.attrs.shape[1], grid, grid, grid]),
        grid=((points + 0.5) * grid).reshape(1, -1, 3),
        mode="trilinear",
    ).reshape(len(points), -1)
    # The search tree is built by the CPU: 4 s for 9 million faces, 0.4 s for one.
    light.simplify(max(1_000_000, 2 * faces), verbose=False)
    coarse, triangles = light.read()
    rebuilt = cumesh.remeshing.remesh_narrow_band_dc(
        coarse, triangles, center=torch.zeros(3, device="cuda"), scale=(grid + 3) / grid, resolution=grid,
        band=1, project_back=0, verbose=False, bvh=cumesh.cuBVH(coarse, triangles),
    )  # fmt: skip
    light.init(*rebuilt)
    light.simplify(faces, verbose=False)
    light.remove_degenerate_faces()
    light.compute_charts(
        threshold_cone_half_angle_rad=np.radians(90.0), refine_iterations=0, global_iterations=1, smooth_strength=1
    )
    vertices, _ = light.read()
    light.compute_vertex_normals()
    _, _, chart_points, chart_faces, first_point, first_face = light.read_atlas_charts()
    order = ["base_color", "metallic", "roughness", "alpha"]
    colours = torch.cat([colours[:, layout[name]] for name in order], dim=1).clamp(0, 1).mul(255).round().byte()
    kept = {
        "vertices": vertices, "normals": light.read_vertex_normals(), "chart_points": chart_points, "chart_faces": chart_faces,
        "first_point": first_point, "first_face": first_face, "points": points, "colours": colours,
    }  # fmt: skip
    return {name: tensor.cpu().numpy() for name, tensor in kept.items()}


def paint(light: dict, size: int) -> trimesh.Trimesh:
    """Unwraps the charts, then paints each texel with the colours of the nearest points of the dense mesh."""
    with ThreadPoolExecutor(1) as pool:
        tree = pool.submit(tree_of, light["points"])
        source, faces, uv = unwrap(light)
        vertices, normals = light["vertices"][source], light["normals"][source]
        texels, positions = positions_of(uv * size, vertices[faces], faces, size)
        far, near = tree.result().query(positions, k=4, workers=-1)
    weights = 1 / np.maximum(far, 1e-6).astype(np.float32) ** 2
    weights /= weights.sum(1, keepdims=True)
    painted = np.zeros((size * size, 6), np.uint8)
    painted[texels] = np.einsum("nk,nkc->nc", weights, light["colours"][near].astype(np.float32)).round()

    # The empty texels take the nearest colour, so no seam shows between two charts.
    empty = np.ones(size * size, np.uint8)
    empty[texels] = 0
    _, labels = cv2.distanceTransformWithLabels(
        empty.reshape(size, size), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
    )
    owner = np.zeros(labels.max() + 1, np.int64)
    owner[labels.reshape(-1)[texels]] = texels
    painted = painted[owner[labels]].reshape(size, size, 6)

    rough_metal = np.dstack([np.zeros((size, size), np.uint8), painted[..., 4], painted[..., 3]])
    material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=Image.fromarray(painted[..., [0, 1, 2, 5]]), metallicRoughnessTexture=Image.fromarray(rough_metal),
        baseColorFactor=np.array([255, 255, 255, 255], np.uint8), metallicFactor=1.0, roughnessFactor=1.0, alphaMode="OPAQUE",
    )  # fmt: skip
    up = [[1, 0, 0], [0, 0, -1], [0, 1, 0]]  # Z up -> Y up, as GLB wants
    return trimesh.Trimesh(
        vertices=vertices @ up, faces=faces, vertex_normals=normals @ up, process=False,
        visual=trimesh.visual.TextureVisuals(uv=uv * [1, -1] + [0, 1], material=material),
    )  # fmt: skip


def tree_of(points):
    from scipy.spatial import cKDTree

    return cKDTree(points, balanced_tree=False, compact_nodes=False)


def unwrap(light: dict):
    """The point of `vertices` each new vertex comes from, the faces, and the place of each new vertex in the texture (0 to 1)."""
    from cumesh.xatlas import Atlas

    atlas, first_point, first_face = Atlas(), light["first_point"], light["first_face"]
    points = torch.from_numpy(light["vertices"][light["chart_points"]])
    chart_faces = torch.from_numpy(light["chart_faces"]).int()
    count = len(first_face) - 1
    for i in range(count):
        a, b = first_point[i], first_point[i + 1]
        atlas.add_mesh(points[a:b], (chart_faces[first_face[i] : first_face[i + 1]] - int(a)).contiguous())
    atlas.compute_charts()
    atlas.pack_charts()
    source, faces, uv, total = [], [], [], 0
    for i in range(count):
        origin, own_faces, own_uv = (tensor.numpy() for tensor in atlas.get_mesh(i))
        source.append(light["chart_points"][first_point[i] : first_point[i + 1]][origin])
        faces.append(own_faces.astype(np.int64) + total)
        uv.append(own_uv)
        total += len(origin)
    return np.concatenate(source), np.concatenate(faces), np.concatenate(uv).astype(np.float32)


def positions_of(uv, corners, faces, size: int):
    """The texels covered by a triangle, and the point of the surface at the centre of each."""
    a, b, c = (uv[faces[:, i]] for i in range(3))
    low = np.clip(np.floor(np.minimum(np.minimum(a, b), c)), 0, size - 1).astype(np.int64)
    high = np.clip(np.ceil(np.maximum(np.maximum(a, b), c)), 1, size).astype(np.int64)
    double_area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    boxes = np.where(np.abs(double_area) > 1e-9, (high - low).prod(1), 0)
    ends = np.cumsum(boxes)
    parts = np.split(np.arange(len(faces)), np.searchsorted(ends, np.arange(4_000_000, ends[-1], 4_000_000)))

    def part(which):
        box = np.repeat(which, boxes[which])
        rank = np.arange(len(box)) - np.repeat(np.cumsum(boxes[which]) - boxes[which], boxes[which])
        width = (high - low)[box, 0]
        x, y = low[box, 0] + rank % width, low[box, 1] + rank // width
        p = np.stack([x + 0.5, y + 0.5], 1).astype(np.float32)
        wb = ((p - a[box])[:, 0] * (c - a)[box, 1] - (c - a)[box, 0] * (p - a[box])[:, 1]) / double_area[box]
        wc = ((b - a)[box, 0] * (p - a[box])[:, 1] - (p - a[box])[:, 0] * (b - a)[box, 1]) / double_area[box]
        inside = (wb >= -1e-4) & (wc >= -1e-4) & (wb + wc <= 1.0001)
        box, wb, wc = box[inside], wb[inside, None], wc[inside, None]
        return (y * size + x)[inside], corners[box, 0] * (1 - wb - wc) + corners[box, 1] * wb + corners[box, 2] * wc

    with ThreadPoolExecutor(8) as pool:
        texels, positions = (np.concatenate(columns) for columns in zip(*pool.map(part, parts), strict=True))
    texels, first = np.unique(texels, return_index=True)
    return texels, positions[first]
