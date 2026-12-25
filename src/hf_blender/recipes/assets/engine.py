"""ComfyUI's core as a library: no server, no extension to compile. Its nodes are functions here: `node("KSampler", ...)`."""

import asyncio
import gc
import io
import os
import subprocess
import sys
import tarfile
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import RLock

os.environ["TQDM_DISABLE"] = "1"  # read at import

import torch
import weights
from warm_up import PARTS

CODE = "9d14e3326bcb3e7ada2afbd12ec6d19cd92c9935"  # commit of comfyanonymous/ComfyUI
NODES = ["trellis2", "mesh_postprocess", "images", "bg_removal", "moge", "custom_sampler", "model_advanced", "qwen", "sd3"]  # fmt: skip
KINDS = ["diffusion_models", "vae", "clip_vision", "background_removal", "geometry_estimation", "loras", "text_encoders"]  # fmt: skip
SPACE = bool(os.environ.get("SPACES_ZERO_GPU"))  # half a card, for a short time, in a new process for each call

pool = ThreadPoolExecutor(12)
readers = ThreadPoolExecutor(3)  # of models: more would only wait for each other
ready: dict[str, object] = {}  # what `keep` made
making: dict[str, RLock] = defaultdict(RLock)


def start() -> None:
    """Imports ComfyUI. Meanwhile the weights come down, and the GPU gets ready."""
    for file in weights.SOURCES if not SPACE else weights.SOURCES | weights.FOR_SENTENCES:
        pool.submit(weights.download, file)
    if not SPACE:
        for part in PARTS:
            subprocess.Popen([sys.executable, Path(__file__).with_name("warm_up.py"), part])
    root = weights.FOLDER / f"ComfyUI-{CODE}"
    if not root.is_dir():
        url = f"https://codeload.github.com/comfyanonymous/ComfyUI/tar.gz/{CODE}"
        with urllib.request.urlopen(url, timeout=120) as answer:
            tarfile.open(fileobj=io.BytesIO(answer.read())).extractall(weights.FOLDER, filter="data")
    sys.path.insert(0, str(root))
    from comfy.cli_args import args

    args.disable_pinned_memory = SPACE  # pinning takes longer than the one copy it would speed up
    import comfy.model_management
    import folder_paths

    if SPACE:  # there is no GPU yet: text models would be made on it
        comfy.model_management.text_encoder_initial_device = lambda load, offload, size=0: offload
    for kind in KINDS:
        folder_paths.add_model_folder_path(kind, str(weights.FOLDER / "models" / kind), True)
        folder_paths.add_model_folder_path(kind, str(weights.FOLDER / "models" / "split_files" / kind))
    here = os.getcwd()
    os.chdir(root)  # it looks for its nodes from there
    try:
        asyncio.run(import_nodes())
    finally:
        os.chdir(here)


async def import_nodes() -> None:
    import nodes

    await nodes.init_public_apis()
    for name in NODES:
        if not await nodes.load_custom_node(f"comfy_extras/nodes_{name}.py", module_parent="comfy_extras"):
            raise RuntimeError(f"ComfyUI's nodes_{name} cannot be imported")


def node(name: str, **inputs):
    """Runs one node. Returns its output, or a tuple when it has several."""
    import nodes

    kind = nodes.NODE_CLASS_MAPPINGS[name]
    if hasattr(kind, "PREPARE_CLASS_CLONE"):
        result = kind.PREPARE_CLASS_CLONE(None).execute(**inputs)
    else:
        result = getattr(kind(), kind.FUNCTION)(**inputs)
    result = getattr(result, "result", result)
    return result[0] if len(result) == 1 else result


def keep(name: str, make):
    """What `make()` gives, made once, also when two threads ask."""
    with making[name], torch.inference_mode():
        if name not in ready:
            ready[name] = make()
        return ready[name]


def forget() -> None:
    """Takes all the models off the GPU."""
    import comfy.model_management

    ready.clear()
    comfy.model_management.unload_all_models()
    gc.collect()
    comfy.model_management.soft_empty_cache()


def model(loader: str, argument: str, file: str, **more):
    """A model, loaded once, as soon as its file is there."""
    return keep(file, lambda: node(loader, **{argument: weights.download(file)}, **more))


def diffusion(file: str):
    return model("UNETLoader", "unet_name", file, weight_dtype="default")


def vae(file: str):
    return model("VAELoader", "vae_name", file)


def sample(model, seed: int, steps: int, guidance: float, positive, negative, latent, sampler="euler", schedule="normal"):  # fmt: skip
    return node(
        "KSampler", model=model, seed=seed, steps=steps, cfg=guidance, sampler_name=sampler, scheduler=schedule,
        positive=positive, negative=negative, latent_image=latent, denoise=1.0,
    )  # fmt: skip
