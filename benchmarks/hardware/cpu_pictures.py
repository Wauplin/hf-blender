"""Is it the same picture? Frames of cpu_fleets.py on a CPU and on two GPU types: `python3 cpu_pictures.py` -> ../data/cpu_pictures.json

PSNR in dB and mean difference in levels of 255, against the first fleet of each scene; the second GPU says how much two GPUs differ.
"""

import io
import json
import sys
from pathlib import Path

import numpy as np
from hf_blender.store import Store
from PIL import Image

OUT = Path(__file__).parent.parent / "data" / "cpu_pictures.json"
FLEETS = {
    "motion_graphics": ["light-gpu-balanced", "light-gpu-cheapest", "light-upgrade-99", "light-basic-99"],
    "product": ["medium-gpu-balanced", "medium-gpu-cheapest", "medium-upgrade-99", "medium-basic-99"],
    "forest_or_city": ["forest-720p-gpu-balanced", "forest-720p-upgrade-99", "forest-720p-basic-99"],
}
s, rows = Store(), []


def picture(name, frame):
    for key in s.folders(f"bench-cpu-{name}/shots"):
        if data := s.read(f"bench-cpu-{name}/shots/{key}/frames/{frame:04d}.png"):
            if len(sys.argv) > 1:  # a folder, to look at them
                (Path(sys.argv[1]) / f"{name}-{frame}.png").write_bytes(data)
            return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), float)


for scene, (first, *others) in FLEETS.items():
    for frame in (1, 120, 240):
        reference = picture(first, frame)
        for name in others:
            image = picture(name, frame)
            if reference is None or image is None:
                continue
            gap = image - reference
            rows.append(dict(scene=scene, frame=frame, fleet=name, against=first, psnr_db=round(float(10 * np.log10(255**2 / max((gap**2).mean(), 1e-9))), 1), mean_difference=round(float(abs(gap).mean()), 2), brightness_difference=round(float(gap.mean()), 2)))
            print(rows[-1])
OUT.write_text(json.dumps(rows, indent=1) + "\n")
