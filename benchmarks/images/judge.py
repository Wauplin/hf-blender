"""CPU job: distance of each picture of the plan `quality` to its reference, and sheets of crops at 100%, to be looked at.

    python3 judge.py      reads /bench/out/quality-*, prints `IMG {json}`, writes /bench/sheets/<scene>.png

flip: NVIDIA FLIP, mean over the picture, 67 pixels per degree (0.02 hard to see, 0.05 visible side by side). flip99: its 99th percentile, small but strong defects.
"""

import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

SHOWN = ("c0064", "c0128", "c0256", "c0512", "c1024", "c4096", "ref", "e0128")
CROP = 320


def read(path):
    return cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB).astype(np.float32) / 255


def distance(job):
    import flip_evaluator

    scene, tag, path, reference = job
    a, b = read(reference), read(path)
    errors = flip_evaluator.evaluate(a, b, "LDR", applyMagma=False)[0]
    psnr = 10 * np.log10(1 / max(np.mean((a - b) ** 2), 1e-12))
    return {
        "scene": scene,
        "tag": tag,
        "flip": round(float(errors.mean()), 4),
        "flip99": round(float(np.percentile(errors, 99)), 4),
        "psnr": round(float(psnr), 2),
    }


def worst_place(folder):
    """Where 128 samples differ the most from the reference: the crop that shows something."""
    error = np.abs(read(folder / "c0128.png") - read(folder / "ref.png")).mean(axis=2)
    mean = cv2.blur(error, (CROP, CROP))
    half = CROP // 2
    y, x = np.unravel_index(mean[half:-half, half:-half].argmax(), mean[half:-half, half:-half].shape)
    return x, y


def sheet(folder, out):
    x, y = worst_place(folder)
    cells = []
    for tag in SHOWN:
        cell = cv2.imread(str(folder / f"{tag}.png"))[y : y + CROP, x : x + CROP].copy()
        cell = cv2.resize(cell, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_NEAREST)
        cv2.putText(cell, tag, (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(cell, tag, (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 1, cv2.LINE_AA)
        cells.append(cell)
    cv2.imwrite(str(out), np.vstack([np.hstack(cells[:4]), np.hstack(cells[4:])]))


def main():
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "flip-evaluator"], check=True)
    root = Path("/bench/out")
    jobs = []
    Path("/bench/sheets").mkdir(exist_ok=True)
    for folder in sorted(root.glob("quality-*")):
        scene = folder.name.partition("-")[2]
        jobs += [
            (scene, path.stem, path, folder / "ref.png") for path in sorted(folder.glob("*.png")) if path.stem != "ref"
        ]
        sheet(folder, Path("/bench/sheets") / f"{scene}.png")
    with ProcessPoolExecutor(8) as pool:
        for row in pool.map(distance, jobs):
            print("IMG " + json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
