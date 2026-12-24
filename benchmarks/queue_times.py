"""How many GPUs of a type start at once, and how long the others wait: from every hf-blender job of the account.

    python3 benchmarks/queue_times.py     # writes benchmarks/data/queue_times.json, to copy in hardware.json

What we see: the first jobs of a run start within seconds, on machines that are idle, and the others wait for minutes. So
each run tells how many machines were idle, exactly or at least (when all its jobs started). A lognormal law is fitted
on these numbers, with a weak prior, by maximum likelihood.
"""

import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import NormalDist

from huggingface_hub import HfApi

QUICK = 25  # seconds
MEDIANS = (0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 60)
SPREADS = (0.5, 0.7, 0.9, 1.1, 1.3, 1.6, 2.0)
cumulative = NormalDist().cdf


def at_least(count: int, median: float, spread: float) -> float:
    return 1 - cumulative(math.log(count / median) / spread) if count else 1.0


def fit(runs: list[tuple[int, int]]) -> tuple[float, float]:
    """(median, spread) of the number of idle machines, from (jobs that started at once, jobs) of each run."""

    def score(law: tuple[float, float]) -> float:
        prior = -0.5 * ((law[1] - 1) / 0.5) ** 2 - 0.5 * (math.log(law[0] / 10) / 1.5) ** 2
        for quick, jobs in runs:
            more = 0.0 if quick == jobs else at_least(quick + 1, *law)
            prior += math.log(max(1e-9, at_least(quick, *law) - more))
        return prior

    return max(((median, spread) for median in MEDIANS for spread in SPREADS), key=score)


def quantile(values: list[float], q: float) -> float | None:
    return round(sorted(values)[min(len(values) - 1, int(q * len(values)))], 1) if values else None


def main() -> None:
    jobs = list(HfApi().list_jobs(labels={"hf-blender": "1"}))
    groups = defaultdict(list)
    for job in jobs:
        if job.labels.get("run") and job.labels.get("role") in ("worker", "solo"):
            groups[job.labels["run"], str(job.flavor)].append(job)
    runs, late, quick = defaultdict(list), defaultdict(list), defaultdict(list)
    for (_, flavor), group in groups.items():
        waits = [(job.started_at - job.created_at).total_seconds() for job in group if job.started_at]
        if waits:  # otherwise the run was probably stopped at once
            runs[flavor].append((sum(wait <= QUICK for wait in waits), len(group)))
            quick[flavor] += [wait for wait in waits if wait <= QUICK]
            late[flavor] += [wait for wait in waits if wait > QUICK]
    days = sorted(job.created_at for job in jobs)
    result = {
        "about": "supply: median and spread (lognormal sigma) of the number of jobs of a run that start at once. "
        "queue: seconds that the others waited, among those that started.",
        "from": f"{days[0]:%Y-%m-%d %H:%M} UTC",
        "to": f"{days[-1]:%Y-%m-%d %H:%M} UTC",
        "flavors": {},
    }
    for flavor, group in sorted(runs.items()):
        median, spread = fit(group)
        result["flavors"][flavor] = {
            "runs": len(group),
            "jobs": sum(count for _, count in group),
            "supply": {"p50": median, "spread": spread},
            "quick": {"p50": quantile(quick[flavor], 0.5), "p90": quantile(quick[flavor], 0.9)},
            "queue": {
                "p50": quantile(late[flavor], 0.5),
                "p90": quantile(late[flavor], 0.9),
                "jobs": len(late[flavor]),
            },
        }
    path = Path(__file__).parent / "data" / "queue_times.json"
    path.write_text(json.dumps(result, indent=1) + "\n")
    print(path.read_text())


if __name__ == "__main__":
    main()
