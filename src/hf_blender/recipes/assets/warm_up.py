"""On the newest cards the driver compiles its kernels at their first use, one after the other: 17 s in all. It keeps them on the
disk, for any process. So three processes do it while ComfyUI starts: warm_up.py <part>. Elsewhere this costs a second."""

import sys

import torch
from torch.nn import functional

PARTS = ("points", "arithmetic", "layers")


def zeros(kind=torch.float32) -> torch.Tensor:
    return torch.zeros(3, 1024, 1024, device="cuda", dtype=kind)


def convolve(size: int) -> None:
    functional.conv2d(zeros()[None], torch.zeros(64, 3, size, size, device="cuda"), stride=size)


def warm_up(part: str) -> None:
    x = zeros()
    if part == "points":
        convolve(1)
    elif part == "arithmetic":
        (255.0 * x).clip(0, 255).round().div(255) + x
    else:
        convolve(4)
        convolve(3)
        functional.layer_norm(functional.gelu(x), (1024,)).masked_fill(x > 0.5, 0)
        for kind in (torch.float32, torch.bfloat16, torch.float16):
            zeros(kind) @ zeros(kind)
        torch.cdist(x, x)


if __name__ == "__main__":
    warm_up(sys.argv[1])
