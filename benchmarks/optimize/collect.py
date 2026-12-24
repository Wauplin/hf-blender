"""Joins the timing logs and the metrics of the bucket into benchmarks/data/optimize_sweep.json, and prints a table.

python benchmarks/optimize/collect.py [scene|all] [variant prefix,...]      (--sync downloads first)
"""

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE.parent / "data" / "optimize_sweep.json"
CACHE = pathlib.Path("/tmp/opt_cache")
ROOT = "hf://buckets/Wauplin/blender-projects/_bench/optimize"


def gather():
    for d in ("logs", "metrics"):
        subprocess.run(["hf", "buckets", "sync", f"{ROOT}/{d}", str(CACHE / d)], check=True, capture_output=True)
    out = {}
    for p in sorted((CACHE / "logs").glob("*.jsonl"), key=lambda p: p.stat().st_mtime):
        if p.name.startswith("probe-"):
            continue
        runs = {}
        for r in map(json.loads, p.read_text().splitlines()):
            runs.setdefault((r["scene"], r["variant"]), []).append(r)
        for (scene, variant), rows in runs.items():
            later = rows[1:] or rows
            out.setdefault(scene, {})[variant] = {
                "s_per_frame": round(statistics.median(r["total_s"] for r in later), 3),
                "first_s": rows[0]["total_s"],
                "before_first_sample_s": round(statistics.median(r["before_first_sample_s"] for r in later), 3),
                "png_mb": round(statistics.mean(r["bytes"] for r in rows) / 1e6, 2),
                "size": [rows[0]["w"], rows[0]["h"]],
                "gpu": rows[0]["gpu"],
            }
    for p in sorted((CACHE / "metrics").glob("*.json"), key=lambda p: p.stat().st_mtime):
        scene = p.stem.split("-")[0]  # <scene>-<tag>.json
        for variant, m in json.loads(p.read_text()).items():
            if m:
                out.setdefault(scene, {}).setdefault(variant, {}).update(m)
    # Runs that are wrong: options leaked from another variant, SwinIR in half precision (black pictures)
    for scene, variants in out.items():
        for name in [n for n in variants if n == "e64_allHQ" or (n.endswith("+swinir") and variants[n].get("flip", 0) > 0.8)]:
            del variants[name]
    return out


def main():
    args = [a for a in sys.argv[1:] if a != "--sync"]
    if "--sync" in sys.argv or not DATA.exists():
        DATA.write_text(json.dumps(gather(), indent=1, sort_keys=True))
    data = json.loads(DATA.read_text())
    scenes = list(data) if not args or args[0] == "all" else args[0].split(",")
    only = tuple(args[1].split(",")) if len(args) > 1 else ("",)
    keys = ("s_per_frame", "flip", "flip99", "psnr", "ssim", "boil", "grain", "bias")
    for s in scenes:
        print(f"\n{s:22}" + "".join(f"{k[:9]:>10}" for k in keys))
        for v, m in sorted(data[s].items()):
            if v.startswith(only):
                print(f"{v:22}" + "".join(f"{m.get(k, float('nan')):10.3f}" for k in keys))


if __name__ == "__main__":
    main()
