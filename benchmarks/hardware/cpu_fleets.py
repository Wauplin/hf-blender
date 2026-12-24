"""The same 10 s shots (240 frames, 1080p unless the name says 720p, preset `social`) on CPU fleets and on GPU fleets, with `hf blender render`: real time and bill.

    python3 cpu_fleets.py run <name>...     names of RUNS; each has its own project bench-cpu-<name>, so no frame is shared
    python3 cpu_fleets.py collect           -> ../data/cpu_fleets.json
"""

import json
import os
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

HERE = Path(__file__).parent
OUT = HERE.parent / "data" / "cpu_fleets.json"
LABELS = {"HF_BLENDER_LABELS": "agent=cpu"}
SCENES = {"light": "motion_graphics", "medium": "product", "forest": "forest_or_city"}
RUNS = {  # name: (scene, fleet, Blenders per machine). GPU fleets: what `estimate` calls balanced, and the cheapest one
    "light-gpu-balanced": ("light", "rtx-pro-6000:1", 4),
    "light-gpu-cheapest": ("light", "t4-small:1", 2),
    "medium-gpu-balanced": ("medium", "rtx-pro-6000:2", 1),
    "medium-gpu-cheapest": ("medium", "l4x1:1", 1),
    "light-upgrade-99": ("light", "cpu-upgrade:99", 1),
    "light-basic-99": ("light", "cpu-basic:99", 1),
    "light-upgrade-20": ("light", "cpu-upgrade:20", 1),
    "medium-upgrade-99": ("medium", "cpu-upgrade:99", 1),
    "medium-basic-99": ("medium", "cpu-basic:99", 1),
    "forest-gpu-balanced": ("forest", "rtx-pro-6000:6", 4),
    "forest-720p-gpu-balanced": ("forest", "rtx-pro-6000:4", 4),  # the scene and size where CPUs do best, frame by frame
    "forest-720p-gpu-cheapest": ("forest", "rtx-pro-6000:1", 4),
    "forest-720p-upgrade-99": ("forest", "cpu-upgrade:99", 1),
    "forest-720p-basic-99": ("forest", "cpu-basic:99", 1),
}  # fmt: skip


def size_of(name):
    return "1280x720" if "720p" in name else "1920x1080"


def run(name):
    kind, fleet, procs = RUNS[name]
    params = json.dumps({"scene": SCENES[kind], "quality": "social"})
    command = ["hf-blender", "render", "preset.py", "--assets", f"{SCENES[kind]}.py", "_common.py", "--params", params, "--frames", "1-240", "--size", size_of(name),
               "--project", f"bench-cpu-{name}", "--flavor", fleet, "--procs", str(procs), "--timeout", "90m", "--max-usd", "2.5", "--name", "fleet"]  # fmt: skip
    done = subprocess.run(command, capture_output=True, text=True, cwd=HERE.parent / "scenes", env={**os.environ, **LABELS})
    print(name, done.returncode, done.stdout[-700:], done.stderr[-500:], sep="\n", flush=True)


def collect():
    from hf_blender import jobs
    from hf_blender.store import Store

    s, rows = Store(), []
    billed, listed = jobs.billed(s.api), jobs.list_jobs(s.api, agent="cpu")
    for name, (kind, fleet, procs) in RUNS.items():
        for run_id in s.runs(f"bench-cpu-{name}"):
            meta, state = (s.run_file(f"bench-cpu-{name}", run_id, f) for f in ("run.json", "state.json"))
            if not meta or not meta.get("actual"):
                continue
            a, ours = meta["actual"], [j for j in listed if (j.labels or {}).get("run") == run_id]
            workers = [j for j in ours if j.labels["role"] in ("worker", "solo")]
            waits = sorted((j.started_at - j.created_at).total_seconds() for j in workers if j.started_at)
            rows.append(dict(name=name, scene=SCENES[kind], size=size_of(name), run=run_id, fleet=fleet, procs=procs, status=a["status"], frames=a["frames_rendered"], time_s=a["time_s"], first_frame_s=a["first_frame_s"],
                             last_frame_s=a["last_frame_s"], cost_usd=a["cost_usd"], hub_usd=round(sum(billed.get(j.id, 0) for j in ours), 4) if all(j.id in billed for j in ours) else None, jobs_started=len(waits),
                             queue_s={"median": round(median(waits), 1), "max": round(waits[-1], 1)} if waits else None, worker_frames=dict(Counter(w.get("frames") for w in state["workers"])),
                             load_s=round(median([w["load_seconds"] for w in state["workers"] if w.get("load_seconds")] or [0]), 1)))  # fmt: skip
            r = rows[-1]  # hub_usd: the bill; cost_usd: what `render` said, which can be one clock minute off
            print(f"{name:26}{r['status']:8}{r['time_s']:>8}s ${r['cost_usd']:<8} hub ${str(r['hub_usd']):<8} started {r['jobs_started']} queue {r['queue_s']} first {r['first_frame_s']} last {r['last_frame_s']}")
    OUT.write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(run, sys.argv[2:]))
    else:
        collect()
