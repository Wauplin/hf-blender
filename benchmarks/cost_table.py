"""What will it cost? Price and time of a finished video by kind of picture, size and length. No network, no job.

    PYTHONPATH=src python3 benchmarks/cost_table.py            # print the tables and the check against real runs
    PYTHONPATH=src python3 benchmarks/cost_table.py --write    # also update them in README.md, docs/costs.md and data/cost_table.json

Measured: seconds per frame on five GPUs at every size (motion graphics, product, interior: data/lowres_sizes.json), at 1080p on
one or two GPUs (social ad, fog). Extrapolated: the other sizes of these two (planner.resize_times) and their other GPUs
(planner.scaled_seconds), and for all the fleet, time and price (planner.make_plan, the code behind `hf blender estimate`, with its
default balance). `check()` predicts finished runs in the same way, without what their own probe measured.
"""

import json
import re
import sys
from pathlib import Path
from statistics import mean

from hf_blender import hardware
from hf_blender.film.shots import ENCODE_CPU, LAST_SECONDS, LOOK_CPU
from hf_blender.planner import ShotWork, duration, evaluate, make_plan, resize_times
from hf_blender.spec import Finish

ROOT = Path(__file__).parent.parent
DATA = ROOT / "benchmarks/data"
KNOWN = hardware.data()
FPS = 30
LENGTHS = (10, 30, 60)
SIZES = {"720p": 1280 * 720 / 1e6, "1080p": 1920 * 1080 / 1e6, "4K": 3840 * 2160 / 1e6}
GPUS = ("t4-small", "l4x1", "a10g-small", "l40sx1", "rtx-pro-6000")  # those worth planning, see docs/hardware.md


def read(name: str):
    return json.loads((DATA / name).read_text())


LOWRES = {(r["scene"], r["engine"], r["preset"], r["flavor"]): r["seconds"] for r in read("lowres_sizes.json")["seconds"]}
SUMMARY, SWEEP, RUNS = read("hardware_summary.json"), read("optimize_sweep.json"), read("estimates.json")
MATRIX = {(m["scene"], m["engine"], m["flavor"]): m for m in SUMMARY["matrix"] if m.get("size") == "1080p"}
FIXED = {(law["scene"], law["engine"], law["flavor"]): law["fixed_share"] for law in SUMMARY["laws"]}


def bench(scene: str, engine: str, preset: str | None = None) -> ShotWork:
    """A benchmark scene at 1080p: with one of our quality presets, or with its own settings (on more GPUs)."""
    rows = {f: MATRIX[scene, engine, f] for f in GPUS if (scene, engine, f) in MATRIX}
    seconds = {f: row["median_s"] for f, row in rows.items()}
    if preset:
        seconds = {"rtx-pro-6000": SWEEP[scene][f"kit_{preset}"]["s_per_frame"]}
        if f"{scene}_l4x1" in SWEEP:
            seconds["l4x1"] = SWEEP[f"{scene}_l4x1"][f"kit_{preset}"]["s_per_frame"]
    row = rows["l4x1"]
    trials = {}
    for t in SUMMARY["processes"]:
        if (t["kind"], t["scene"], t["engine"]) == ("processes", scene, engine) and t["gain"] > trials.get(t["flavor"], (1, 1.0))[1]:
            trials[t["flavor"]] = (int(t["setup"][1:]), t["gain"])
    return ShotWork(
        scene, 0, engine, SIZES["1080p"], seconds, load=row["load_s"], first=max(0, row["first_s"] - row["median_s"]), error=0.05,
        vram_gb=float(row["vram_mb"]) / 1024, ram_gb=float(row["ram_mb"]) / 1024, cpu_seconds=float(row["cpu_cores"]) * row["median_s"],
        fixed=FIXED.get((scene, engine, "l4x1"), FIXED[scene, engine, "rtx-pro-6000"]),
        trials={} if preset else trials,
    )  # fmt: skip


def social_ad() -> list[ShotWork]:
    """The 10 vertical shots of examples/films/social-ad in EEVEE, as its estimate measured them on a T4."""
    [case] = [case for case in RUNS["cases"] if case["name"] == "social-ad film"]
    shots = [{**shot, "trials": {}} for shot in case["work"] if not shot["name"].endswith("16x9")]
    return [ShotWork(**shot) for shot in shots]


# What was measured at every size, and at which preset
PRESETS = {"Motion graphics": "standard", "Product shot": "standard", "Photoreal interior": "standard"}
# (what, how it is rendered, measured shots)
CASES = [
    ("Motion graphics", "flat shapes, EEVEE", [bench("motion_graphics", "eevee")]),
    ("Social ad", "[SOLZU](examples/films/social-ad), 10 shots, EEVEE", social_ad()),
    ("Product shot", "Cycles, `standard`", [bench("product", "cycles", "standard")]),
    ("Photoreal interior", "Cycles, `standard`", [bench("interior", "cycles", "standard")]),
    ("Fog, moving lights", "Cycles, `high`", [bench("volumetrics", "cycles", "high")]),
]


