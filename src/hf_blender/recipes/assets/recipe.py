"""A photo or a sentence -> a textured GLB that stands on the ground, with Pixal3D. See shared/host.py for what each function does.

Cut out (BiRefNet) -> materials without the light of the photo (Qwen-Image 2.1 + SUPRA-Tex) -> shape and colours (Pixal3D) ->
the photo's materials on the side that it shows -> clean mesh -> on the CPU: textures, pose, preview."""

from pathlib import Path

import bake
import engine
import glb
import numpy as np
import picture
import preview
import shape
import torch
import weights
from host import Refused
from PIL import Image, ImageOps

CARDS = [weights.PIXAL3D, weights.SDFORCER, weights.BIREFNET, weights.MOGE, weights.ZIMAGE]
# steps: volume, shape at 512, shape at 1024, colours. Grid: cells of the clean mesh
QUALITY = {
    "best": {"steps": (12, 12, 12, 12), "grid": 512, "faces": 100_000, "texture": 2048},
    "fast": {"steps": (8, 6, 8, 6), "grid": 384, "faces": 30_000, "texture": 1024},
}
CARD = {
    "name": "pixal3d",
    "makes": "a photo of one object, or a sentence -> a textured GLB",
    "models": [{"id": name, "revision": revision} for name, revision in CARDS],
    # name: (default, allowed values) or (default, lowest, highest)
    "settings": {
        "seed": (0, 0, 2**31 - 2),
        "quality": ("best", tuple(QUALITY)),
        "faces": (0, 0, 500_000),  # 0: what the quality says
        "texture": (0, (0, 1024, 2048, 4096)),
        "turn": ("auto", ("auto", "no")),  # auto: an object with flat sides is lined up with the axes
    },
}
SENTENCE_LETTERS = 500
SMALL = 300  # pixels of the object in the photo
BOXY = 0.3  # how much the walls must agree on a direction, see glb.boxy


MODELS = [
    picture.cutter, picture.material_reader, picture.material_model, shape.depth, shape.eyes, shape.flow, shape.shape_vae,
    shape.colour_vae,
]  # fmt: skip


def load() -> None:
    """On a Job the models are read in the background, those for a sentence only when one is asked: the first photo does not wait.
    On a Space all are read before the first call, into main memory."""
    engine.start()
    for model in MODELS if not engine.SPACE else [*MODELS, *picture.PAINTERS]:
        model() if engine.SPACE else engine.readers.submit(model)
    if engine.SPACE:
        print(f"weights read in {weights.read_ahead(weights.SOURCES | weights.FOR_SENTENCES)} s", flush=True)


def prepare(inputs: dict, settings: dict) -> dict:
    sentence = (inputs.get("text") or "").strip()
    if bool(inputs.get("image")) == bool(sentence):
        raise Refused("Give a picture of the object, or a sentence that describes it.")
    if len(sentence) > SENTENCE_LETTERS:
        raise Refused(f"The sentence is too long: at most {SENTENCE_LETTERS} letters.")
    work = {"text": sentence} if sentence else {"photo": read(inputs["image"])}
    if engine.SPACE:  # what the machine forgot since the last call: here it costs no GPU time
        weights.read_ahead(weights.needed([inputs]))
    return work


def read(path) -> Image.Image:
    try:
        image = Image.open(path)
        if image.width * image.height > 50_000_000:
            raise Refused("The picture is too large: 50 million pixels at most.")
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, ValueError) as error:
        raise Refused(f"This picture cannot be read: {error}") from None
    image.thumbnail((2048, 2048), Image.LANCZOS)
    return image


def gpu_seconds(work, settings: dict) -> int:
    """Measured on ZeroGPU's half card: 30 to 45 s for best, 31 s for fast when the models must also be copied to a new worker."""
    return {"best": 55, "fast": 40}[settings["quality"]]


def tensors(photo: Image.Image):
    """The picture, and its own cut-out when it has one."""
    pixels = torch.from_numpy(np.asarray(photo).astype(np.float32) / 255)[None]
    return pixels[..., :3], pixels[..., 3] if photo.getextrema()[3][0] < 250 else None


@torch.inference_mode()
def generate(work: dict, settings: dict):
    try:
        return (yield from make(work, settings))
    except torch.OutOfMemoryError:
        pass  # the memory of the first try is free only once its error is gone
    engine.forget()
    yield 0.01, "again, with nothing else on the GPU"
    return (yield from make(work, settings))


