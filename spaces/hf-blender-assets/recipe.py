"""A photo -> a textured GLB, with TRELLIS.2. See shared/host.py for what each function does."""

import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
os.environ.setdefault("ATTN_BACKEND", "flash_attn")

import torch
from bake import lighten, paint
from host import Refused
from huggingface_hub import snapshot_download
from PIL import Image, ImageOps

MODEL = ("microsoft/TRELLIS.2-4B", "af44b45f2e35a493886929c6d786e563ec68364d")
EYES = ("timm/vit_large_patch16_dinov3.lvd1689m", "30c1109559f65dea34316b0d4842d35c5771fe11")  # DINOv3, open to all
CUTTER = ("ZhengPeng7/BiRefNet", "ee8863f3d5a45cee9a24359528309b5b8b8ced06")
CODE = ("microsoft/TRELLIS.2", "f345c5274b7c85fdd3ea3031033ec75ae5dd8284")  # the Space of its authors
FULL = 5500  # cells of the first volume (32 x 32 x 32): most objects fill 2000 to 5000
CASCADE = {"512": "512", "1024": "1024_cascade", "1536": "1536_cascade"}

CARD = {
    "name": "trellis2",
    "makes": "a photo of one object -> a textured GLB",
    "models": [{"id": name, "revision": revision} for name, revision in (MODEL, EYES, CUTTER)],
    # name: (default, allowed values) or (default, lowest, highest)
    "settings": {
        "seed": (0, 0, 2**31 - 1),
        "resolution": ("1024", tuple(CASCADE)),
        "faces": (200_000, 5_000, 1_000_000),
        "texture": (2048, (1024, 2048, 4096)),
        "steps": (12, 4, 50),
    },
}
pipeline = cutter = None


def load() -> None:
    global pipeline, cutter
    code = snapshot_download(
        CODE[0], repo_type="space", revision=CODE[1], allow_patterns=["trellis2/**", "autotune_cache.json"]
    )
    os.environ["FLEX_GEMM_AUTOTUNE_CACHE_PATH"] = f"{code}/autotune_cache.json"
    sys.path.insert(0, code)
    from trellis2 import models
    from trellis2.modules import image_feature_extractor
    from trellis2.pipelines import Trellis2ImageTo3DPipeline

    image_feature_extractor.DinoV3FeatureExtractor = Eyes
    models.from_pretrained = straight_from_file()(models.from_pretrained)
    flow = models.SparseStructureFlowModel  # it makes a table on the device of its (still missing) weights
    where = flow.device.fget
    flow.device = property(lambda model: torch.device("cpu") if where(model).type == "meta" else where(model))
    weights = Path(snapshot_download(MODEL[0], revision=MODEL[1], ignore_patterns=["*_enc_*"]))
    config = json.loads((weights / "pipeline.json").read_text())
    config["args"]["rembg_model"]["args"]["model_name"] = snapshot_download(CUTTER[0], revision=CUTTER[1])
    folder = Path(tempfile.mkdtemp())
    (folder / "pipeline.json").write_text(json.dumps(config))
    (folder / "ckpts").symlink_to(weights / "ckpts")
    pipeline = Trellis2ImageTo3DPipeline.from_pretrained(str(folder))
    pipeline.low_vram = False
    cutter = pipeline.rembg_model
    cutter.model.float()
    pipeline.to(torch.device("cuda"))


@contextmanager
def straight_from_file():
    """TRELLIS.2 fills 10 GB with random numbers, then reads the real ones over them: over a minute lost. Here the models have
    no memory before their weights come."""
    from accelerate import init_empty_weights

    plain, register = torch.nn.Module.load_state_dict, torch.nn.Module.register_parameter

    def load_state_dict(model, weights, strict=True, assign=True):
        kinds = {name: tensor.dtype for name, tensor in model.state_dict().items()}
        weights = {name: tensor.to(kinds[name]) for name, tensor in weights.items() if name in kinds}
        torch.nn.Module.register_parameter = register  # else accelerate throws the real weights away too
        return plain(model, weights, strict=strict, assign=True)

    torch.nn.Module.load_state_dict = load_state_dict
    try:
        with init_empty_weights(include_buffers=False):
            yield
    finally:
        torch.nn.Module.load_state_dict = plain