def flavors() -> list[hardware.Flavor]:
    found = []
    for name in GPUS:
        entry, machine = KNOWN["flavors"][name], RUNS["flavors"][name]
        split = {key: entry[key] for key in ("overhead", "gpu", "cpu")}
        model = {key: entry[key] for key in ("speed", "source", "spread", "supply", "supply_spread")}
        found.append(hardware.Flavor(name, gpu=name, availability="available", cores=0.87 * machine["cpus"], split=split, **machine, **model))
    return found


def resize(shot: ShotWork, megapixels: float, preset: str | None = None) -> ShotWork:
    """The same shot at another size: as measured when `preset` was, else as the planner does it."""
    grown = megapixels / shot.megapixels
    [name] = [name.lower() for name, size in SIZES.items() if abs(size - megapixels) < 0.02] or [""]
    measured = {f: LOWRES[key][name] for f in GPUS if (key := (shot.name, shot.engine, preset, f)) in LOWRES and name in LOWRES[key]}
    if measured:
        return ShotWork(**{**vars(shot), "megapixels": megapixels, "seconds": measured, "trials": shot.trials if grown == 1 else {}, "error": 0.05})
    probe = {"error": shot.error, "half_size_ratio": 0.28 + 0.72 * shot.fixed, "trial": None}
    resized = resize_times({f: {**probe, "mean_seconds": seconds} for f, seconds in shot.seconds.items()}, shot.engine, grown)
    values = {**vars(shot), "megapixels": megapixels, "seconds": {f: times["mean_seconds"] for f, times in resized.items()}}
    return ShotWork(**values | ({} if grown == 1 else {"trials": {}, "error": max(times["error"] for times in resized.values())}))


def post(megapixels: float, frames: int) -> Finish:
    """Transitions, text, grade and one MP4, on the CPU of the coordinator."""
    return Finish(cpu_seconds=(LOOK_CPU + ENCODE_CPU) * megapixels * frames, last_seconds=LAST_SECONDS)


def cell(shots: list[ShotWork], megapixels: float, seconds: int, preset: str | None = None) -> dict:
    frames, known = seconds * FPS, sum(shot.frames for shot in shots)
    work = [resize(shot, megapixels, preset) for shot in shots]
    for shot in work:
        shot.frames = round(frames * shot.frames / known) if known else frames
    machines = [hardware.Coordinator(name, **machine) for name, machine in RUNS["coordinators"].items()]
    choice = make_plan(work, flavors(), finish=post(megapixels, frames), coordinators=machines).choice
    return {"usd": choice.price, "usd_p90": choice.cost_p90, "seconds": choice.time_p50, "seconds_p90": choice.time_p90, "fleet": choice.text}


# ---- check


def frame_seconds_check() -> list[tuple[str, str, str, float, float]]:
    """The rule of `resize` against frames timed at 720p on one GPU: (scene, engine, size, rule, measured)."""
    rows = []
    for law in SUMMARY["laws"]:
        if law["flavor"] != "rtx-pro-6000":
            continue
        shot = ShotWork(law["scene"], 1, law["engine"], SIZES["1080p"], {law["flavor"]: law["seconds"]["1080p"]}, 0, 0, 0, fixed=law["fixed_share"])
        rows.append((law["scene"], law["engine"], "720p", resize(shot, SIZES["720p"]).seconds[law["flavor"]], law["seconds"]["720p"]))
    return rows


# Real runs whose scene is one of the benchmarks, or whose seconds per frame are in its README: predicted from the tables
# of docs/hardware.md, never from the probe of the run.
CHECKS = [
    ("bench-hw-motion-eevee fleet", "motion_graphics, EEVEE", "motion_graphics", "eevee"),
    ("core2-motion-b", "motion_graphics, EEVEE", "motion_graphics", "eevee"),
    ("bench-hw-room fleet", "isometric_room", "isometric_room", "cycles"),
    ("bench-hw-product fleet", "product", "product", "cycles"),
    ("bench-hw-product-c fleet", "product", "product", "cycles"),
    ("bench-hw-forest fleet", "forest_or_city", "forest_or_city", "cycles"),
    ("bench-hw-glass fleet", "glass_caustics", "glass_caustics", "cycles"),
    ("bench-hw-interior fleet", "interior", "interior", "cycles"),
]


