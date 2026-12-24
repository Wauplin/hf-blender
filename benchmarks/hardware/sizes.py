"""raw/sizes.jsonl and raw/small_processes.jsonl -> ../data/lowres_sizes.json, then checks what the planner says of them.

    BENCH_AGENT=<you> python3 launch.py sizes; ... small_processes; PYTHONPATH=../../src python3 sizes.py
"""

import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from collect import PRICES

from hf_blender.billing import STATUS_LAG_SECONDS, billed_minutes
from hf_blender.planner import resize_times, throughput_gain, ShotWork
from hf_blender.hardware import Flavor, data

HERE = Path(__file__).parent
OUT = HERE.parent / "data" / "lowres_sizes.json"
MP = {"480p": 854 * 480 / 1e6, "720p": 0.9216, "1080p": 2.0736, "4k": 8.2944}


def rows(plan):
    path = HERE / "raw" / f"{plan}.jsonl"
    return [json.loads(line) for line in path.open()] if path.exists() else []


def dollars(jobs):
    total = 0
    for job in jobs:
        if job["started"]:
            total += billed_minutes(job["started"], max(job["finished"] - STATUS_LAG_SECONDS, job["started"] + 1)) * PRICES[job["flavor"]] / 60
    return round(total, 2)


def seconds():
    """[{scene, engine, flavor, preset, seconds: {size: median}}]"""
    found = defaultdict(lambda: defaultdict(list))
    for job in rows("sizes"):
        blocks = {b["block"]: b for b in job["blocks"]}
        for r in job["rows"]:
            if r["event"] == "frame" and not r["first"]:
                b = blocks[r["block"]]
                preset, size = r["tag"].split("-", 1)
                found[b["scene"], b["engine"], job["flavor"], preset][size].append(r["s"])
    return [dict(zip(("scene", "engine", "flavor", "preset"), key)) | {"seconds": {n: round(median(v), 3) for n, v in sizes.items()}, "frames": {n: len(v) for n, v in sizes.items()}}
            for key, sizes in sorted(found.items())]  # fmt: skip


def processes():
    """Frames per second of n Blenders on one GPU against one, by size."""
    out, base = [], {}
    for job in rows("small_processes"):
        ends = {r["block"]: r for r in job["rows"] if r["event"] == "block"}
        for b in job["blocks"]:
            per = defaultdict(list)
            for r in job["rows"]:
                if r["event"] == "frame" and r["block"] == b["block"] and not r["first"]:
                    per[r["proc"]].append((r["t"], r["t"] + r["s"]))
            end = ends.get(b["block"], {})
            if len(per) < b["procs"] or any(end.get("codes", [1])):
                continue
            a, z = max(v[0][0] for v in per.values()), min(v[-1][1] for v in per.values())
            if z <= a:
                continue
            fps = sum(max(0, min(e, z) - max(s, a)) / (e - s) for v in per.values() for s, e in v) / (z - a)
            size = b["steps"][0]["tag"].split("-")[1]
            key = job["flavor"], b["scene"], b["engine"], size
            if b["procs"] == 1:
                base[key] = 1 / median(e - s for v in per.values() for s, e in v)
            out.append(dict(zip(("flavor", "scene", "engine", "size"), key)) | dict(procs=b["procs"], fps=round(fps, 2), gain=round(fps / base[key], 2), usd_1000=round(1000 / fps * PRICES[job["flavor"]] / 3600, 3),
                       gpu_util=end.get("gpu_util"), cpu_cores=end.get("cpu_cores"), ram_mb=end.get("ram_mb"), vram_mb=end.get("vram_mb")))  # fmt: skip
    return out


def resize_check(table):
    """planner.resize_times against measured frames, as if the probe had measured its half size: {engine: {"720p>4k": [rms, worst]}}."""
    errors = defaultdict(list)
    for row in table:
        v = row["seconds"]
        slope = (v["720p"] - v["480p"]) / (MP["720p"] - MP["480p"])
        for a, b in (("1080p", "720p"), ("720p", "1080p"), ("720p", "4k"), ("1080p", "4k"), ("1080p", "480p")):
            if a in v and b in v:
                half = max(0.05, v["480p"] + slope * (MP[a] / 4 - MP["480p"]))  # on the line through 480p and 720p
                probe = {"mean_seconds": v[a], "error": 0, "half_size_ratio": half / v[a]}
                guess = resize_times({"x": probe}, row["engine"], MP[b] / MP[a])["x"]["mean_seconds"]
                errors[row["engine"], f"{a}>{b}"].append(math.log(guess / v[b]))
    out = defaultdict(dict)
    for (engine, way), e in errors.items():
        out[engine][way] = {"rms": round(math.sqrt(sum(x * x for x in e) / len(e)), 3), "bias": round(math.exp(sum(e) / len(e)) - 1, 3), "cases": len(e)}
    return out


def gain_check(table, runs):
    """planner.throughput_gain against the measured gains."""
    known, errors = data()["flavors"], defaultdict(list)
    cpus = {"t4-small": 4, "l4x1": 8, "a10g-small": 4, "l40sx1": 8, "rtx-pro-6000": 23}
    first = {(r["flavor"], r["scene"], r["engine"], r["size"]): r for r in runs if r["procs"] == 1}
    for r in runs:
        if r["procs"] == 1:
            continue
        one, entry = first[r["flavor"], r["scene"], r["engine"], r["size"]], known[r["flavor"]]
        flavor = Flavor(r["flavor"], 1, "", 96, "", entry["speed"], "", 0, split={k: entry[k] for k in ("overhead", "gpu", "cpu")}, cpus=cpus[r["flavor"]])
        shot = ShotWork("", 1, r["engine"], MP[r["size"]], {r["flavor"]: 1 / one["gain"] / one["fps"]}, 0, 0, 0, cpu_seconds=(one["cpu_cores"] or 1) / one["fps"])
        errors[r["procs"]].append((math.log(throughput_gain(shot, flavor, r["procs"]) / r["gain"])))
    return {n: {"rms": round(math.sqrt(sum(x * x for x in e) / len(e)), 2), "bias": round(math.exp(sum(e) / len(e)) - 1, 2)} for n, e in sorted(errors.items())}


def main():
    table, runs = seconds(), processes()
    data_ = {"about": "2026-12-24, Blender 5.2.6, presets social and standard of kit.render, tile_size 4096. Made by benchmarks/hardware/sizes.py",
             "dollars": {plan: dollars(rows(plan)) for plan in ("sizes", "small_processes")}, "seconds": table, "processes": runs,
             "resize_check": resize_check(table), "gain_check": gain_check(table, runs)}  # fmt: skip
    OUT.write_text(json.dumps(data_, indent=1) + "\n")
    print(json.dumps({k: data_[k] for k in ("dollars", "resize_check", "gain_check")}, indent=1))


main()
