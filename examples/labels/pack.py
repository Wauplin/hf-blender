"""The two renders -> JPG photos and boxes.json, on a CPU job: python pack.py PHOTOS LABELS OUT"""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from labels import boxes
from PIL import Image

P, L, OUT = sys.argv[1:4]
slots = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "layouts.npz"))["slots"]
PARTS = [5, 8, 9, 10, 11, 12]


def one(n):
    m = np.array(Image.open(f"{L}/{n}").convert("RGB"))[..., 0]
    b = boxes(m)
    Image.open(f"{P}/{n}").convert("RGB").save(f"{OUT}/{n[:-4]}.jpg", quality=95)
    return n[:-4], [
        (PARTS.index(slots[j][0]), x0, y0, x1 - x0, y1 - y0)
        for j, (x0, y0, x1, y1, k) in b.items()
        if slots[j][0] in PARTS and k > 60
    ]


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    names = sorted(set(os.listdir(P)) & set(os.listdir(L)))
    with ProcessPoolExecutor(8) as e:
        d = dict(e.map(one, names, chunksize=20))
    json.dump(d, open(f"{OUT}/boxes.json", "w"))
    print(len(d), "pictures", sum(map(len, d.values())), "boxes")
