"""The weights of this recipe, and their download. No torch here: a Job starts it while torch is being installed (shared/fetch.py)."""

import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ |= {"HF_XET_HIGH_PERFORMANCE": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}  # read at import

FOLDER = Path(tempfile.gettempdir()) / "hf-blender-assets"
PART = 1 << 28  # bytes read by one thread at a time

BIREFNET = ("Comfy-Org/BiRefNet", "884af709e9b795d89dafbf97f29c8d6a2386f5c6")
SDFORCER = ("Comfy-Org/SDForcer", "4458aea05cfb55fbd0353433187b219495cc49d1")
MOGE = ("Comfy-Org/MoGe", "1484985258ba7ef45c314144fcf0e90924ffbf44")
PIXAL3D = ("Comfy-Org/Pixal3D", "18e1dedea2294d98e81a74897e6e760fb268ac07")
ZIMAGE = ("Comfy-Org/Z-Image-Turbo", "6fc90a3b1b653e935a0d175e260736de25b84df5")

CUTTER = "background_removal/birefnet.safetensors"
MATERIAL = "diffusion_models/qwen_image_2.1_int8_convrot.safetensors"
MATERIAL_ADAPTER = "loras/supratex_material_lora.safetensors"
MATERIAL_READER = "text_encoders/qwen3vl_8b_int8_convrot.safetensors"
MATERIAL_VAE = "vae/qwen_image_2.1_vae_bf16.safetensors"
DEPTH = "geometry_estimation/moge_2_vitl_normal_fp16.safetensors"
EYES = "clip_vision/dino_v3_L_naf_fp32.safetensors"
FLOW = "diffusion_models/pixal3d_int8_convrot.safetensors"
SHAPE_VAE = "vae/trellis_2_shape_vae_bf16.safetensors"
COLOUR_VAE = "vae/trellis_2_texture_vae_bf16.safetensors"
PAINTER = "split_files/diffusion_models/z_image_turbo_int8_convrot.safetensors"
PAINTER_READER = "split_files/text_encoders/qwen_3_4b_fp8_mixed.safetensors"
PAINTER_VAE = "split_files/vae/ae.safetensors"

SOURCES = {  # file: where it is, in the order of their use
    CUTTER: BIREFNET,
    MATERIAL_READER: SDFORCER,
    MATERIAL_VAE: SDFORCER,
    MATERIAL_ADAPTER: SDFORCER,
    MATERIAL: SDFORCER,
    DEPTH: MOGE,
    EYES: PIXAL3D,
    FLOW: PIXAL3D,
    SHAPE_VAE: PIXAL3D,
    COLOUR_VAE: PIXAL3D,
}
FOR_SENTENCES = {PAINTER_READER: ZIMAGE, PAINTER: ZIMAGE, PAINTER_VAE: ZIMAGE}  # 12 GB, only when a sentence is asked


def needed(inputs: list[dict]) -> list[str]:
    """The files for these requests. The first one decides what comes first."""
    if not any(given.get("text") for given in inputs):
        return list(SOURCES)
    return [*FOR_SENTENCES, *SOURCES] if inputs[0].get("text") else [*SOURCES, *FOR_SENTENCES]


def download(file: str) -> str:
    """Its name for ComfyUI, once it is there. A second call waits for the first, also from another process."""
    from huggingface_hub import hf_hub_download

    repo, revision = (SOURCES | FOR_SENTENCES)[file]
    hf_hub_download(repo, file, revision=revision, local_dir=FOLDER / "models", token=False)
    return Path(file).name


def read_ahead(files) -> float:
    """Reads files into the memory of the machine, for the copy to the GPU: models are only mapped from the disk, whose reading would
    count as time on the GPU. Takes a moment when they are there already. Returns the seconds."""
    start = time.time()
    parts = [(FOLDER / "models" / file, at) for file in files for at in range(0, size(file), PART)]
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda part: read(*part), parts))
    return round(time.time() - start, 1)


def size(file: str) -> int:
    return (FOLDER / "models" / file).stat().st_size


def read(path: Path, at: int, step: int = 1 << 22) -> None:
    buffer = bytearray(step)
    with open(path, "rb", buffering=0) as file:
        file.seek(at)
        for _ in range(PART // step):
            if not file.readinto(buffer):
                return
