"""The models that sing: ACE-Step 1.5 XL, turbo and sft. Other models are another version of this file, with the same names.

turbo is quick and often skips a line. sft skips far fewer, takes about seven times longer, and machines like its sound a little less.
Only their transformers differ: the text encoder, the condition encoder and the decoder are the same files, and are loaded once.
"""

import math

import torch

SINGERS = {
    "turbo": {
        "name": "ace-step-1.5-xl-turbo",
        "id": "ACE-Music/acestep-v15-xl-turbo-diffusers",
        "revision": "200ba991ae448051e14b0183157e35c2d27c9fb0",
        "steps": 8,
        "guidance": 1.0,
        "pace": 0.022,  # seconds of ZeroGPU per second of song
    },
    "sft": {
        "name": "ace-step-1.5-xl-sft",
        "id": "ACE-Music/acestep-v15-xl-sft-diffusers",
        "revision": "4bf7b60a63b27144f539f980927eeb89f5f912b0",
        "steps": 50,
        "guidance": 7.0,
        "pace": 0.165,
    },
}
SHARED = "turbo"  # whose files are used for all but the transformer
EXTRA = 2.0  # seconds asked on top of an exact length: the models end their songs a few seconds early
pipes: dict = {}


def model(name: str) -> dict:
    return {key: SINGERS[name][key] for key in ("id", "revision")}


def load(name: str, folder: str, device: str = "cuda") -> None:
    """`folder`: where the files of `model(name)` are. SHARED comes first, the others need only their transformer/."""
    from diffusers import AceStepPipeline, AceStepTransformer1DModel

    if name == SHARED:
        pipe = AceStepPipeline.from_pretrained(folder, dtype=torch.bfloat16)
        pipe.vae.enable_tiling()
        pipe.to(device)
    else:
        own = AceStepTransformer1DModel.from_pretrained(f"{folder}/transformer", torch_dtype=torch.bfloat16)
        pipe = AceStepPipeline(**{**pipes[SHARED].components, "transformer": own.eval().to(device)})
    pipe.set_progress_bar_config(disable=True)
    pipes[name] = pipe


def gpu_seconds(name: str, length: float, steps: int) -> float:
    """Usual seconds on ZeroGPU for one take."""
    about = SINGERS[name]
    return 0.3 + (length + EXTRA) * about["pace"] * (steps or about["steps"]) / about["steps"]


def sing(name: str, style: str, lyrics: str, length: float, seed: int, bpm: int, key: str, language: str, steps: int):
    """One take, about `length` + EXTRA seconds: float32 (samples, 2) at 48 kHz, in CPU memory."""
    pipes[name].transformer.to("cuda")
    with torch.no_grad():
        audio = pipes[name](
            prompt=style,
            lyrics=lyrics or "[Instrumental]",
            audio_duration=math.ceil(length + EXTRA),  # some fractions of a second make the pipeline fail
            vocal_language=language,
            num_inference_steps=steps or SINGERS[name]["steps"],
            guidance_scale=SINGERS[name]["guidance"],
            bpm=bpm or None,
            keyscale=key or None,
            timesignature="4",
            generator=torch.Generator("cuda").manual_seed(seed),
        ).audios[0]
    return audio.float().cpu().numpy().T
