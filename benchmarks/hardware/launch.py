"""Local side: starts measuring jobs in parallel, waits, and keeps every result line (raw/<plan>.jsonl, one line per job).

    python3 launch.py <plan> [--dry]        plans are in plans.py; a job that is already in the raw file is not started again
"""

import base64
import gzip
import io
import json
import os
import re
import sys
import tarfile
import time
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor
from huggingface_hub import HfApi, Volume

import plans

HERE = Path(__file__).parent
RAW = HERE / "raw"
LABELS = {"hf-blender": "1", "agent": os.environ.get("BENCH_AGENT", "hardware")}
IMAGE = "cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1@sha256:80d88e0068f87ed431c2b1bb119cf2c5cd916fdbb923144e88d973a410481433"
ENDED = ("COMPLETED", "ERROR", "CANCELED", "DELETED")
api = HfApi()


def payload():
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t:
        for f in ("cell.py", "job.py"):
            t.add(HERE / f, f)
        t.add(HERE.parents[1] / "src/hf_blender/kit/render.py", "render.py")
    return base64.b64encode(gzip.compress(b.getvalue())).decode()


def start(plan, job):
    command = 'mkdir -p /tmp/hw && cd /tmp/hw && echo $PAYLOAD | base64 -d | tar xz && exec python3 job.py "$BLOCKS"'
    return api.run_job(
        image=IMAGE, command=["bash", "-c", command], flavor=job["flavor"], timeout=job.get("timeout", "15m"),
        scheduling_timeout=job.get("queue", "15m"), env={"PAYLOAD": payload(), "BLOCKS": json.dumps(job["blocks"])},
        labels={**LABELS, "plan": plan, "cell": re.sub("[^a-zA-Z0-9_-]", "-", job["name"])[:90]},
        volumes=[Volume(type="bucket", source="Wauplin/blender-projects", path="_bench/scenes/blend", mount_path="/blend", read_only=True)],
    )  # fmt: skip


def stamp(x):
    return x.timestamp() if x else None


def record(job, info):
    lines = []
    for attempt in range(4):
        try:
            lines = list(api.fetch_job_logs(job_id=info.id))
        except Exception as error:
            print("logs", error)
        if info.status.stage != "COMPLETED" or any('"event": "end"' in x for x in lines):
            break
        time.sleep(5)
    rows = [json.loads(x[4:]) for x in lines if x.startswith("HFB ")]
    out = dict(name=job["name"], flavor=job["flavor"], job=info.id, stage=info.status.stage, message=info.status.message,
               created=stamp(info.created_at), started=stamp(info.started_at), finished=stamp(info.finished_at), blocks=job["blocks"], rows=rows)  # fmt: skip
    if info.status.stage != "COMPLETED" or not rows or "vulkan_config" in "".join(lines):
        out["log"] = [x[:1500] for x in lines if not x.startswith("HFB ")][-30:]
    return out


def main(plan, dry=False):
    RAW.mkdir(exist_ok=True)
    path = RAW / f"{plan}.jsonl"
    done = {json.loads(x)["name"] for x in path.open()} if path.exists() else set()
    todo = [j for j in getattr(plans, plan)() if j["name"] not in done]
    print(f"{plan}: {len(todo)} jobs, {len(done)} already done")
    if dry:
        return [print(j["name"], [b["block"] for b in j["blocks"]]) for j in todo]
    with ThreadPoolExecutor(16) as pool:
        active = {i.id: j for i, j in zip(pool.map(lambda j: start(plan, j), todo), todo)}
    while active:
        time.sleep(5)
        try:
            infos = [i for i in api.list_jobs(labels={**LABELS, "plan": plan}) if i.id in active]
        except Exception as error:
            print("poll", error)
            continue
        for i in infos:
            if i.status.stage in ENDED:
                job = active.pop(i.id)
                rec = record(job, api.inspect_job(job_id=i.id))
                with path.open("a") as f:
                    f.write(json.dumps(rec) + "\n")
                bad = [r["block"] for r in rec["rows"] if r["event"] == "block" and any(r["codes"])]
                wait, ran = (rec["started"] or 0) - rec["created"], (rec["finished"] or 0) - (rec["started"] or 0)
                print(f"{rec['stage']:9} {rec['name']:44} queue {wait:5.0f}s ran {ran:5.0f}s frames {sum(r['event'] == 'frame' for r in rec['rows'])}",
                      f"FAILED {bad}" if bad else "", rec["message"] or "", f"({len(active)} left)", flush=True)  # fmt: skip


if __name__ == "__main__":
    main(sys.argv[1], "--dry" in sys.argv)
