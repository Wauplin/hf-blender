"""Tables of ../data/hardware_*.csv -> ../data/hardware_summary.json, and the `flavors` part of src/hf_blender/data/hardware.json.

    python3 analyse.py            needs numpy and scipy
"""

import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from statistics import geometric_mean, mean, median

import numpy as np
from scipy.optimize import least_squares

HERE = Path(__file__).parent
DATA = HERE.parent / "data"
PLANNER = HERE.parents[1] / "src/hf_blender/data/hardware.json"
sys.path.insert(0, str(HERE.parents[1] / "src"))
from collect import PRICES  # noqa: E402

from hf_blender.planner import frame_curve, sample_frames, scaled_seconds  # noqa: E402

SCENES = ["motion_graphics", "isometric_room", "product", "forest_or_city", "glass_caustics", "interior", "volumetrics"]
FLAVORS = ["t4-small", "l4x1", "a10g-small", "a10g-large", "l40sx1", "rtx-pro-6000"]
REF = "l4x1"
MP = {"360p": 0.2304, "720p": 0.9216, "1080p": 2.0736, "1440p": 3.6864, "4k": 8.2944}


def read(name):
    return list(csv.DictReader((DATA / f"hardware_{name}.csv").open()))


JOBS, BLOCKS, FRAMES = read("jobs"), read("blocks"), read("frames")
STEADY = defaultdict(dict)  # (plan, scene, engine, flavor, tag) -> {frame: seconds}
SYNC = defaultdict(list)
for r in FRAMES:
    if r["first"] == "0" and r["plan"] not in ("processes", "multigpu"):
        key = r["plan"], r["scene"], r["engine"], r["flavor"], r["tag"]
        STEADY[key][int(r["frame"])] = float(r["s"])
        if r["sync_s"]:
            SYNC[key].append(float(r["sync_s"]))


def hd(scene, engine, flavor):
    return STEADY.get(("matrix", scene, engine, flavor, "hd"), {})


def pair(scene, engine, a, b):
    """Mean seconds of the same frames on two flavors."""
    x, y = hd(scene, engine, a), hd(scene, engine, b)
    both = [f for f in x if f in y]
    return (mean(x[f] for f in both), mean(y[f] for f in both)) if both else None


# ---- matrix


def matrix():
    out = []
    block = {(b["scene"], b["engine"], b["flavor"], b["plan"]): b for b in BLOCKS if b["plan"] in ("matrix", "cpu")}
    first = {(r["plan"], r["scene"], r["engine"], r["flavor"], r["tag"]): float(r["s"]) for r in FRAMES if r["first"] == "1"}
    for (plan, scene, engine, flavor, tag), frames in STEADY.items():
        if plan not in ("matrix", "cpu"):
            continue
        s, b = list(frames.values()), block[scene, engine, flavor, plan]
        out.append(dict(scene=scene, engine=engine, flavor=flavor, size=tag.replace("hd", "1080p"), n=len(s), median_s=round(median(s), 3), p90_s=round(float(np.quantile(s, 0.9)), 3), first_s=first[plan, scene, engine, flavor, tag],
                        load_s=float(b["load_s"]), usd_1000=round(mean(s) * PRICES[flavor] / 3.6, 3), sync_s=round(median(SYNC.get((plan, scene, engine, flavor, tag), [0])), 2),
                        vram_mb=b["vram_mb"], ram_mb=b["ram_mb"], gpu_util=b["gpu_util"], cpu_cores=b["cpu_cores"], power_w=b["power_w"], source="measured"))  # fmt: skip
    for b in BLOCKS:
        if b["plan"] in ("matrix", "cpu") and (b["killed"] == "1" or b["exit"].strip("0|")):
            out.append(dict(scene=b["scene"], engine=b["engine"], flavor=b["flavor"], failed=f"killed after {b['wall_s']} s" if b["killed"] == "1" else f"exit {b['exit']}"))
    return out


# ---- seconds on one GPU from seconds on another


def predict(scene, engine, source, target, seconds, p, cpu):
    """planner.scaled_seconds with the measured sync time and the parameters `p` = {flavor: (overhead, gpu)}."""
    sync = median(SYNC["matrix", scene, engine, source, "hd"]) if scene == "forest_or_city" and engine == "cycles" else 0
    entry = lambda f: {"overhead": {engine: p[f][0]}, "gpu": {engine: p[f][1]}, "cpu": cpu[f]}
    return scaled_seconds(seconds, engine, 2.0736, sync / seconds, entry(source), entry(target))


