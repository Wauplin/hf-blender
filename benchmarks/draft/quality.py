"""`python3 quality.py <pictures folder> [more folders]`: how close a look is to the final of the same frame. SSIM of the lightness, and of its edges
(where things are, whatever the light). A support for the eye, not a verdict. Writes ../data/draft_quality.json."""

import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from skimage.filters import gaussian, sobel
from skimage.metrics import structural_similarity as ssim


def grey(path):
    return np.asarray(Image.open(path).convert("L"), float) / 255


def edges(x):
    e = gaussian(sobel(x), 1)
    return e / (np.percentile(e, 99) + 1e-6)


def main(folders):
    found = {}
    for folder in map(Path, folders):
        for path in sorted(folder.glob("*.png")):
            m = re.match(r"(.+?)-(.+)-(\d+p)-(\d+)\.png", path.name)
            final = folder / f"{m[1]}-final-{m[3]}-{m[4]}.png"
            if m[2] == "final" or not final.exists():
                continue
            a, b = grey(path), grey(final)
            found.setdefault((folder.name, m[1], m[2], m[3]), []).append(
                (ssim(a, b, data_range=1), ssim(edges(a).clip(0, 1), edges(b).clip(0, 1), data_range=1))
            )
    rows = [dict(version=k[0], scene=k[1], look=k[2], size=k[3], frames=len(v), ssim=round(np.mean([x[0] for x in v]), 3), edges=round(np.mean([x[1] for x in v]), 3))
            for k, v in found.items()]  # fmt: skip
    out = Path(__file__).parent.parent / "data/draft_quality.json"
    out.write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")
    scenes = sorted({r["scene"] for r in rows})
    for size in ("480p", "360p"):
        print(size, " " * 12, *(s[:11].rjust(12) for s in scenes))
        for v, look in dict.fromkeys((r["version"], r["look"]) for r in rows if r["size"] == size):
            cell = {r["scene"]: r for r in rows if (r["version"], r["look"], r["size"]) == (v, look, size)}
            print(f"{v} {look:14}", *(f"{cell[s]['ssim']:.2f}/{cell[s]['edges']:.2f}".rjust(12) if s in cell else " " * 12 for s in scenes))


main(sys.argv[1:])