class Eyes:
    """DINOv3 from timm, in place of the one of Transformers, whose repository is closed without a token."""

    image_size = 512

    def __init__(self, **_):
        import timm
        from safetensors.torch import load_file

        file = snapshot_download(EYES[0], revision=EYES[1]) + "/model.safetensors"
        with straight_from_file():
            self.model = timm.create_model(
                EYES[0].split("/")[1], pretrained=False, num_classes=0, dynamic_img_size=True
            )
            self.model.load_state_dict(load_file(file))
        self.model.eval()

    def to(self, device) -> None:
        self.model.to(device)

    @torch.no_grad()
    def __call__(self, images) -> torch.Tensor:
        from torchvision.transforms import functional as F

        size = (self.image_size, self.image_size)
        batch = torch.stack([F.to_tensor(image.convert("RGB").resize(size, Image.LANCZOS)) for image in images]).cuda()
        x = self.model.patch_embed(F.normalize(batch, [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]))
        x, rope = self.model._pos_embed(x)
        x = self.model.norm_pre(x)
        for block in self.model.blocks:
            x = block(x, rope=rope)
        return torch.nn.functional.layer_norm(x, x.shape[-1:])


def prepare(inputs: dict, settings: dict) -> Image.Image:
    if not inputs.get("image"):
        raise Refused("Give a picture of the object.")
    try:
        image = Image.open(inputs["image"])
        if image.width * image.height > 50_000_000:
            raise Refused("The picture is too large: 50 million pixels at most.")
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, ValueError) as error:
        raise Refused(f"This picture cannot be read: {error}") from None
    image.thumbnail((1024, 1024), Image.LANCZOS)
    return image


def gpu_seconds(work, settings: dict) -> int:
    # a little over what was measured on ZeroGPU (25 Dec 2026): 9 to 18 s, 30 to 70 s. It lets a call end when it runs over
    return {"512": 25, "1024": 75, "1536": 160}[settings["resolution"]]


@torch.no_grad()
def generate(work: Image.Image, settings: dict):
    p, kind = pipeline, CASCADE[settings["resolution"]]
    yield 0.05, "cutting out the object"
    image = p.preprocess_image(work if work.getextrema()[3][0] < 255 else work.convert("RGB"))
    torch.manual_seed(settings["seed"])
    steps = {"steps": settings["steps"]}
    small = p.get_cond([image], 512)
    large = small if kind == "512" else p.get_cond([image], 1024)
    yield 0.1, "finding the volume"
    coords = p.sample_sparse_structure(small, 32, 1, steps)
    if len(coords) > FULL and kind != "512":  # fur and foam: ten times the voxels, too much for 48 GB
        kind = "512"
    yield 0.2, "drawing the shape"
    flow = p.models
    if kind == "512":
        large = small
        shape, size = p.sample_shape_slat(small, flow["shape_slat_flow_model_512"], coords, steps), 512
    else:
        both = flow["shape_slat_flow_model_512"], flow["shape_slat_flow_model_1024"]
        shape, size = p.sample_shape_slat_cascade(
            small, large, *both, 512, int(settings["resolution"]), coords, steps, 49152
        )
    yield 0.55, "painting"
    texture = p.sample_tex_slat(large, flow[f"tex_slat_flow_model_{512 if kind == '512' else 1024}"], shape, steps)
    yield 0.7, "building the mesh"
    mesh = p.decode_latent(shape, texture, size)[0]
    mesh.simplify(16777216)
    yield 0.8, "making it light"
    light = lighten(mesh, p.pbr_attr_layout, settings["faces"])
    torch.cuda.empty_cache()
    return light, image


def finish(result, settings: dict, folder: Path):
    light, image = result
    start = time.time()
    glb = paint(light, settings["texture"])
    baked = time.time()
    files = {"model.glb": folder / "model.glb", "input.png": folder / "input.png"}
    glb.export(files["model.glb"])
    image.save(files["input.png"])
    size = [round(float(x), 4) for x in glb.extents]
    return files, {
        "bake": round(baked - start, 2),
        "faces": len(glb.faces),
        "size": size,
        "bytes": files["model.glb"].stat().st_size,
    }
