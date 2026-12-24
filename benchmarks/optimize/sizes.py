"""How many samples does a small picture need? Compares the frames of `plans.py heights` with references. Runs in a CPU job.

python3 sizes.py <scene> <frames of heights> <frames of optimize, for the reference at 1080p> <out.json>

Each variant is judged three times, always as a person sees it:
  own      at its own size, against a reference rendered at that size (2048 samples; 4096 at 1080p): the noise alone
  full     enlarged to 1920x1080 (Lanczos, like a video player), against the reference at 1080p: noise and lost detail
  phone    reduced to 430 pixels wide, against the reference at 1080p reduced in the same way
boil and grain: see metrics.py. Their scale follows the picture (sigma = 6 pixels at 1080p, 4 at 720p), so that a blotch of the same size
on the screen counts the same.
"""

import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

FRAMES = range(49, 61)
cv2.setNumThreads(1)


def read(path):
    return cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB).astype(np.float32)


def fit(image, size):
    if (image.shape[1], image.shape[0]) == size:
        return image
    smaller = size[0] < image.shape[1]
    return np.clip(cv2.resize(image, size, interpolation=cv2.INTER_AREA if smaller else cv2.INTER_LANCZOS4), 0, 255)


def compare(pairs):
    """[(picture, reference)] of consecutive frames -> mean numbers."""
    import flip_evaluator

    rows, last = [], None
    for number, (x, ref) in enumerate(pairs):
        error = x - ref
        row = {"psnr": float(10 * np.log10(255**2 / max(np.mean(error**2), 1e-9)))}
        if number % 4 == 0:
            row["flip"] = float(flip_evaluator.evaluate(ref / 255, x / 255, "LDR", applyMagma=False)[0].mean())
        low = cv2.GaussianBlur(error, (0, 0), 6 * x.shape[0] / 1080)
        if last is not None:
            row["boil"] = float(np.sqrt(np.mean((low - last[0]) ** 2)))
            row["grain"] = float(np.sqrt(np.mean(((error - low) - last[1]) ** 2)))
        last = low, error - low
        rows.append(row)
    return {key: round(float(np.mean([row[key] for row in rows if key in row])), 4) for key in ("psnr", "flip", "boil", "grain")}


def one(job):
    folder, reference_hd, name = job
    height = name.split("_")[0]
    eevee = "_e" in name
    own = [read(f"{folder}/{name}/{f:04d}.png") for f in FRAMES]
    hd = [read(f"{folder}/s1080_e512/{f:04d}.png" if eevee else f"{reference_hd}/ref/{f:04d}.png") for f in FRAMES]
    ref = hd if height == "s1080" else [read(f"{folder}/{height}_{'e512' if eevee else 'ref'}/{f:04d}.png") for f in FRAMES]
    out = {"own": compare(zip(own, ref)), "full": compare((fit(x, (1920, 1080)), r) for x, r in zip(own, hd)), "phone": compare((fit(x, (430, 242)), fit(r, (430, 242))) for x, r in zip(own, hd))}
    if height == "s1080" and not eevee:  # 1080p reduced to 720p, against pictures rendered at 720p
        small = [read(f"{folder}/s720_ref/{f:04d}.png") for f in FRAMES]
        out["reduced_to_720p"] = compare((fit(x, (1280, 720)), r) for x, r in zip(own, small))
    return name, out


def main():
    scene, root, optimize, out = sys.argv[1:]
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "flip-evaluator"], check=False)
    folder = f"{root}/{scene}"
    names = sorted(name for name in os.listdir(folder) if name.startswith("s"))
    with ProcessPoolExecutor(8) as pool:
        done = dict(pool.map(one, [(folder, f"{optimize}/{scene}", name) for name in names]))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(done, open(out, "w"), indent=1)
    for name, row in done.items():
        print("OPT " + json.dumps({"scene": scene, "variant": name, **row}), flush=True)


if __name__ == "__main__":
    main()