def fit(engine, scenes, cpu):
    n = len(FLAVORS)
    free = lambda x: {f: (float(np.exp(x[i])), 1.0 if f == REF else float(np.exp(x[n + i]))) for i, f in enumerate(FLAVORS)}

    def miss(x):
        p, out = free(x), []
        for scene in scenes:
            for a in FLAVORS:
                for b in FLAVORS:
                    if a != b and (m := pair(scene, engine, a, b)):
                        out.append(np.log(predict(scene, engine, a, b, m[0], p, cpu) / m[1]))
        return np.r_[out, 0.1 * (x[:n] - np.log(0.3))]

    return free(least_squares(miss, np.r_[np.full(n, np.log(0.3)), np.zeros(n)]).x)


def speeds(engine, scenes):
    return {f: geometric_mean(m[0] / m[1] for s in scenes if (m := pair(s, engine, REF, f))) for f in FLAVORS}


def transfer():
    """Fit, and cross-validate: how wrong is the prediction for a scene that the fit has not seen?"""
    sync = {f: median(SYNC["matrix", "forest_or_city", "cycles", f, "hd"]) for f in [*FLAVORS, "t4-medium"]}
    cpu = {f: sync[REF] / s for f, s in sync.items()}
    result = {"cpu": cpu}
    for engine in ("cycles", "eevee"):
        scenes = [s for s in SCENES if hd(s, engine, REF)]
        errors, naive = defaultdict(list), defaultdict(list)
        for scene in scenes:
            others = [s for s in scenes if s != scene]
            p, one = fit(engine, others, cpu), speeds(engine, others)
            for a in FLAVORS:
                for b in FLAVORS:
                    if a != b and (m := pair(scene, engine, a, b)):
                        errors[b].append(float(np.log(predict(scene, engine, a, b, m[0], p, cpu) / m[1])))
                        naive[b].append(float(np.log(m[0] * one[a] / one[b] / m[1])))
        rms = lambda v: round(float(np.sqrt(np.mean(np.square(v)))), 3)
        result[engine] = dict(split=fit(engine, scenes, cpu), speed=speeds(engine, scenes), cv_error={f: rms(v) for f, v in errors.items()}, cv_error_all=rms(sum(errors.values(), [])),
                              cv_error_one_speed=rms(sum(naive.values(), [])), cv_worst=round(max(map(abs, sum(errors.values(), []))), 2), cv_worst_one_speed=round(max(map(abs, sum(naive.values(), []))), 2))  # fmt: skip
    return result


def write_planner_data(model):
    data = json.loads(PLANNER.read_text())
    gpu = {e: {f: list(v) for f, v in model[e]["split"].items()} for e in ("cycles", "eevee")}
    typical = {e: dict(model[e]["speed"]) for e in gpu}
    cpu = dict(model["cpu"])
    for e in gpu:  # the same card with more CPU
        gpu[e]["t4-medium"], typical[e]["t4-medium"] = gpu[e]["t4-small"], typical[e]["t4-small"]
    # No RT cores: from one scene per engine here, and one in runtime/README.md
    for f, c, e, t in (("a100-large", 0.85, 0.7, (0.84, 0.75)), ("h200", 1.3, 0.25, (1.24, 0.3))):
        gpu["cycles"][f], gpu["eevee"][f], cpu[f] = [0.35, c], [0.4, e], 1.0
        typical["cycles"][f], typical["eevee"][f] = t
    for name, entry in data["flavors"].items():
        entry["speed"] = {e: round(typical[e][name], 2) for e in gpu}
        entry["overhead"] = {e: round(gpu[e][name][0], 2) for e in gpu}
        entry["gpu"] = {e: round(gpu[e][name][1], 2) for e in gpu}
        entry["cpu"] = round(cpu[name], 2)
        weak = name in ("a100-large", "h200")
        entry["source"] = "two scenes" if weak else "measured"
        entry["spread"] = 0.4 if weak else max(model[e]["cv_error"].get(name, model[e]["cv_error"]["t4-small"]) for e in gpu)
        entry["spread"] = round(entry["spread"], 2)
    head = {k: v for k, v in data.items() if k not in ("flavors", "seconds", "quick")}
    lines = json.dumps(head, indent=2)[:-2] + ',\n  "flavors": {\n'
    lines += ",\n".join(f'    "{k}": {json.dumps(v)}' for k, v in data["flavors"].items()) + "\n  },\n"
    lines += '  "seconds": {\n' + ",\n".join(f'    "{k}": {json.dumps(v)}' for k, v in data["seconds"].items()) + "\n  },\n"
    lines += f'  "quick": {json.dumps(data["quick"], indent=2)}'.replace("\n", "\n  ") + "\n}\n"
    PLANNER.write_text(lines)


# ---- scaling laws


