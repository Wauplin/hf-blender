"""Picture -> voxels with colours and a clean mesh, with Pixal3D. All on the GPU."""

import copy

import engine
import torch
import weights
from engine import node
from picture import from_lab, to_lab

RESOLUTION = 1024
CRUMB = 0.002  # of the faces of the main part


def eyes():
    return engine.model("CLIPVisionLoader", "clip_name", weights.EYES)


def depth():
    return engine.model("LoadMoGeModel", "model_name", weights.DEPTH)


def flow():
    return engine.diffusion(weights.FLOW)


def shape_vae():
    return engine.vae(weights.SHAPE_VAE)


def colour_vae():
    return engine.vae(weights.COLOUR_VAE)


def look(image: torch.Tensor):
    """What the model must know of the picture: the angle of its lens, and what is where."""
    geometry = node(
        "MoGeInference", moge_model=depth(), image=image, resolution_level=9, fov_x_degrees=0.0, batch_size=1,
        force_projection=True, apply_mask=True, refine_steps=3,
    )  # fmt: skip
    lens = node("MoGeGeometryToFOV", moge_geometry=geometry, axis="horizontal", unit="degrees")
    lens = float(lens[0] if isinstance(lens, (tuple, list)) else lens)
    return node("Pixal3DConditioning", clip_vision_model=eyes(), image=image, camera_angle_x=lens)


def guided(model, until: float, rescale: float, shift: float | None = None):
    """Guidance only for the first part of the steps, and colours that it does not burn."""
    model = node("CFGOverride", model=model, cfg=1.0, start_percent=until, end_percent=1.0)
    model = node("RescaleCFG", model=model, multiplier=rescale)
    return node("ModelSamplingSD3", model=model, shift=shift) if shift else model


def volume(seen, seed: int, steps: int):
    """The cells that the object fills, 32 on each side."""
    model = guided(flow(), 0.667, 0.7, shift=5.0)
    latent = engine.sample(model, seed, steps, 7.5, *seen, node("EmptyTrellis2LatentStructure", batch_size=1))
    return node("VaeDecodeStructureTrellis2", samples=latent, vae=shape_vae(), resolution="32")


def surface(seen, cells, seed: int, steps: tuple[int, int]):
    """The dense mesh, and what the colours need of it."""
    model, vae = guided(flow(), 0.769, 0.5), shape_vae()
    positive, negative, latent = node("Trellis2ShapeStage", positive=seen[0], negative=seen[1], voxel=cells)
    small = engine.sample(model, seed, steps[0], 7.5, positive, negative, latent)
    positive, negative, latent = node(
        "Trellis2UpsampleStage", positive=positive, negative=negative, shape_latent=small, vae=vae,
        target_resolution=RESOLUTION,
    )  # fmt: skip
    resolution = int(latent.get("coord_resolution", 0)) * 16
    fine = engine.sample(model, seed, steps[1], 7.5, positive, negative, latent)
    dense, layout = node("VaeDecodeShapeTrellis", samples=fine, vae=vae)
    return dense, (positive, negative, fine, layout), resolution


def colours(shape, seed: int, steps: int):
    positive, negative, fine, layout = shape
    positive, negative, latent = node("Trellis2TextureStage", positive=positive, negative=negative, shape_latent=fine)
    latent = engine.sample(flow(), seed + 1, steps, 1.0, positive, negative, latent)
    return node("VaeDecodeTextureTrellis", samples=latent, vae=colour_vae(), shape_subdivides=layout)


