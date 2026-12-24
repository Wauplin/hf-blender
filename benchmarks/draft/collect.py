"""raw/*.jsonl -> ../data/draft_frames.csv, draft_blocks.csv, draft_jobs.csv, draft_summary.json. `python3 collect.py [table]`"""

import csv
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE.parent / "data"
sys.path[:0] = [str(HERE.parents[1] / "src"), str(HERE.parent / "hardware")]
from collect import PRICES  # noqa: E402
from hf_blender.billing import STATUS_LAG_SECONDS, billed_minutes  # noqa: E402


def write(name, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with (DATA / name).open("w", newline="") as f:
        w = csv.DictWriter(f, keys, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    jobs, blocks, frames, summary = [], [], [], []
    for path in sorted((HERE / "raw").rglob("*.jsonl")):
        plan = ("spent/" if path.parent.name == "spent" else "") + path.stem
        for line in path.open():
            d = json.loads(line)
            if not d["started"]:
                continue
            minutes = billed_minutes(d["started"], max(d["finished"] - STATUS_LAG_SECONDS, d["started"] + 1))
            jobs.append(dict(plan=plan, name=d["name"], flavor=d["flavor"], job=d["job"], stage=d["stage"], queue_s=round(d["started"] - d["created"], 1),
                             run_s=round(d["finished"] - d["started"], 1), billed_min=minutes, usd=round(minutes * PRICES[d["flavor"]] / 60, 5)))  # fmt: skip
            if plan.startswith("spent") or "blocks" not in d:
                continue
            for b in d["blocks"]:
                rows = [r for r in d["rows"] if r.get("block") == b["block"]]
                shots = [r for r in rows if r["event"] == "frame"]
                load = next((r for r in rows if r["event"] == "loaded"), {})
                end = next((r for r in rows if r["event"] == "block"), {})
                key = dict(plan=plan, flavor=d["flavor"], scene=b["scene"], look=b["look"], samples=b.get("samples", ""), procs=b["procs"])
                start = round(load.get("boot_s", 0) + load.get("load_s", 0) + load.get("raw_s", 0) + load.get("cycles_s", 0), 2)
                firsts = [r["s"] for r in shots if r["first"]]
                blocks.append({**key, "device": load.get("device"), "killed": end.get("killed"), "exit": "|".join(map(str, end.get("codes", []))), "start_s": start,
                               "raw_s": load.get("raw_s"), "first_s": max(firsts, default=""), "ram_mb": end.get("ram_mb"), "cpu_cores": end.get("cpu_cores"),
                               "gpu_util": "|".join(map(str, end.get("gpu_util", []))), "vram_mb": "|".join(map(str, end.get("vram_mb", [])))})  # fmt: skip
                for r in shots:
                    frames.append({**key, "proc": r["proc"], "size": r["size"], "frame": r["frame"], "first": r["first"], "s": r["s"], "bytes": r["bytes"]})
                for size in ("360p", "480p"):
                    steady = [r for r in shots if r["size"] == size and not r["first"]]
                    if size not in [s["size"] for s in b["steps"]]:
                        continue
                    if not steady:
                        summary.append({**key, "size": size, "s": None, "first_s": max(firsts, default=None), "start_s": start})
                        continue
                    s = statistics.median(r["s"] for r in steady)
                    # frames per second of the whole machine: between the start of the last Blender and the end of the first
                    each = [[r for r in steady if r["proc"] == p] for p in range(b["procs"])]
                    if b["procs"] > 1 and all(each):
                        a, z = max(e[0]["t"] for e in each), min(e[-1]["t"] + e[-1]["s"] for e in each)
                        inside = sum(max(0, min(z, r["t"] + r["s"]) - max(a, r["t"])) / r["s"] for r in steady)
                        rate = inside / (z - a) if z > a else b["procs"] / s
                    else:
                        rate = b["procs"] / s
                    summary.append({**key, "size": size, "s": round(s, 3), "n": len(steady), "fps": round(rate, 3), "first_s": max(firsts, default=None), "start_s": start,
                                    "usd_1000": round(PRICES[d["flavor"]] / 3600 / rate * 1000, 4)})  # fmt: skip
    write("draft_jobs.csv", jobs)
    write("draft_blocks.csv", blocks)
    write("draft_frames.csv", frames)
    (DATA / "draft_summary.json").write_text("[\n" + ",\n".join(json.dumps(r) for r in summary) + "\n]\n")
    print("dollars", round(sum(j["usd"] for j in jobs), 2))
    return summary


def table(summary, plan, size, key="s"):
    scenes = list(dict.fromkeys(r["scene"] for r in summary))
    rows = [r for r in summary if r["plan"] == plan and r["size"] == size]
    print(f"\n{plan} {size} {key}\n{'':34}" + "".join(f"{s[:11]:>13}" for s in scenes))
    for who in sorted({(r["look"], r["flavor"], r["procs"]) for r in rows}):
        cells = {r["scene"]: r for r in rows if (r["look"], r["flavor"], r["procs"]) == who}
        print(f"{who[0]:13} {who[1]:16} x{who[2]:<2}", "".join(f"{cells[s].get(key) if s in cells else '-'!s:>13}" if s in cells and cells[s].get(key) is not None else f"{'-':>13}" for s in scenes))


if __name__ == "__main__":
    got = main()
    for plan in sys.argv[1:]:
        for key in ("s", "usd_1000", "first_s"):
            table(got, plan, "480p", key)
        table(got, plan, "360p")
