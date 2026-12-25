"""The model that sings: ACE-Step 1.5 XL turbo. Another model is another version of this file, with the same names."""

import math

import torch

NAME = "ace-step-1.5-xl-turbo"
MODEL = {"id": "ACE-Music/acestep-v15-xl-turbo-diffusers", "revision": "200ba991ae448051e14b0183157e35c2d27c9fb0"}
EXTRA = 2.0  # seconds asked on top of an exact length: the model ends its songs a few seconds early
pipe = None


def load(folder: str) -> None:
    """`folder`: where the files of MODEL are."""
    global pipe
    from diffusers import AceStepPipeline

    pipe = AceStepPipeline.from_pretrained(folder, dtype=torch.bfloat16)
    pipe.vae.enable_tiling()
    pipe.set_progress_bar_config(disable=True)
    pipe.to("cuda")


def gpu_seconds(length: float, steps: int) -> float:
    """Usual seconds on ZeroGPU for one take."""
    return 0.3 + (length + EXTRA) * steps / 8 * 0.022


def sing(style: str, lyrics: str, length: float, seed: int, bpm: int, key: str, language: str, steps: int):
    """One take, about `length` + EXTRA seconds: float32 (samples, 2) at 48 kHz, in CPU memory."""
    with torch.no_grad():
        audio = pipe(
            prompt=style,
            lyrics=lyrics or "[Instrumental]",
            audio_duration=math.ceil(length + EXTRA),  # some fractions of a second make the pipeline fail
            vocal_language=language,
            num_inference_steps=steps,
            bpm=bpm or None,
            keyscale=key or None,
            timesignature="4",
            generator=torch.Generator("cuda").manual_seed(seed),
        ).audios[0]
    return audio.float().cpu().numpy().T