def line(x, y):
    """Least squares y = a + b x: a, b, standard error of b, worst relative miss."""
    A = np.c_[np.ones(len(x)), x]
    c, *_ = np.linalg.lstsq(A, y, rcond=None)
    left = y - A @ c
    se = float(np.sqrt((left @ left) / max(1, len(x) - 2) / np.sum((x - np.mean(x)) ** 2)))
    return float(c[0]), float(c[1]), se


def laws():
    out = []
    for flavor in ("rtx-pro-6000", "l4x1"):
        for engine in ("cycles", "eevee"):
            for scene in SCENES:
                at = lambda tag: STEADY.get(("scaling", scene, engine, flavor, tag))
                if not at("res-1080p"):
                    continue
                t = {k: mean(at(f"res-{k}").values()) for k in MP if at(f"res-{k}")}
                small = [k for k in t if k != "4k"]  # the default tiles make 4K slower, see `tiles2`
                x, y = np.array([MP[k] for k in small]), np.array([t[k] for k in small])
                _, power, se = line(np.log(x), np.log(y))
                base = t["1080p"]
                row = dict(scene=scene, engine=engine, flavor=flavor, seconds={k: round(v, 2) for k, v in t.items()}, vertical=round(mean(at("res-vertical").values()) / base, 2), size_exponent=round(power, 2), size_exponent_se=round(se, 2),
                           fixed_share=round(max(0.0, 1 - (1 - t["360p"] / base) / (1 - MP["360p"] / MP["1080p"])), 2))  # fmt: skip
                spp = {int(tag[4:]): mean(v.values()) / base for (p, s, e, f, tag), v in STEADY.items() if (p, s, e, f) == ("scaling", scene, engine, flavor) and tag.startswith("spp-")}
                spp[int(next(r["samples"] for r in FRAMES if (r["plan"], r["scene"], r["engine"], r["flavor"], r["tag"]) == ("scaling", scene, engine, flavor, "res-1080p")))] = 1.0
                spp = dict(sorted(spp.items()))
                _, power, se = line(np.log(list(spp)), np.log(list(spp.values())))
                row |= dict(samples={k: round(v, 2) for k, v in spp.items()}, samples_exponent=round(power, 2), samples_exponent_se=round(se, 2))
                thr = {tag[4:]: round(mean(v.values()) / base, 2) for (p, s, e, f, tag), v in STEADY.items() if (p, s, e, f) == ("scaling", scene, engine, flavor) and tag.startswith("thr-")}
                if thr:
                    row["threshold"] = {**thr, "0.02": 1.0}
                out.append(row)
    return out


# ---- k sampled frames against the whole shot


def sampling():
    shots = {}
    for (plan, scene, engine, flavor, tag), frames in STEADY.items():
        if plan in ("shots", "sweep") and len(frames) == 120:
            shots[f"{scene}-{engine}" + ("-sweep" if plan == "sweep" else "")] = frames
    rng, out = random.Random(0), {}
    describe = {n: dict(mean=round(mean(f.values()), 2), min=min(f.values()), max=max(f.values()), cv=round(float(np.std(list(f.values()))) / mean(f.values()), 3)) for n, f in shots.items()}
    for k in (1, 2, 3, 4, 5, 6, 8, 10, 15, 20):
        row = {}
        for group in ("plain", "sweep"):
            even, rand, inside = [], [], []
            for name, frames in shots.items():
                if ("sweep" in name) != (group == "sweep"):
                    continue
                for _ in range(400):
                    n = rng.randint(max(40, k + 1), 120)  # a random part of the shot stands for a shot
                    a = rng.randint(1, 121 - n)
                    truth = mean(frames[f] for f in range(a, a + n))
                    guess, error = frame_curve({f: frames[f] for f in sample_frames(a, a + n - 1, k)}, a, a + n - 1)
                    even.append(abs(guess / truth - 1))
                    inside.append(abs(guess / truth - 1) <= 1.2816 * error)
                    rand.append(abs(mean(frames[rng.randint(a, a + n - 1)] for _ in range(k)) / truth - 1))
            q = lambda v, p: round(float(np.quantile(v, p)), 4)
            row[group] = dict(even_p50=q(even, 0.5), even_p90=q(even, 0.9), even_max=q(even, 1), random_p50=q(rand, 0.5), random_p90=q(rand, 0.9), within_80pct_interval=round(mean(inside), 2))
        out[k] = row
    return dict(shots=describe, error_by_k=out, method="400 random parts (40 to 120 frames) of each measured shot; even = first, last and evenly spaced frames, linear interpolation (planner.frame_curve)")


# ---- several processes, several GPUs


