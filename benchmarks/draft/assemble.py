"""Starts assemble_cell.py on each CPU flavor. `python3 assemble.py`; lines go to ../data/draft_assembly.json."""

import json
import subprocess
import sys
import time
from pathlib import Path

from huggingface_hub import HfApi, Volume

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "hardware"))
import launch  # noqa: E402

LABELS = {"hf-blender": "1", "group": "draft-benchmark", "agent": "bench", "plan": "assemble"}
CASES = [(30, "480p", 24, 1), (90, "480p", 24, 1), (90, "480p", 24, 2), (30, "360p", 24, 1)]


def main(flavors, only=None):
    api = HfApi()
    subprocess.run(["hf", "buckets", "sync", str(HERE.parents[1] / "src"), "hf://buckets/Wauplin/blender-projects/_bench/draft/code/src", "--exclude", "*.pyc"], check=True, capture_output=True)
    api.batch_bucket_files("Wauplin/blender-projects", add=[(str(HERE / "assemble_cell.py"), "_bench/draft/code/assemble_cell.py")])
    volumes = [Volume(type="bucket", source="Wauplin/blender-projects", path="_bench/draft", mount_path="/keep")]
    jobs = {}
    for flavor in flavors:
        for case in CASES[:1] if only else CASES:
            job = api.run_job(image=launch.IMAGE, command=["python3", "/keep/code/assemble_cell.py", *map(str, case)], flavor=flavor, timeout="12m", labels=LABELS, volumes=volumes)
            jobs[job.id] = (flavor, case)
    path = HERE.parent / "data/draft_assembly.json"
    rows = json.loads(path.read_text()) if path.exists() else []
    while jobs:
        time.sleep(4)
        for info in [i for i in api.list_jobs(labels=LABELS) if i.id in jobs and i.status.stage in launch.ENDED]:
            flavor, case = jobs.pop(info.id)
            lines = list(api.fetch_job_logs(job_id=info.id))
            row = next((json.loads(x[4:]) for x in lines if x.startswith("HFB ")), None)
            info = api.inspect_job(job_id=info.id)
            print(flavor, case, info.status.stage, row or "\n".join(lines[-12:]), flush=True)
            if row:
                rows.append(row | {"job": info.id, "job_s": round((info.finished_at - info.started_at).total_seconds(), 1)})
    path.write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")


main([a for a in sys.argv[1:] if a != "one"], "one" in sys.argv)
