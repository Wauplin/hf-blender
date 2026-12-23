"""Real fleets with `hf blender render`, predicted against actual. The scenes must have been probed (`hf blender estimate`) in project
bench-hw-<name>. `python3 fleets.py run <folder of the .blend files>`, then `python3 fleets.py collect`."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"
EEVEE = ["--engine", "eevee", "--samples", "64"]
RUNS = [  # (project, scene, fleet, options)
    ("motion-eevee", "motion_graphics", "t4-small:5", EEVEE),
    ("volumetrics-eevee", "volumetrics", "a10g-small:4", EEVEE),
    ("room", "isometric_room", "rtx-pro-6000:6", []),
    ("product", "product", "l40sx1:3", []),
    ("forest", "forest_or_city", "rtx-pro-6000:8", []),
    ("glass", "glass_caustics", "rtx-pro-6000:5", []),
    ("interior", "interior", "rtx-pro-6000:8", []),
    ("room-b", "isometric_room", "t4-small:14", []),
    ("product-b", "product", "l4x1:4,t4-small:4", []),
    ("product-c", "product", "rtx-pro-6000:1", []),
]


def store():
    from hf_blender.store import Store

    return Store()


def copy_probe(project):
    """bench-hw-room-b starts with the probe of bench-hw-room, and without its frames."""
    s, source = store(), f"bench-hw-{project[:-2]}"
    if s.folders(f"bench-hw-{project}/shots"):
        return
    for folder in s.folders(f"{source}/shots"):
        for name in ("probe.json", "shot.json"):
            s.write_json(f"bench-hw-{project}/shots/{folder}/{name}", s.read_json(f"{source}/shots/{folder}/{name}"))


def run(blends, project, scene, fleet, options):
    if project[-2:] in ("-b", "-c"):
        copy_probe(project)
    command = ["hf-blender", "render", f"{blends}/{scene}.blend", "--project", f"bench-hw-{project}", "--size", "1920x1080", "--flavor", fleet, "--timeout", "25m", "--name", "fleet", "--json", *options]
    done = subprocess.run(command, capture_output=True, text=True, env={**os.environ, "HF_BLENDER_LABELS": "agent=hardware"})
    print(project, done.returncode, done.stderr[-300:], flush=True)


def collect():
    s, rows = store(), []
    for project, scene, _, _ in RUNS:
        for name in s.runs(f"bench-hw-{project}"):
            meta = s.run_file(f"bench-hw-{project}", name, "run.json")
            if not meta or not meta.get("actual") or meta["kind"] == "estimate":
                continue
            state, e, a = s.run_file(f"bench-hw-{project}", name, "state.json"), meta["estimate"], meta["actual"]
            probe = [s.read_json(f"bench-hw-{project}/shots/{f}/probe.json") for f in s.folders(f"bench-hw-{project}/shots")]
            rows.append(dict(project=project, scene=scene, run=name, fleet=" + ".join(f"{n} x {f}" for f, n in meta["fleet"]), probed_on=sorted(probe[0]["flavors"]), frames=a["frames_rendered"], status=a["status"],
                             predicted_s=e["time_p50"], predicted_p90_s=e["time_p90"], actual_s=a["time_s"], predicted_usd=e["cost_p50"], predicted_p90_usd=e["cost_p90"], actual_usd=a["cost_usd"], first_frame_s=a["first_frame_s"], last_frame_s=a["last_frame_s"],
                             workers=[{k: w.get(k) for k in ("flavor", "frames", "load_seconds")} for w in (state or {}).get("workers", [])]))  # fmt: skip
    (DATA / "hardware_fleets.json").write_text(json.dumps(rows, indent=1))
    for r in rows:
        print(f"{r['project']:18} {r['fleet']:28} {r['status']} time {r['predicted_s']:.0f} (p90 {r['predicted_p90_s']:.0f}) -> {r['actual_s']} | $ {r['predicted_usd']} ({r['predicted_p90_usd']}) -> {r['actual_usd']} | first {r['first_frame_s']} last {r['last_frame_s']} w {len(r['workers'])}")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        with ThreadPoolExecutor(len(RUNS)) as pool:
            list(pool.map(lambda r: run(sys.argv[2], *r), RUNS))
    collect()
