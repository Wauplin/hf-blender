"""Starts the jobs of a plan (plans.py), waits, and keeps every line that they print: raw/<plan>.jsonl, one line per job.

    uv run python benchmarks/images/launch.py quality [--only text] [--dry]

The scripts go to the bucket first, and the pictures stay there: _bench/images/out/<job>/<tag>.png.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from huggingface_hub import HfApi, Volume

import plans

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1] / "src"))
from hf_blender.jobs import IMAGE, cost, prices  # noqa: E402

BUCKET, FOLDER = "Wauplin/blender-projects", "_bench/images"
LABELS = {"hf-blender": "1", "group": "images", "agent": "images"}
api = HfApi()


def send_code():
    files = [(path, f"{FOLDER}/code/{path.name}") for path in HERE.glob("*.py")]
    files += [(path, f"{FOLDER}/code/scenes/{path.name}") for path in (HERE.parent / "scenes").glob("*.py")]
    files += [(HERE.parent / "optimize" / "metrics.py", f"{FOLDER}/code/metrics.py")]
    api.batch_bucket_files(BUCKET, add=files)


def start(plan, name, flavor, timeout, cell):
    if isinstance(cell, list):
        command = cell
    else:
        cell = {"out": f"/bench/out/{name}", **cell}
        script = cell.pop("script", "cell.py")
        command = [
            "blender",
            "-b",
            "--gpu-backend",
            "vulkan",
            "--factory-startup",
            "-noaudio",
            "-P",
            f"/bench/code/{script}",
            "--",
            json.dumps(cell),
        ]
        command = ["bash", "-c", 'exec "$0" -t "$CPU_CORES" "$@"', *command]
    volume = Volume(type="bucket", source=BUCKET, path=FOLDER, mount_path="/bench")
    return api.run_job(image=IMAGE, command=command, flavor=flavor, timeout=timeout, scheduling_timeout="20m",
                       labels={**LABELS, "plan": plan, "cell": name}, volumes=[volume])  # fmt: skip


def record(name, flavor, job, price):
    lines = list(api.fetch_job_logs(job_id=job.id))
    rows = [json.loads(line[4:]) for line in lines if line.startswith("IMG ")]
    row = {"name": name, "flavor": flavor, "job": job.id, "stage": job.status.stage, "usd": round(cost(job, price), 4)}
    row |= {"created": job.created_at.timestamp(), "started": job.started_at and job.started_at.timestamp()}
    row |= {"finished": job.finished_at and job.finished_at.timestamp(), "rows": rows}
    return row if job.status.stage == "COMPLETED" else {**row, "message": job.status.message, "log": lines[-25:]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("plan")
    parser.add_argument("--only", default="")
    parser.add_argument("--dry", action="store_true")
    args = parser.parse_args()
    raw = HERE / "raw" / f"{args.plan}.jsonl"
    raw.parent.mkdir(exist_ok=True)
    done = {json.loads(line)["name"] for line in raw.open()} if raw.exists() else set()
    todo = {name: job for name, job in getattr(plans, args.plan)().items() if name not in done and args.only in name}
    print(f"{args.plan}: {len(todo)} jobs, {len(done)} done before")
    if args.dry:
        return print("\n".join(todo))
    send_code()
    price = prices(api)
    with ThreadPoolExecutor(16) as pool:
        jobs = list(pool.map(lambda item: start(args.plan, item[0], *item[1]), todo.items()))
    active = dict(zip([job.id for job in jobs], todo))
    while active:
        time.sleep(5)
        for name in list(active):
            job = api.inspect_job(job_id=name)
            if job.status.stage in ("COMPLETED", "ERROR", "CANCELED", "DELETED"):
                time.sleep(2)
                title = active.pop(name)
                row = record(title, todo[title][0], job, price)
                with raw.open("a") as file:
                    file.write(json.dumps(row) + "\n")
                print(
                    f"{row['stage']:9} {title:40} {len(row['rows'])} rows ${row['usd']:.3f} ({len(active)} left)",
                    flush=True,
                )


if __name__ == "__main__":
    main()
