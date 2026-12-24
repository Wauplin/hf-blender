"""CPU against GPU, frame by frame: raw/cpu_*.jsonl, raw/gpu_*.jsonl and the GPU table -> ../data/cpu_frames.csv, cpu_summary.json.

    BENCH_AGENT=<you> python3 launch.py cpu_hd; ... cpu_presets; cpu_levers; gpu_presets; gpu_720p; gpu_several; then python3 cpu.py [--tables]

Prices are dollars per 1000 frames of pure rendering, without start nor minute rounding: cpu_fleets.py has the whole bill. A machine
is compared with GPUs on the same frames. Nothing is extrapolated: a scene that did not finish has no price.
"""

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

from collect import DATA, HERE, PRICES
from hf_blender.billing import STATUS_LAG_SECONDS, billed_minutes

NEW = ["cpu_hd", "cpu_presets", "cpu_levers", "gpu_presets", "gpu_720p", "gpu_several"]
CPUS = ["cpu-basic", "cpu-upgrade", "cpu-xl", "cpu-performance"]
GPUS = ["t4-small", "l4x1", "a10g-small", "l40sx1", "rtx-pro-6000"]
SCENES = ["motion_graphics", "isometric_room", "product", "forest_or_city", "glass_caustics", "interior", "volumetrics"]


def usd(flavor, seconds):
    return round(seconds * PRICES[flavor] / 3.6, 3)


def read():
    """(one row per frame, one per block, dollars per plan)"""
    frames, blocks, dollars = [], [], {}
    for plan in NEW:
        path = HERE / "raw" / f"{plan}.jsonl"
        for job in map(json.loads, path.open() if path.exists() else []):
            if job["started"]:
                minutes = billed_minutes(job["started"], max(job["finished"] - STATUS_LAG_SECONDS, job["started"] + 1))
                dollars[plan] = dollars.get(plan, 0) + minutes * PRICES[job["flavor"]] / 60
            machine = next((r for r in job["rows"] if r["event"] == "machine"), {})
            asked = {b["block"]: b for b in job["blocks"]}
            for r in job["rows"]:
                if r["event"] not in ("frame", "block"):
                    continue
                b = asked[r["block"]]
                head = dict(plan=plan, flavor=job["flavor"], job=job["job"], scene=b["scene"], block=r["block"])
                if r["event"] == "frame":
                    keep = ("proc", "tag", "frame", "first", "res", "samples", "threshold", "s", "sync_s", "render_s", "t")
                    # with `once`, the first frame of the process is a real one: a CPU has nothing to warm up but the scene update
                    frames.append(head | {k: r.get(k, "") for k in keep} | {"first": int(bool(r["first"]) and not b.get("once"))})
                else:
                    blocks.append(head | dict(procs=b.get("procs", 1), threads=b.get("threads") or machine.get("cores"), asked=[s["tag"] for s in b["steps"]], kill_s=b.get("kill_s"), cpu=machine.get("cpu"),
                                              killed=r.get("killed"), exit=r.get("codes"), wall_s=r.get("wall_s"), cpu_cores=r.get("cpu_cores"), ram_mb=r.get("ram_mb")))  # fmt: skip
    return frames, blocks, {k: round(v, 2) for k, v in dollars.items()}


def gpu_table():
    """{(setting, size, scene, flavor): {frame: [seconds]}} at the settings of docs/hardware.md, from hardware_frames.csv"""
    out = defaultdict(lambda: defaultdict(list))
    for r in csv.DictReader((DATA / "hardware_frames.csv").open()):
        size = {("matrix", "hd"): "1080p", ("scaling", "res-720p"): "720p"}.get((r["plan"], r["tag"]))
        if size and r["engine"] == "cycles" and r["first"] == "0" and r["flavor"] in GPUS:
            out["full", size, r["scene"], r["flavor"]][int(r["frame"])].append(float(r["s"]))
    return out


def machine_seconds(frames, block):
    """Seconds between two frames of a machine, whatever its number of Blenders."""
    mine = [r for r in frames if r["job"] == block["job"] and r["block"] == block["block"] and not r["first"]]
    return 1 / sum(1 / median([r["s"] for r in mine if r["proc"] == p]) for p in {r["proc"] for r in mine}) if mine else None


def several(frames, blocks):
    """Several Blenders on one GPU, where that was measured: {(setting, size, scene, flavor): (Blenders, dollars per 1000 frames)}"""
    runs = [(("full", "1080p", r["scene"], r["flavor"]), int(r["setup"][1:]), r["usd_1000"]) for r in json.loads((DATA / "hardware_summary.json").read_text())["processes"] if r["engine"] == "cycles" and r["setup"][1:].isdigit()]
    runs += [(("social", r["size"], r["scene"], r["flavor"]), r["procs"], r["usd_1000"]) for r in json.loads((DATA / "lowres_sizes.json").read_text())["processes"] if r["engine"] == "cycles"]
    runs += [((*b["asked"][0].split("-"), b["scene"], b["flavor"]), b["procs"], usd(b["flavor"], machine_seconds(frames, b))) for b in blocks if b["plan"] == "gpu_several"]
    best = {}
    for key, procs, price in runs:
        if procs > 1 and price < best.get(key, (0, 1e9))[1]:
            best[key] = procs, price
    return best


