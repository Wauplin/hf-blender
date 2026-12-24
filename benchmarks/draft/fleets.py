"""The real drafts of fleet.sh: their run.json in the bucket, the time and the dollars billed of each job -> ../data/draft_fleets.json"""

import json
import sys
from pathlib import Path

from huggingface_hub import HfApi

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parents[1] / "src"), str(HERE.parent / "hardware")]
from collect import PRICES  # noqa: E402
from hf_blender.billing import STATUS_LAG_SECONDS, billed_minutes  # noqa: E402

BUCKET = "Wauplin/blender-projects"
api = HfApi()
rows = []
jobs = {}
for job in api.list_jobs(labels={"hf-blender": "1", "agent": "bench"}):
    if job.labels.get("project", "").startswith("draft-bench-"):
        jobs.setdefault(job.labels["run"], []).append(job)
for run, members in sorted(jobs.items()):
    project = members[0].labels["project"]
    target = Path("/tmp/runs") / f"{project}-{run}.json"
    if not target.exists():
        api.download_bucket_files(BUCKET, [(f"{project}/runs/{run}/run.json", target)])
    d = json.loads(target.read_text())
    a = d.get("actual")
    if not a:
        print(project, "no result")
        continue
    usd, starts = 0, []
    for job in members:
        if job.started_at:
            s, e = job.started_at.timestamp(), (job.finished_at or job.started_at).timestamp()
            usd += billed_minutes(s, max(e - STATUS_LAG_SECONDS, s + 1)) * PRICES[job.flavor] / 60
            if job.labels["role"] not in ("coordinator",):
                starts.append(s - d["launched"])
    post = a["result"].get("post", {})
    rows.append(dict(name=project.removeprefix("draft-bench-"), run=run, fleet=d["fleet"], procs=d["procs"], command=d["command"], frames=a["frames_rendered"], video_s=a["result"].get("seconds"),
                     time_s=a["time_s"], submitted_s=round(d["submitted"] - d["launched"], 1), workers_started=len(starts), worker_start_median_s=round(sorted(starts)[len(starts) // 2], 1) if starts else None,
                     worker_start_last_s=round(max(starts), 1) if starts else None, first_frame_s=a["first_frame_s"], last_frame_s=a["last_frame_s"], after_last_s=post.get("seconds_after_last_frame"),
                     usd=round(usd, 4)))  # fmt: skip
    r = rows[-1]
    print(r["name"], r["fleet"], r["procs"], *(f"{k}={r[k]}" for k in ("frames", "time_s", "submitted_s", "workers_started", "worker_start_median_s", "worker_start_last_s", "first_frame_s", "last_frame_s", "after_last_s", "usd")))
(HERE.parent / "data/draft_fleets.json").write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")