def paint(voxels, seen, maps, mask):
    """Writes the materials of the photo on the voxels that it shows, and shifts the colours of the others in the same way.
    Returns the voxels, the share of the photo that has nothing behind it, and how much the two outlines agree."""
    from comfy.ldm.trellis2 import texture_guide

    where = seen[0][0][1]["proj_feat_pack"]
    size = voxels.resolution
    cells, values = voxels.data[:, -3:].cuda().long(), voxels.voxel_colors.cuda().float()
    order = torch.argsort((cells[:, 0] * size + cells[:, 1]) * size + cells[:, 2])
    cells, values = cells[order], values[order]
    camera = (where["transform_matrix"][0].cuda(), where["camera_angle_x"][0], 1.0)
    solid = mask.reshape(1, 1, *mask.shape[-2:]).cuda().float()
    inside = -torch.nn.functional.max_pool2d(-(solid > 0.99).float(), 7, 1, 3)[0, 0] > 0.5  # not its blurred edge
    visible = texture_guide.visible_voxels(cells, size, *camera, inside, rays=2, shell=3)
    picture = torch.cat([maps[0][..., :3], maps[1][..., :1], maps[2][..., :1]], -1)[0].movedim(-1, 0).cuda().float()
    wanted = texture_guide.sample_view(cells[visible], size, *camera, picture).clamp(0, 1)
    if int(visible.sum()) > 1000:
        hidden = carry(values[visible, :5], wanted, values[~visible, :5])
        values[~visible, :5] = torch.cat([known_hues(hidden[:, :3], wanted[:, :3]), hidden[:, 3:]], 1)
    values[visible, :5] = wanted
    values[:, 3] = metal_or_not(values[:, 3], values[:, 4])
    return cells, values[:, :5].clamp(0, 1), *outline(cells, size, camera, solid[0, 0] > 0.5)


def carry(before: torch.Tensor, after: torch.Tensor, hidden: torch.Tensor, groups: int = 24) -> torch.Tensor:
    """The change from `before` to `after`, learnt for groups of like materials, on the materials that the photo does not show."""
    dice = torch.Generator("cuda").manual_seed(0)
    pick = torch.randint(0, len(before), (min(200_000, len(before)),), generator=dice, device="cuda")
    before, after = before[pick], after[pick]
    centres = before[torch.randint(0, len(before), (groups,), generator=dice, device="cuda")].clone()
    for _ in range(20):
        group = torch.cdist(before, centres).argmin(1)
        count = torch.bincount(group, minlength=groups).clamp(min=1)[:, None]
        mean = torch.zeros_like(centres).index_add_(0, group, before) / count
        centres = torch.where(count > 1, mean, centres)
    size = torch.bincount(group, minlength=groups)
    large = [i for i in range(groups) if size[i] > 200]
    shift = torch.stack([(after[group == i] - before[group == i]).median(0).values for i in large])
    centres, result = centres[large], []
    for part in hidden.split(1 << 20):
        distance = torch.cdist(part, centres)
        weight = torch.softmax(-((distance / 0.06) ** 2), 1)
        near = torch.exp(-((distance.min(1).values / 0.35) ** 2))[:, None]
        result.append((part + near * (weight @ shift)).clamp(0, 1))
    return torch.cat(result)


def known_hues(hidden: torch.Tensor, shown: torch.Tensor, step: float = 4.0, far: float = 16.0) -> torch.Tensor:
    """A hidden side sometimes gets a patch of a colour that the photo has nowhere, pink on a white robot: it takes the nearest
    hue of the photo."""
    hues, count = torch.unique(torch.round(to_lab(shown)[:, 1:] / step), dim=0, return_counts=True)
    hues = hues[count > max(20, 0.0005 * len(shown))] * step
    if not len(hues):
        return hidden
    result = []
    for part in hidden.split(1 << 19):
        lab = to_lab(part)
        distance, nearest = torch.cdist(lab[:, 1:], hues).min(1)
        weight = ((distance - far) / far).clamp(0, 1)[:, None]
        fixed = from_lab(torch.cat([lab[:, :1], torch.lerp(lab[:, 1:], hues[nearest], weight)], 1))
        result.append(torch.where(weight > 0, fixed, part))
    return torch.cat(result)