def compare(frames, blocks):
    seconds = gpu_table()
    for r in frames:
        if r["plan"] not in ("cpu_levers", "gpu_several") and not r["first"]:
            seconds[(*r["tag"].split("-"), r["scene"], r["flavor"])][r["frame"]].append(r["s"])
    shared_gpu, rows = several(frames, blocks), []
    for setting in ("full", "social", "spp32"):
        for size in ("1080p", "720p"):
            for scene in SCENES:
                cpu, gpu = {}, {}
                times = {f: seconds[setting, size, scene, f] for f in CPUS + GPUS if seconds.get((setting, size, scene, f))}
                tag = f"{setting}-{size}"
                for f in CPUS:
                    block = next((b for b in blocks if b["scene"] == scene and b["flavor"] == f and tag in b["asked"] and b["plan"] != "cpu_levers"), None)
                    if f in times:
                        values = [median(v) for v in times[f].values()]
                        cpu[f] = dict(s=round(median(values), 1), frames=len(values), slowest_s=round(max(values), 1), usd_1000=usd(f, median(values)), ram_mb=block["ram_mb"], cores_used=block["cpu_cores"])
                    elif block and any(r["job"] == block["job"] for r in frames):
                        cpu[f] = dict(not_measured="the other sample count took all the time of the job")
                    elif block:
                        cpu[f] = dict(did_not_finish_in_min=round(block["wall_s"] / 60) if block["killed"] else None, exit=block["exit"], ram_mb=block["ram_mb"])
                for f in GPUS:
                    if f in times:
                        value = median([median(v) for v in times[f].values()])
                        gpu[f] = dict(s=round(value, 2), frames=len(times[f]), usd_1000=usd(f, value))
                        more = shared_gpu.get((setting, size, scene, f))
                        if more and more[1] < 0.95 * gpu[f]["usd_1000"]:
                            gpu[f] |= dict(blenders=more[0], usd_1000_several=more[1])
                price = lambda g: gpu[g].get("usd_1000_several", gpu[g]["usd_1000"])  # noqa: E731
                best_gpu = min(gpu, key=price) if gpu else None
                done = [f for f in cpu if "s" in cpu[f]]
                best_cpu = min(done, key=lambda f: cpu[f]["usd_1000"]) if done else None
                row = dict(setting=setting, size=size, scene=scene, cpu=cpu, gpu=gpu, best_cpu=best_cpu, best_gpu=best_gpu)
                if best_cpu and best_gpu:
                    shared = set(times[best_cpu]) & set(times[best_gpu])
                    if shared:
                        slower = median([median(times[best_cpu][k]) / median(times[best_gpu][k]) for k in shared])
                        together = price(best_gpu) / gpu[best_gpu]["usd_1000"]
                        row |= dict(shared_frames=len(shared), cpu_over_gpu_seconds=round(slower), cpu_over_gpu_price=round(slower * PRICES[best_cpu] / PRICES[best_gpu] / together, 2))
                rows.append(row)
    return rows


def levers(frames, blocks):
    """Frames per second of a machine with n Blenders of t threads; the denoiser and tiles."""
    out, side = [], defaultdict(list)
    for b in blocks:
        if b["plan"] != "cpu_levers":
            continue
        mine = [r for r in frames if r["job"] == b["job"] and r["block"] == b["block"] and not r["first"]]
        if len(b["asked"]) > 1:
            for r in mine:
                side[b["flavor"], r["tag"]].append(r["s"])
        elif mine:
            each = machine_seconds(frames, b)
            out.append(dict(flavor=b["flavor"], scene=b["scene"], blenders=b["procs"], threads=b["threads"], frames=len(mine), seconds_per_frame_of_machine=round(each, 2), usd_1000=usd(b["flavor"], each), cores_used=b["cpu_cores"], ram_mb=b["ram_mb"]))
    return out, [dict(flavor=f, tag=t, s=round(median(v), 2)) for (f, t), v in side.items()]


def tables(rows, lever):
    for setting in ("full", "social", "spp32"):
        for size in ("1080p", "720p"):
            print(f"\n{setting} {size}\n" + "|".join(["scene", *CPUS, "best GPU", "price ratio", "time ratio"]))
            for r in (r for r in rows if (r["setting"], r["size"]) == (setting, size)):
                show = lambda c: "" if not c else f"{c['s']} (${c['usd_1000']:.2f})" if "s" in c else "not measured" if "not_measured" in c else f"DNF {c['did_not_finish_in_min']} min {c['exit']}"  # noqa: E731
                g = r["gpu"].get(r["best_gpu"], {})
                print("|".join([r["scene"], *(show(r["cpu"].get(f)) for f in CPUS), f"{r['best_gpu']} {g.get('s')} x{g.get('blenders', 1)} (${g.get('usd_1000_several', g.get('usd_1000'))})", str(r.get("cpu_over_gpu_price")), str(r.get("cpu_over_gpu_seconds"))]))
    for x in lever:
        print(x)


def main():
    frames, blocks, dollars = read()
    rows = compare(frames, blocks)
    lever, side = levers(frames, blocks)
    with (DATA / "cpu_frames.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, list(frames[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(frames)
    about = "2026-12-24, Blender 5.2.6, Cycles, OpenImageDenoise. full: samples of docs/hardware.md, noise threshold 0.02; social: our preset, 64 samples; spp32: the same with 32. Made by benchmarks/hardware/cpu.py"
    head = dict(about=about, prices_usd_per_hour={f: PRICES[f] for f in CPUS + GPUS}, dollars_spent=dollars)
    (DATA / "cpu_summary.json").write_text(json.dumps(head | dict(frames=rows, levers=lever, denoiser_and_tiles=side), indent=1) + "\n")
    print(dollars)
    if "--tables" in sys.argv:
        tables(rows, [*lever, *side])


if __name__ == "__main__":
    main()
