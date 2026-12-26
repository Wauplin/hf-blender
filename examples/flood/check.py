"""Reads the water back from the finished pictures. python check.py PICTURES_FOLDER LOG (what `hf scene image` printed)"""

import json
import re
import sys

import numpy as np
from PIL import Image

folder, log = sys.argv[1:3]
text = open(log).read()
staff = {j["level"]: j for j in map(json.loads, re.findall(r"STAFF (\{.*\})", text))}
rows = {j["level"]: j for j in map(json.loads, re.findall(r"CHECK (\{.*\})", text))}


def picture(level):
    name = f"water-at-the-door-street-level-{str(float(level)).replace('.', '-')}-hd.png"
    return np.asarray(Image.open(f"{folder}/{name}").convert("RGB")).astype(float)


for level in ("8.12", "8.62", "9.10"):
    a, s = picture(level), staff[level]
    h, w = a.shape[:2]
    z = np.array([float(k) for k in s["points"]])
    y = np.array([(1 - p[1]) * h for p in s["points"].values()])
    x = round(s["points"]["1.0"][0] * w)
    col = a[:, x - 1 : x + 2].mean(1)
    # the water cuts the staff: the strongest change that is not a change of colour of the staff itself
    jump = np.abs(col[4:] - col[:-4]).sum(1)
    rows_ = [r for r in range(int(y[-1]) + 10, int(y[0]) - 4) if np.abs(y - (r + 2)).min() > 10]
    k = max(rows_, key=lambda r: jump[r]) + 2
    seen = np.interp(k, y[::-1], z[::-1]) + s["base"]
    print(
        level,
        "water asked",
        rows[level]["z"],
        "m, read in the picture",
        round(float(seen), 2),
        "m; one pixel is",
        round(float((z[1] - z[0]) / abs(y[1] - y[0])) * 100, 1),
        "cm",
    )
print("depth at the surveyed marks for 8.62 m, scene against plaque (street marks only)")
for r in rows["8.62"]["rows"]:
    if r["scene_water"]:
        print(
            " ",
            r["id"],
            "plaque",
            r["above"],
            "scene",
            round(r["scene_water"] - r["scene_ground"], 2),
            "ground",
            round(r["scene_ground"] - r["survey_ground"], 2),
            "m from the survey",
        )