def check() -> list[dict]:
    cases, machines, rows = {case["name"]: case for case in RUNS["cases"]}, {f.name: f for f in flavors()}, []
    for name, title, scene, engine in CHECKS:
        case, shot = cases[name], bench(scene, engine)
        shot.frames = sum(work["frames"] for work in case["work"])
        procs = max(case["procs"].values())
        o = evaluate([shot], [(machines[f], count) for f, count in case["fleet"]], procs=procs)
        rows.append({"run": title, "frames": shot.frames, "fleet": o.text, "usd": o.price, "usd_p90": o.cost_p90, "seconds": o.time_p50,
                     "actual_usd": case["cost_usd"], "actual_seconds": case["time_s"]})  # fmt: skip
    path = DATA / "cost_checks.json"  # runs made for this table, at its own settings: see the file
    for run in json.loads(path.read_text())["runs"] if path.exists() else []:
        case = next(shots for what, _, shots in CASES if what == run["case"])
        work = [resize(shot, run["megapixels"], PRESETS.get(run["case"])) for shot in case]
        known = sum(shot.frames for shot in work)
        for shot in work:
            shot.frames = round(run["frames"] * shot.frames / known) if known else run["frames"]
        o = evaluate(work, [(machines[f], count) for f, count in run["fleet"]], procs=run["procs"],
                     finish=post(run["megapixels"], run["frames"]) if run["film"] else None)  # fmt: skip
        rows.append({"run": run["title"], "frames": run["frames"], "fleet": o.text, "usd": o.price, "usd_p90": o.cost_p90,
                     "seconds": o.time_p50, "actual_usd": run["cost_usd"], "actual_seconds": run["time_s"]})  # fmt: skip
    return rows


# ---- text


def usd(value: float) -> str:
    return f"${value:.2f}" if value < 10 else f"${value:.0f}"


def minutes(seconds: float) -> str:
    return f"{max(1, round(seconds / 60))} min" if seconds < 5400 else f"{seconds / 3600:.1f} h"


def price_table(cells: dict, links: str) -> str:
    """The sizes side by side; the lengths under each other."""
    lines = ["| | | " + " | ".join(f"**{size}**" for size in SIZES) + " |", "|---|---|" + "---|" * len(SIZES)]
    for what, how, _ in CASES:
        how = how.replace("](examples/", f"]({links}examples/")
        row = [f"**{what}**<br>{how}", "<br>".join(f"{s} s" for s in LENGTHS)]
        for size in SIZES:
            some = [cells[what][size][str(length)] for length in LENGTHS]
            prices = [f"{usd(c['usd'])} (≤ {usd(c['usd_p90'])}) {minutes(c['seconds'])}" for c in some]
            row.append("<br>".join(line.replace(" ", "&nbsp;") for line in prices))  # narrow screens scroll instead of wrapping
        lines.append("| " + " | ".join(row).replace("10 s<br>30 s<br>60 s", "10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s") + " |")
    return "\n".join(lines)


def fleet_table(cells: dict) -> str:
    lines = ["| 30 s of video | " + " | ".join(SIZES) + " |", "|---|" + "---|" * len(SIZES)]
    lines += [f"| {what} | " + " | ".join(cells[what][size]["30"]["fleet"] for size in SIZES) + " |" for what, _, _ in CASES]
    return "\n".join(lines)


def check_table(rows: list[dict]) -> str:
    lines = ["| Real run | Frames | Fleet | Table method | Actual | Price error | Time error |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        price, time = r["actual_usd"] / r["usd"] - 1, r["actual_seconds"] / r["seconds"] - 1
        lines.append(
            f"| {r['run']} | {r['frames']} | {r['fleet']} | {duration(r['seconds'])}, ${r['usd']:.2f} (≤ ${r['usd_p90']:.2f}) | "
            f"{duration(r['actual_seconds'])}, ${r['actual_usd']:.2f} | {price:+.0%} | {time:+.0%} |"
        )
    return "\n".join(lines)


def put(path: Path, name: str, text: str) -> None:
    """Replace what is between `<!-- name -->` and `<!-- /name -->`."""
    old = path.read_text()
    new, count = re.subn(rf"(<!-- {name} -->\n).*?(<!-- /{name} -->)", lambda m: m[1] + text + "\n" + m[2], old, flags=re.S)
    assert count == 1, f"{path}: no {name}"
    path.write_text(new)


def main(write: bool) -> None:
    cells = {what: {size: {str(s): cell(shots, mp, s, PRESETS.get(what)) for s in LENGTHS} for size, mp in SIZES.items()} for what, _, shots in CASES}
    rows, sizes = check(), frame_seconds_check()
    print(price_table(cells, ""), fleet_table(cells), check_table(rows), sep="\n\n")
    print("\n720p rule against measured frames:", ", ".join(f"{s} {e} {rule / real - 1:+.0%}" for s, e, _, rule, real in sizes))
    print("mean absolute error", f"{mean(abs(rule / real - 1) for *_, rule, real in sizes):.0%}")
    if write:
        text = {"about": "Made by benchmarks/cost_table.py", "fps": FPS, "cells": cells, "checks": rows}
        (DATA / "cost_table.json").write_text(json.dumps(text, indent=1) + "\n")
        put(ROOT / "README.md", "cost-table", price_table(cells, ""))
        put(ROOT / "docs/costs.md", "cost-table", price_table(cells, "../"))
        put(ROOT / "docs/costs.md", "fleet-table", fleet_table(cells))
        put(ROOT / "docs/costs.md", "check-table", check_table(rows))


if __name__ == "__main__":
    main("--write" in sys.argv)