def throughput(rows):
    """Frames per second while all the processes work."""
    per = defaultdict(list)
    for r in rows:
        per[r["proc"]].append((float(r["t"]), float(r["t"]) + float(r["s"])))
    a, b = max(x[0][0] for x in per.values()), min(x[-1][1] for x in per.values())
    return sum(max(0, min(e, b) - max(s, a)) / (e - s) for x in per.values() for s, e in x) / (b - a)


def processes():
    out = []
    for plan in ("processes", "multigpu"):
        groups = defaultdict(list)
        for r in FRAMES:
            if r["plan"] == plan and r["first"] == "0":
                groups[r["flavor"], r["block"]].append(r)
        blocks = {(b["flavor"], b["block"]): b for b in BLOCKS if b["plan"] == plan}
        base = {}
        for (flavor, name), rows in groups.items():
            if (flavor, name) not in blocks:  # its job reached its timeout
                continue
            b, fps = blocks[flavor, name], throughput(rows)
            scene, engine, kind = rows[0]["scene"], rows[0]["engine"], name.rsplit("-", 1)[1]
            base.setdefault((flavor, scene, engine), fps)
            row = dict(kind=plan, flavor=flavor, scene=scene, engine=engine, setup=kind, frames_per_s=round(fps, 3), usd_1000=round(1000 / fps * PRICES[flavor] / 3600, 3), gpu_util=b["gpu_util"], cpu_cores=b["cpu_cores"], ram_mb=b["ram_mb"], vram_mb=b["vram_mb"])
            if plan == "processes":
                row["gain"] = round(fps / base[flavor, scene, engine], 2)
            out.append(row)
    return out


def decisions():
    """What the planner chooses for a 120-frame shot (5 s) of each scene, with the seconds per frame measured on every GPU."""
    from hf_blender.hardware import Flavor
    from hf_blender.planner import DEFAULT_TIME_VALUE, ShotWork, evaluate

    known = json.loads(PLANNER.read_text())["flavors"]
    flavors = [Flavor(f, PRICES[f] / 60, f, 96, "", known[f]["speed"], "measured", known[f]["spread"], known[f]["supply"], {k: known[f][k] for k in ("overhead", "gpu", "cpu")}) for f in FLAVORS]
    out = []
    for engine in ("eevee", "cycles"):
        for scene in SCENES:
            seconds = {f: mean(hd(scene, engine, f).values()) for f in FLAVORS if hd(scene, engine, f)}
            if not seconds:
                continue
            for frames in (120, 1000):
                work = [ShotWork(scene, frames, engine, 2.0736, seconds, 2.5, 2.0, 0.02)]
                options = [evaluate(work, [(f, n)]) for f in flavors if f.name in seconds for n in (1, 2, 3, 4, 5, 6, 8, 10, 14, 20, 30, 40) if n <= f.supply]
                show = lambda o: dict(fleet=o.text, seconds=round(o.time_p50), usd=o.cost_p50)
                best = min(o.time_p50 for o in options)
                out.append(dict(scene=scene, engine=engine, frames=frames, cheapest=show(min(options, key=lambda o: (o.cost_p50, o.time_p50))), balanced=show(min(options, key=lambda o: o.cost_p50 + DEFAULT_TIME_VALUE * o.time_p50 / 60)),
                                fastest=show(min((o for o in options if o.time_p50 <= 1.1 * best), key=lambda o: o.cost_p50))))  # fmt: skip
    return out


def queue():
    out = {}
    for f in PRICES:
        jobs = [j for j in JOBS if j["flavor"] == f and j["queue_s"]]
        if jobs:
            spans = [(float(j["created"]) + float(j["queue_s"]), float(j["run_s"])) for j in jobs]
            q = [float(j["queue_s"]) for j in jobs]
            out[f] = dict(jobs=len(jobs), queue_p50=round(median(q)), queue_max=round(max(q)), most_at_once=max(sum(a <= t < a + d for a, d in spans) for t, _ in spans))
    return out


def main():
    model = transfer()
    summary = dict(date="2026-12-23", blender="5.2.6 LTS", settings="1920x1080, Cycles OptiX, scene's own samples, noise threshold 0.02, OIDN on the GPU, persistent data; EEVEE 64 samples with raytracing", prices_usd_per_hour=PRICES,
                   matrix=matrix(), transfer=model, laws=laws(), sampling=sampling(), processes=processes(), queue=queue(), dollars=round(sum(float(j["usd"]) for j in JOBS), 2))  # fmt: skip
    write_planner_data(model)
    summary["decisions"] = decisions()
    (DATA / "hardware_summary.json").write_text(json.dumps(summary, indent=1))
    return summary


if __name__ == "__main__":
    main()
