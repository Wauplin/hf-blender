"""How long each GPU type stays in the queue: from every hf-blender job of the account (they are kept for some days).

    python3 benchmarks/queue_times.py     # writes benchmarks/data/queue_times.json, to copy in hardware.json ("queue")
"""

import json
from collections import defaultdict
from pathlib import Path

from huggingface_hub import HfApi


def quantile(values: list[float], q: float) -> float:
    return round(sorted(values)[min(len(values) - 1, int(q * len(values)))], 1)


waits, never = defaultdict(list), defaultdict(int)
jobs = list(HfApi().list_jobs(labels={"hf-blender": "1"}))
for job in jobs:
    if job.started_at:
        waits[str(job.flavor)].append((job.started_at - job.created_at).total_seconds())
    elif job.finished_at and (job.finished_at - job.created_at).total_seconds() > 30:
        never[str(job.flavor)] += 1  # gave up, or cancelled after a while in the queue
days = sorted(job.created_at for job in jobs)
result = {
    "about": "Seconds between the creation and the start of a job. `never`: ended after 30 s or more in the queue.",
    "from": f"{days[0]:%Y-%m-%d %H:%M} UTC",
    "to": f"{days[-1]:%Y-%m-%d %H:%M} UTC",
    "flavors": {
        flavor: {
            "jobs": len(values),
            "p50": quantile(values, 0.5),
            "p90": quantile(values, 0.9),
            "longest": round(max(values), 1),
            "never": never[flavor],
        }
        for flavor, values in sorted(waits.items())
    },
}
path = Path(__file__).parent / "data" / "queue_times.json"
path.write_text(json.dumps(result, indent=1) + "\n")
print(path.read_text())