def make(work: dict, settings: dict):
    quality, seed = QUALITY[settings["quality"]], settings["seed"]
    if "text" in work:
        image, mask, found = yield from drawn(work["text"], seed)
    else:
        photo, alpha = tensors(work["photo"])
        yield 0.1, "cutting out the object"
        image, mask, found = picture.cut_out(photo, alpha)
    yield 0.15, "reading its materials"
    maps = picture.materials(image, mask)
    yield 0.25, "looking at it"
    seen = shape.look(image)
    yield 0.3, "finding the volume"
    volume, small, fine, tint = quality["steps"]
    cells = shape.volume(seen, seed, volume)
    yield 0.35, "drawing the shape"
    dense, form, resolution = shape.surface(seen, cells, seed, (small, fine))
    yield 0.55, "painting"
    voxels = shape.colours(form, seed, tint)
    cells, values, lost = shape.paint(voxels, seen, maps, mask)
    yield 0.65, "cleaning the mesh"
    mesh = shape.clean(dense, quality["grid"])
    yield 0.8, "making it light"
    light, strays = shape.lighten(mesh, settings["faces"] or quality["faces"])
    light = shape.unwrap(light, settings["texture"] or quality["texture"])
    result = {
        "light": {"points": light.vertices[0], "faces": light.faces[0], "uv": light.uvs[0]},
        "fine": {"points": mesh.vertices[0], "faces": mesh.faces[0]},
        "voxels": {"cells": cells.short(), "values": (values * 255).round().byte()},
    }
    result = {part: {name: t.cpu().numpy() for name, t in group.items()} for part, group in result.items()}
    result["voxels"]["size"] = int(voxels.resolution)
    facts = {**found, "lost": lost, "strays": strays, "resolution": resolution}
    return {**result, "input": picture.to_pil(image, mask), "facts": facts}


def drawn(sentence: str, seed: int):
    """The picture of a sentence, cut out. Arms that were asked out to the sides and hang down are drawn again, in firmer words:
    8 s, and with arms along the body the clothes tear as soon as it moves."""
    yield 0.02, "drawing the picture"
    made = picture.cut_out(picture.draw(sentence, seed), None)
    if not picture.ARMS_OUT.search(sentence):
        return made
    tries = [made]
    while hands_of(tries[-1]) > picture.ARMS_UP and len(tries) < 3:
        yield 0.04 * len(tries), "the arms hang down in the picture: drawing it again"
        tries.append(picture.cut_out(picture.draw(picture.firmly(sentence), seed + len(tries) - 1), None))
    image, mask, found = min(tries, key=hands_of)
    return image, mask, {**found, "hands": min(map(hands_of, tries)), "drawn": len(tries)}


def hands_of(made) -> float:
    return picture.hands(made[1][0].numpy() > 0.5)


def finish(result: dict, settings: dict, folder: Path):
    light, fine, found = result["light"], result["fine"], result["facts"]
    texture = settings["texture"] or QUALITY[settings["quality"]]["texture"]
    light["normals"] = bake.normals_of(light["points"], light["faces"])
    light["tangents"] = bake.tangents_of(light["points"], light["faces"], light["uv"], light["normals"])
    fine["normals"] = bake.normals_of(fine["points"], fine["faces"])
    images = bake.textures(light, fine, result["voxels"], texture)
    pose = put_down(light, settings["turn"] == "auto")
    size = np.ptp(light["points"], 0)
    data = glb.write(light, images, {"front": 0, "size": [round(float(x), 4) for x in size]})
    files = {name: folder / name for name in ("model.glb", "preview.jpg", "input.png")}
    files["model.glb"].write_bytes(data)
    result["input"].save(files["input.png"])
    preview.sheet(light, images, result["input"]).save(files["preview.jpg"], quality=90)
    return files, {
        "faces": len(light["faces"]),
        "bytes": len(data),
        "size": [round(float(x), 4) for x in size],
        "front": 0,
        "warnings": warnings(found, pose),
        "texture": texture,
        "pose": pose,
        "mesh": glb.stats(light["points"], light["faces"]),
        "found": found,
    }


def put_down(light: dict, turn: bool) -> dict:
    """On the ground, the origin under its middle, turned so that its walls follow the axes. Changes `light`."""
    points = light["points"].astype(np.float64)
    rotation, pose = glb.stand(points[:: max(1, len(points) // 60_000)])
    walls, strength = glb.boxy(points @ rotation.T, light["faces"])
    turned = turn and strength > BOXY
    rotation = glb.around_y(walls if turned else 0) @ rotation
    points = points @ rotation.T
    low, high = points.min(0), points.max(0)
    points -= [(low[0] + high[0]) / 2, low[1] + pose["sink"], (low[2] + high[2]) / 2]
    light["points"] = points.astype(np.float32)
    light["normals"] = (light["normals"] @ rotation.T).astype(np.float32)
    light["tangents"][:, :3] = light["tangents"][:, :3] @ rotation.T
    return {**pose, "walls": round(walls, 1), "boxy": round(strength, 3), "turned": turned}


def warnings(found: dict, pose: dict) -> list[str]:
    """What a user must know before using this asset, in plain words."""
    said = []
    if found["cut"] > 0.05:
        said.append("The frame of the photo cuts the object: what is outside is missing or invented.")
    if found["pixels"] < SMALL:
        said.append(f"The object is only {found['pixels']} pixels large in the photo: its texture is coarse.")
    if found.get("hands", 0) > picture.ARMS_UP:
        said.append(
            f"The arms hang down, not out to the sides, in {found['drawn']} pictures out of {found['drawn']}: clothes tear when they "
            "rise. Look at input.png; other words, or a photo of the pose, help."
        )
    if found["lost"] > 0.03:
        said.append(f"{found['lost']:.0%} of the object in the photo is not in the asset: look at its thin parts.")
    if found["resolution"] < shape.RESOLUTION:
        said.append(f"Too complex for the full resolution: made at {found['resolution']}.")
    if pose["base"] < 0.01:
        said.append("It has almost no base to stand on: check how it stands.")
    if abs(pose["tilt"]) > 35:
        said.append(f"It was tilted by {abs(pose['tilt']):.0f} degrees to stand: check that it is upright.")
    return said
