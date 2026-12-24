"""Local side: uploads the code once, starts jobs in parallel, waits, prints their `OPT` lines. Labels: hf-blender=1, agent=optimize."""

import hashlib
import json
import os
import pathlib
import sys
import time

from huggingface_hub import HfApi, Volume
from huggingface_hub.utils import disable_progress_bars

HERE = pathlib.Path(__file__).resolve().parent
disable_progress_bars()
api = HfApi()
RUNTIME = "cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1@sha256:80d88e0068f87ed431c2b1bb119cf2c5cd916fdbb923144e88d973a410481433"
AGENT = os.environ.get("BENCH_AGENT", "optimize")
BUCKET, ROOT = "Wauplin/blender-projects", f"_bench/{AGENT}"
DONE = {"COMPLETED", "ERROR", "CANCELED", "DELETED"}


def push_code():
    files = [p for d in ("scenes", "optimize") for p in sorted((HERE.parent / d).glob("*.py"))]
    files.append(HERE.parents[1] / "src/hf_blender/kit/render.py")
    digest = hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()[:10]
    api.batch_bucket_files(BUCKET, add=[(str(p), f"{ROOT}/code/{digest}/{p.parent.name}/{p.name}") for p in files])
    return f"/b/code/{digest}"


def start(name, command, flavor="rtx-pro-6000", timeout="20m", image=RUNTIME, env=None, volumes=()):
    return api.run_job(image=image, command=["bash", "-c", command], flavor=flavor, timeout=timeout, env={"OMP_NUM_THREADS": "8", "PIP_BREAK_SYSTEM_PACKAGES": "1", **(env or {})},
                       labels={"hf-blender": "1", "group": f"bench-{AGENT}", "agent": AGENT, "name": f"opt-{name}"[:90]},
                       volumes=[Volume(type="bucket", source=BUCKET, path=ROOT, mount_path="/b"), *volumes])  # fmt: skip


def sweep(code, name, plan, flavor="rtx-pro-6000", timeout="20m"):
    plan = {"out": f"/b/frames/{plan['scene']}", "log": f"/b/logs/{name}.jsonl", **plan}
    cmd = f"cat > /tmp/plan.json <<'E'\n{json.dumps(plan)}\nE\nblender -b --gpu-backend vulkan --python-exit-code 1 -P {code}/optimize/sweep.py -- /tmp/plan.json 2>&1 | grep -E 'OPT|Error|error|Traceback|  File|INFO' | head -400"
    return start(name, cmd, flavor, timeout)


def wait(jobs, tail=12, prefix="OPT "):
    """jobs: {name: job}. Returns {name: (stage, seconds, lines)}; prints as they end."""
    out, left = {}, dict(jobs)
    while left:
        time.sleep(4)
        for name, job in list(left.items()):
            try:
                i = api.inspect_job(job_id=job.id)
            except Exception:  # noqa: BLE001
                continue
            stage = str(i.status.stage).split(".")[-1]
            if stage not in DONE:
                continue
            logs = [str(x) for x in api.fetch_job_logs(job_id=job.id)]
            lines = [x[len(prefix):] for x in logs if x.startswith(prefix)]
            sec = (i.finished_at - i.started_at).total_seconds() if getattr(i, "finished_at", None) and i.started_at else 0
            print(f"--- {name} {job.id} {stage} {sec:.0f}s", flush=True)
            shown = lines if stage == "COMPLETED" and lines else logs[-tail:]
            print("\n".join(x.rstrip() for x in shown), flush=True)
            out[name] = (stage, sec, lines)
            del left[name]
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["stop"]:
        for j in api.list_jobs(labels={"agent": AGENT}):
            if str(j.status.stage).split(".")[-1] not in DONE:
                api.cancel_job(job_id=j.id)
                print("cancelled", j.id)
