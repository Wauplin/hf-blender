"""Distance of rendered frames to the reference, still and in motion. Runs in a CPU job.

python3 metrics.py <scene> <frames root> <out.json> [--ref ref] [--only prefix,prefix] [--first 49] [--last 60]

Pictures are compared as seen (8-bit sRGB after the view transform); smaller ones are first enlarged with Lanczos.
  psnr, ssim   on the picture / on luma
  flip         NVIDIA FLIP, mean over the picture (0 = same; 0.05 is visible when flipping, 0.1 is obvious), 67 pixels per degree
  flip99       99th percentile: small but strong defects
  boil         flicker you see as moving blotches: RMS of the change of the low-pass error (sigma 6 px) from one frame to the next, 0..255
  grain        the same for the remaining high frequencies: buzzing noise and edges
A constant error (a darker corner) does not count in boil or grain; an error that changes from frame to frame does.
"""

import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

cv2.setNumThreads(1)


def read(path, size=None):
    im = cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB)
    if size and (im.shape[1], im.shape[0]) != size:
        im = cv2.resize(im, size, interpolation=cv2.INTER_LANCZOS4)
    return im.astype(np.float32)


def ssim(a, b):
    a, b = (cv2.cvtColor(x / 255, cv2.COLOR_RGB2GRAY) for x in (a, b))
    g = lambda x: cv2.GaussianBlur(x, (11, 11), 1.5)  # noqa: E731
    ma, mb = g(a), g(b)
    va, vb, cov = g(a * a) - ma * ma, g(b * b) - mb * mb, g(a * b) - ma * mb
    return float((((2 * ma * mb + 1e-4) * (2 * cov + 9e-4)) / ((ma * ma + mb * mb + 1e-4) * (va + vb + 9e-4))).mean())


def one(job):
    import flip_evaluator

    root, ref, name, frames = job
    rows, last = [], None
    step = int(name[-1]) if name[:-1].endswith(("rife", "minterp")) else 0  # judge FLIP and SSIM on the invented frames only
    judged = [f for k, f in enumerate(frames) if k % step] if step else frames
    for f in frames:
        path = f"{root}/{name}/{f:04d}.png"
        if not os.path.exists(path) or not os.path.exists(f"{root}/{ref}/{f:04d}.png"):
            last = None
            continue
        r = read(f"{root}/{ref}/{f:04d}.png")
        x = read(path, (r.shape[1], r.shape[0]))
        err = x - r
        row = {"psnr": float(10 * np.log10(255**2 / max(np.mean(err**2), 1e-9))), "ssim": ssim(x, r), "bias": float(err.mean())} if f in judged else {}
        if f in judged[::4]:
            m = flip_evaluator.evaluate(r / 255, x / 255, "LDR", applyMagma=False)[0]
            row["flip"], row["flip99"] = float(m.mean()), float(np.percentile(m, 99))
        low = cv2.GaussianBlur(err, (0, 0), 6)
        if last is not None:
            row["boil"] = float(np.sqrt(np.mean((low - last[0]) ** 2)))
            row["grain"] = float(np.sqrt(np.mean(((err - low) - last[1]) ** 2)))
        last = (low, err - low)
        rows.append(row)
    keys = {k for r in rows for k in r}
    return name, {"frames": len(rows), **{k: round(float(np.mean([r[k] for r in rows if k in r])), 4) for k in sorted(keys)}} if rows else None


def main():
    scene, root, out, *rest = sys.argv[1:]
    opt = dict(zip(rest[::2], rest[1::2]))
    ref, only = opt.get("--ref", "ref"), tuple(opt.get("--only", "").split(","))
    frames = list(range(int(opt.get("--first", 49)), int(opt.get("--last", 60)) + 1))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "flip-evaluator"], check=False)
    base = f"{root}/{scene}"
    names = [n for n in sorted(os.listdir(base)) if n != ref and n.startswith(only)]
    with ProcessPoolExecutor(int(opt.get("--jobs", 8))) as ex:
        done = dict(ex.map(one, [(base, ref, n, frames) for n in names]))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(done, open(out, "w"), indent=1)
    for n, m in done.items():
        print("OPT " + json.dumps({"scene": scene, "variant": n, **(m or {})}), flush=True)


if __name__ == "__main__":
    main()
