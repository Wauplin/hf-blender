"""raw/*.jsonl -> the committed tables: ../data/hardware_jobs.csv, hardware_blocks.csv, hardware_frames.csv. `python3 collect.py`"""

import csv
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE.parent / "data"
sys.path.insert(0, str(HERE.parents[1] / "src"))
from hf_blender.billing import STATUS_LAG_SECONDS, billed_minutes  # noqa: E402

PRICES = {  # dollars per hour, `hf jobs hardware`, 2026-12-23
    "cpu-basic": 0.01, "cpu-upgrade": 0.03, "cpu-performance": 1.9, "cpu-xl": 1.0, "t4-small": 0.4, "t4-medium": 0.6, "l4x1": 0.8, "a10g-small": 1.0, "a10g-large": 1.5,
    "a10g-largex2": 3.0, "a10g-largex4": 5.0, "l40sx1": 1.8, "l40sx4": 8.3, "rtx-pro-6000": 2.75, "rtx-pro-6000x2": 5.5, "a100-large": 2.5, "h200": 5.0,
}  # fmt: skip
PLANS = ["matrix", "cpu", "scaling", "shots", "sweep", "processes", "multigpu", "tiles", "denoise", "tiles2"]


def write(name, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (DATA / name).open("w", newline="") as f:
        w = csv.DictWriter(f, keys, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(name, len(rows))


def main():
    jobs, blocks, frames = [], [], []
    for plan in PLANS:
        path = HERE / "raw" / f"{plan}.jsonl"
        for line in path.open() if path.exists() else []:
            d = json.loads(line)
            start, end = d["started"], d["finished"]
            minutes = billed_minutes(start, max(end - STATUS_LAG_SECONDS, start + 1)) if start else 0
            machine = next((r for r in d["rows"] if r["event"] == "machine"), {})
            key = dict(plan=plan, flavor=d["flavor"], job=d["job"])
            jobs.append({**key, "name": d["name"], "stage": d["stage"], "message": d["message"], "created": round(d["created"]), "queue_s": round(start - d["created"], 1) if start else "",
                         "run_s": round(end - start, 1) if start else "", "billed_min": minutes, "usd": round(minutes * PRICES[d["flavor"]] / 60, 4), "cpu": machine.get("cpu"), "cores": machine.get("cores")})  # fmt: skip
            asked = {b["block"]: b for b in d["blocks"]}
            loads = {}
            for r in d["rows"]:
                if r["event"] == "loaded":
                    loads.setdefault(r["block"], []).append(r)
            for r in d["rows"]:
                if r["event"] not in ("block", "frame"):
                    continue
                b = asked[r["block"]]
                head = {**key, "scene": b["scene"], "engine": b["engine"], "block": r["block"]}
                if r["event"] == "block":
                    up = lambda k: "|".join(map(str, r.get(k) or []))
                    ready = loads.get(r["block"], [{}])
                    blocks.append({**head, "procs": b.get("procs", 1), "exit": up("codes"), "killed": int(r.get("killed", False)), "boot_s": ready[0].get("boot_s"), "load_s": ready[0].get("load_s"),
                                   "wall_s": r.get("wall_s"), "gpu_util": up("gpu_util"), "power_w": up("power_w"), "cpu_cores": r.get("cpu_cores"), "ram_mb": r.get("ram_mb"), "vram_mb": up("vram_mb")})  # fmt: skip
                else:
                    frames.append({**head, **{k: r.get(k, "") for k in ("proc", "tag", "frame", "first", "res", "samples", "threshold", "t", "s", "sync_s", "bvh_s", "render_s", "last_sample")}})
    write("hardware_jobs.csv", jobs)
    write("hardware_blocks.csv", blocks)
    write("hardware_frames.csv", frames)
    print("dollars", round(sum(j["usd"] for j in jobs), 2), {p: round(sum(j["usd"] for j in jobs if j["plan"] == p), 2) for p in PLANS})


if __name__ == "__main__":
    main()