def metal_or_not(metal: torch.Tensor, rough: torch.Tensor) -> torch.Tensor:
    """Half-metal plastic renders dark, and fur comes out as rough metal: metal is a yes or a no."""

    def step(x, low, high):
        t = ((x - low) / (high - low)).clamp(0, 1)
        return t * t * (3 - 2 * t)

    return step(metal, 0.35, 0.75) * (1 - step(rough, 0.6, 0.8))


def outline(cells: torch.Tensor, size: int, camera, mask: torch.Tensor) -> tuple[float, float]:
    """The asset seen like the photo. The share of the object in the photo that it does not have: thin parts, mostly. And what the
    two outlines have in common, 1 when they are the same."""
    from comfy.ldm.trellis2 import texture_guide

    side = mask.shape[0]
    y, x = torch.meshgrid(torch.arange(side), torch.arange(side), indexing="ij")
    pixels = torch.stack([x, y]).cuda().float()
    at = texture_guide.sample_view(cells, size, *camera, pixels).round().long()  # where each voxel is in the photo
    covered = torch.zeros(1, 1, side, side, device="cuda")
    covered[0, 0, at[:, 1], at[:, 0]] = 1
    covered = torch.nn.functional.max_pool2d(covered, 9, 1, 4)
    lost = float((mask & ~(covered[0, 0] > 0)).sum() / mask.sum())
    covered = -torch.nn.functional.max_pool2d(-covered, 9, 1, 4)[0, 0] > 0  # as wide as before, without holes between the voxels
    return round(lost, 4), round(float((mask & covered).sum() / (mask | covered).sum()), 4)


def clean(dense, grid: int):
    """One closed surface out of the dense mesh."""
    return node(
        "RemeshMesh", mesh=dense, resolution=grid, sign_mode={"sign_mode": "solid", "fill": 20.0, "qef": False}, band=1.0,
        project_back=0.0, fix_poles=False, smooth_iters=20, drop_small_components=0.0005, precluster_max_verts=20_000_000,
    )  # fmt: skip


def lighten(mesh, faces: int):
    """Fewer faces, without the small loose parts around the object."""
    light = node("DecimateMesh", mesh=mesh, target_face_count=faces, placement_mode={"placement_mode": "midpoint"})
    points, triangles, strays = drop_strays(light.vertices[0].cpu(), light.faces[0].cpu().long())
    light = copy.copy(light)
    light.vertices, light.faces = points[None], triangles[None].int()
    return light, strays


def drop_strays(points: torch.Tensor, triangles: torch.Tensor):
    """Small parts outside the box of the main one (a slab under a teapot) are not the object, nor are crumbs that float away from it.
    A bulb inside a lamp shade is."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    links = torch.cat([triangles[:, [0, 1]], triangles[:, [1, 2]]]).numpy()
    size = (len(points), len(points))
    _, label = connected_components(coo_matrix(([1.0] * len(links), links.T), shape=size), directed=False)
    part = torch.from_numpy(label).long()[triangles[:, 0]]
    count = torch.bincount(part)
    main = points[triangles[part == count.argmax()].ravel()]
    low, high = main.min(0).values, main.max(0).values
    strays = []
    for i in torch.nonzero((count > 0) & (count < 0.05 * count.max())).ravel().tolist():
        corners = points[triangles[part == i].ravel()]
        outside = bool(((corners.mean(0) < low) | (corners.mean(0) > high)).any())
        if outside or (count[i] < CRUMB * count.max() and gap(corners, main) > 0.02 * float((high - low).max())):
            strays.append(i)
    if strays:
        triangles = triangles[~torch.isin(part, torch.tensor(strays))]
        used, triangles = torch.unique(triangles, return_inverse=True)
        points = points[used]
    return points, triangles, len(strays)


def gap(corners: torch.Tensor, main: torch.Tensor) -> float:
    return min(float(torch.cdist(corners, some).min()) for some in main.split(1 << 18))


def unwrap(mesh, texture: int):
    """The place of each face in the texture. A point on a seam is there once for each side."""
    return node("UnwrapMesh", mesh=mesh, segmenter="pec", resolution=texture, padding=2, weld_distance=0.0002)
