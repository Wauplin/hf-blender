"""The picture: made from a sentence, cut out, and its materials without the light of the photo. All on the GPU."""

import re

import engine
import numpy as np
import torch
import weights
from engine import node
from host import Refused
from PIL import Image

STYLE = (
    "whole object visible with space around it, three-quarter view from slightly above, plain light grey studio background, "
    "soft even light, sharp focus, product photograph"
)
MATERIAL_WORDS = (
    "Generate aligned albedo and metallic/roughness material maps for the object in the input image. "
    "Pack MRA with red=metallic, green=roughness, and blue=constant one placeholder. No observed ambient occlusion is available."
)
SIDE = 1024  # pixels of the cut-out picture
MARGIN = 1.1


def painter():
    return engine.keep(
        "painter", lambda: node("ModelSamplingAuraFlow", model=engine.diffusion(weights.PAINTER), shift=3.0)
    )


def painter_reader():
    return engine.model("CLIPLoader", "clip_name", weights.PAINTER_READER, type="lumina2")


def painter_vae():
    return engine.vae(weights.PAINTER_VAE)


PAINTERS = [painter_reader, painter, painter_vae]


def draw(sentence: str, seed: int) -> torch.Tensor:
    """A sentence -> the kind of picture that the 3D model likes, [1, height, width, 3]."""
    engine.pool.submit(painter)
    words = node("CLIPTextEncode", clip=painter_reader(), text=f"{sentence}, {STYLE}")
    nothing = node("ConditioningZeroOut", conditioning=words)
    empty = node("EmptySD3LatentImage", width=SIDE, height=SIDE, batch_size=1)
    latent = engine.sample(painter(), seed, 9, 1.0, words, nothing, empty, "res_multistep", "simple")
    return node("VAEDecode", vae=painter_vae(), samples=latent)[..., :3].cpu().float().clamp(0, 1)


def cutter():
    return engine.model("LoadBackgroundRemovalModel", "bg_removal_name", weights.CUTTER)


def cut_out(picture: torch.Tensor, alpha: torch.Tensor | None):
    """The object alone, in the middle of a square: picture [1, 1024, 1024, 3], mask [1, 1024, 1024], and what was found."""
    if alpha is None:
        alpha = node("RemoveBackground", bg_removal_model=cutter(), image=picture)
    mask = alpha.reshape(1, *alpha.shape[-2:]).cpu()
    found = place(mask[0].numpy() > 0.5)
    image, mask = node(
        "ImageCropToMask", images=picture, masks=mask, width=SIDE, height=SIDE, pad_factor=MARGIN, grow_mask=0,
        background="#000000",
    )  # fmt: skip
    return image, mask, found


def place(mask: np.ndarray) -> dict:
    """Where the object is in the photo: its size in pixels, and the share of its outline that the frame cuts."""
    if mask.mean() < 0.002:
        raise Refused("No object found in this picture. Use a photo where one object stands out from its background.")
    rows, columns = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
    height, width = rows[-1] - rows[0] + 1, columns[-1] - columns[0] + 1
    frame = sum(int(side.sum()) for side in (mask[0], mask[-1], mask[:, 0], mask[:, -1]))
    return {"pixels": int(max(height, width)), "cut": round(frame / (height + width), 3)}


ARMS_OUT = re.compile(
    r"\bt-?\s?pose\b|\barms\b[^.;,]*\b(out(?! of)|outstretched|stretched|raised|spread|apart|horizontal\w*|away|sideways)\b"
    r"|\b(outstretched|raised|spread|stretched)\s(\w+\s)?arms\b", re.IGNORECASE,
)  # fmt: skip
ARMS_UP = 0.5  # the hands are in the upper half of the figure. Of 45 pictures: 0.47 at most for arms out, 0.54 at least for arms down


def firmly(sentence: str) -> str:
    """The same figure, in words that the painter obeys: 15 of 15 pictures, against 4 of 15 for the words of a user."""
    return (
        "Front view of one figure with both arms raised sideways to shoulder height, hands far away from the body. It stands free "
        f"on its own two feet, legs apart, nothing between the legs. It is {sentence.rstrip(' .')}. Its arms are held up "
        "horizontally, far from the hips"
    )


def hands(mask: np.ndarray) -> float:
    """How low the lower one of the two hands is: 0 at the top of the figure, 1 on the ground. The hands are the outermost parts
    left and right, feet not counted."""
    rows, columns = np.nonzero(mask.any(1))[0], np.nonzero(mask.any(0))[0]
    figure = mask[rows[0] : rows[-1] + 1, columns[0] : columns[-1] + 1]
    body = figure[: max(1, int(len(figure) * 0.8))]
    columns = np.nonzero(body.any(0))[0]
    left, right = columns[0], columns[-1] + 1
    edge = max(2, int((right - left) * 0.06))
    sides = (body[:, left : left + edge], body[:, right - edge : right])
    return round(float(max(np.nonzero(side)[0].mean() for side in sides) / len(figure)), 3)


def material_model():
    def make():
        adapter = weights.download(weights.MATERIAL_ADAPTER)
        return node(
            "LoraLoaderModelOnly", model=engine.diffusion(weights.MATERIAL), lora_name=adapter, strength_model=1.0
        )

    return engine.keep("materials", make)


def material_reader():
    return engine.model("CLIPLoader", "clip_name", weights.MATERIAL_READER, type="qwen_image")


