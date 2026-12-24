"""Removes the boiling of denoised low-sample frames after rendering, on CPU. python3 temporal.py <frames root> <scene> <variant,variant>

  +tmc<r>   motion-compensated mean of the r frames before and after: DIS optical flow, neighbours count less where they differ (occlusion, reflections)
  +ata      ffmpeg atadenoise (no motion compensation), +hq  ffmpeg hqdn3d temporal only
"""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

cv2.setNumThreads(1)


def gray(im):
    return cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)


def smooth(job):
    paths, k, radius, sigma, out = job
    me = cv2.imread(paths[k])
    h, w = me.shape[:2]
    x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    base, total, weight = me.astype(np.float32), me.astype(np.float32), np.ones((h, w, 1), np.float32)
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    t = time.perf_counter()
    for j in range(max(0, k - radius), min(len(paths), k + radius + 1)):
        if j == k:
            continue
        other = cv2.imread(paths[j])
        flow = dis.calc(gray(me), gray(other), None)
        moved = cv2.remap(other, x + flow[..., 0], y + flow[..., 1], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
        gap = cv2.GaussianBlur(np.abs(moved - base).max(axis=2), (0, 0), 1.5)
        wj = np.exp(-((gap / sigma) ** 2))[..., None]
        total, weight = total + wj * moved, weight + wj
    cv2.imwrite(out, np.clip(total / weight + 0.5, 0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return time.perf_counter() - t


def main():
    root, scene, names = sys.argv[1:4]
    with ProcessPoolExecutor(8) as ex:
        for name in names.split(","):
            src = f"{root}/{scene}/{name}"
            paths = [f"{src}/{f}" for f in sorted(os.listdir(src)) if f.endswith(".png")]
            first = int(os.path.basename(paths[0])[:4])
            for radius, sigma in ((1, 6), (2, 6), (3, 6), (2, 12)):
                out = f"{root}/{scene}/{name}+tmc{radius}" + ("s" if sigma > 6 else "")
                os.makedirs(out, exist_ok=True)
                sec = list(ex.map(smooth, [(paths, k, radius, sigma, f"{out}/{os.path.basename(p)}") for k, p in enumerate(paths)]))
                print("OPT " + json.dumps({"scene": scene, "variant": os.path.basename(out), "cpu_core_s_per_frame": round(float(np.mean(sec)), 2)}), flush=True)
            for tag, flt in (("ata", "atadenoise=0a=0.02:0b=0.04:1a=0.02:1b=0.04:2a=0.02:2b=0.04:s=5"), ("hq", "hqdn3d=0:0:3:3")):
                os.makedirs(f"{root}/{scene}/{name}+{tag}", exist_ok=True)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-start_number", str(first), "-i", f"{src}/%04d.png", "-vf", f"format=yuv444p10le,{flt},format=rgb24", "-start_number", str(first), f"{root}/{scene}/{name}+{tag}/%04d.png"], check=True)  # fmt: skip


main()