def materials(image: torch.Tensor, mask: torch.Tensor, share_of_photo: float = 0.6):
    """Photo -> colour without light, metal, roughness, in one step."""
    vae = engine.vae(weights.MATERIAL_VAE)
    cut = torch.cat([image[..., :3], mask.reshape(1, *image.shape[1:3], 1).to(image)], -1)
    positive, negative, latent = node(
        "TextEncodeQwenImage21", clip=material_reader(), prompt=MATERIAL_WORDS, negative_prompt="", vae=vae, resolution=SIDE,
        images={"image_1": cut}, targets=2,
    )  # fmt: skip
    latent = engine.sample(material_model(), 42, 1, 1.0, positive, negative, latent, "euler", "simple")
    colour, metal, rough = node("SupraTexMaterialDecode", samples=latent, vae=vae)
    colour, metal_here, photo = (x[..., :3].cpu().float().clamp(0, 1) for x in (colour, metal, image))
    size = colour.shape[1:3]
    photo, solid = fit(photo, size), fit(mask.reshape(1, *image.shape[1:3], 1).cpu().float(), size)
    colour = brighten(colour, photo, (solid[..., 0] > 0.98) & (metal_here[..., 0] < 0.3))
    return tint(colour, photo, share_of_photo), metal, rough


def fit(picture: torch.Tensor, size) -> torch.Tensor:
    """[1, height, width, n] at another size."""
    if picture.shape[1:3] == size:
        return picture
    return torch.nn.functional.interpolate(picture.movedim(-1, 1), size=size, mode="area").movedim(1, -1)


def brighten(colour: torch.Tensor, photo: torch.Tensor, usable: torch.Tensor, share=0.8, groups=12) -> torch.Tensor:
    """The estimate makes dark colours too dark, up to 6 times. For each material (a group of like colours), the median of
    photo / estimate says by how much: highlights and shadows are the minority. It only brightens. `usable`: where to learn it,
    on the object and not on metal."""
    if int(usable.sum()) < 2000:
        return colour
    dark = 0.003
    gain = ((brightness(photo) + dark) / (brightness(colour) + dark)).log()
    lab, dice = to_lab(colour), torch.Generator().manual_seed(0)
    pick = torch.randperm(int(usable.sum()), generator=dice)[:40_000]
    seen, gain = lab[usable][pick], gain[usable][pick]
    centres = seen[:1]
    while len(centres) < groups:  # far apart, so that small materials count too
        farthest = torch.cdist(seen, centres).min(1).values.argmax()
        centres = torch.cat([centres, seen[farthest][None]])
    for _ in range(15):
        group = torch.cdist(seen, centres).argmin(1)
        centres = torch.stack([seen[group == i].mean(0) if (group == i).any() else centres[i] for i in range(groups)])
    group = torch.cdist(seen, centres).argmin(1)
    used = group.unique()  # a picture of three flat colours has three groups
    centres, known = centres[used], [gain[group == i] for i in used]
    more = share * torch.stack([g.median().clamp(0, 1.8) if len(g) > 100 else torch.tensor(0.0) for g in known])
    weight = torch.softmax(-((torch.cdist(lab.reshape(-1, 3), centres) / 8) ** 2), 1)
    linear = to_linear(colour) * (weight @ more).exp().reshape(*colour.shape[:-1], 1)
    return from_linear(linear / linear.amax(-1, keepdim=True).clamp(min=1))


def tint(colour: torch.Tensor, photo: torch.Tensor, share: float) -> torch.Tensor:
    """The estimate leaves the light out, but makes pale colours too strong: takes a part of the hue and the saturation of the
    photo, not on its highlights."""
    ours, theirs = to_lab(colour), to_lab(photo)
    highlight = ((theirs[..., :1] - ours[..., :1] - 8) / 15).clamp(0, 1)
    weight = share * (1 - highlight) * (theirs[..., :1] / 25).clamp(0, 1)
    return from_lab(torch.cat([ours[..., :1], torch.lerp(ours[..., 1:], theirs[..., 1:], weight)], -1))


XYZ = torch.tensor([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
WHITE = torch.tensor([0.9505, 1.0, 1.089])


def to_linear(colour: torch.Tensor) -> torch.Tensor:
    return torch.where(colour <= 0.04045, colour / 12.92, ((colour + 0.055) / 1.055) ** 2.4)


def from_linear(linear: torch.Tensor) -> torch.Tensor:
    return torch.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear.clamp(min=1e-9) ** (1 / 2.4) - 0.055)


def brightness(colour: torch.Tensor) -> torch.Tensor:
    return to_linear(colour) @ XYZ[1].to(colour)


def to_lab(colour: torch.Tensor) -> torch.Tensor:
    x = to_linear(colour) @ XYZ.T.to(colour) / WHITE.to(colour)
    f = torch.where(x > 0.008856, x.clamp(min=1e-9) ** (1 / 3), 7.787 * x + 16 / 116)
    return torch.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def from_lab(lab: torch.Tensor) -> torch.Tensor:
    y = (lab[..., 0] + 16) / 116
    f = torch.stack([y + lab[..., 1] / 500, y, y - lab[..., 2] / 200], -1)
    x = torch.where(f > 0.206893, f**3, (f - 16 / 116) / 7.787) * WHITE.to(lab)
    return from_linear((x @ torch.linalg.inv(XYZ).T.to(x)).clamp(0, 1))


def to_pil(image: torch.Tensor, mask: torch.Tensor) -> Image.Image:
    both = torch.cat([image[0, ..., :3].cpu().float(), mask.reshape(*image.shape[1:3], 1).cpu().float()], -1)
    return Image.fromarray((both.clamp(0, 1) * 255).round().byte().numpy(), "RGBA")
