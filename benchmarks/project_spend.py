"""What this project cost on Hugging Face Jobs, read back from the Jobs API and the billing records.

Only jobs with the label `hf-blender` are counted: nothing about the other jobs of the account is written or printed.
Needs a token that can read the jobs and the billing of the account that ran them. Starts no job.

    PYTHONPATH=src uv run --no-project --with huggingface_hub python benchmarks/project_spend.py
"""

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from huggingface_hub import HfApi

from hf_blender import jobs

DATA = Path(__file__).parent / "data"
# files with one line per run, for the bills quoted in the documents
# jobs without the label `agent` are named after their project: the tests by new users, test-*
DETAILS = {
    "spend_social_ad.json": ("social",),
    "spend_loops.json": ("loops",),
    "spend_benchmarks.json": ("platform", "hardware", "optimize", "runtime", "scenes", "audio"),
}


def kind(labels: dict) -> str:
    """`film` for the run `20261224-0150-film-ade3`, `estimate` for `...-estimate-t4-small-76eb`."""
    parts = labels.get("run", "").split("-")
    return parts[2] if len(parts) > 2 and parts[0].isdigit() else ""


def total(rows: list[dict]) -> dict:
    gpu = [r for r in rows if not r["flavor"].startswith("cpu")]
    return {
        "usd": round(sum(r["usd"] for r in rows), 3),
        "jobs": len(rows),
        "gpu_jobs": len(gpu),
        "billed_gpu_hours": round(sum(r["minutes"] for r in gpu) / 60, 2),
    }


def grouped(rows: list[dict], key) -> dict:
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    return dict(sorted(((k, total(v)) for k, v in groups.items()), key=lambda kv: -kv[1]["usd"]))


def main() -> None:
    api = HfApi()
    prices, bills = jobs.prices(api), jobs.billed(api)
    rows = []
    for job in api.list_jobs():
        labels = job.labels or {}
        if "hf-blender" not in labels:
            continue
        # A cancelled job has no end time in the Jobs API: only the billing records know its price.
        endless = bool(job.started_at) and not job.finished_at
        usd = bills[job.id] if job.id in bills else 0.0 if endless else jobs.cost(job, prices)
        price = prices.get(str(job.flavor), 0.0)
        rows.append(
            {
                "id": job.id,
                "labels": labels,
                "agent": labels.get("agent") or f"(no agent) {labels.get('project', '?')}",
                "flavor": str(job.flavor),
                "active": jobs.is_active(job),
                "created": job.created_at,
                "minutes": usd / price if price else 0.0,
                "billed": job.id in bills,
                "usd": usd,
                "computed": None if endless else jobs.cost(job, prices),
                "unknown": endless and job.id not in bills,
            }
        )
    from_bills = [r for r in rows if r["billed"]]
    both = [r for r in from_bills if r["computed"] is not None]
    about = {
        "about": "Dollars of the jobs labelled hf-blender: billing records, or start and end times and the billing rule for jobs that the records lack",
        "read_at": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "script": "benchmarks/project_spend.py",
    }
    result = {
        **about,
        "period": [min(r["created"] for r in rows).isoformat(), max(r["created"] for r in rows).isoformat()],
        "total": total(rows),
        "jobs_in_billing_records": len(from_bills),
        "jobs_priced_from_their_times": sum(not r["billed"] and not r["unknown"] for r in rows),
        "jobs_without_a_known_price": sum(r["unknown"] for r in rows),
        "check": {
            "about": "jobs with a bill and an end time: billed dollars, and what the billing rule gives",
            "jobs": len(both),
            "billed": round(sum(r["usd"] for r in both), 3),
            "computed": round(sum(r["computed"] for r in both), 3),
        },
        "still_running": sum(r["active"] for r in rows),
        "by_agent": grouped(rows, lambda r: r["agent"]),
        "by_flavor": grouped(rows, lambda r: r["flavor"]),
        "by_agent_and_flavor": {
            agent: grouped([r for r in rows if r["agent"] == agent], lambda r: r["flavor"])
            for agent in sorted({r["agent"] for r in rows})
        },
    }
    write("project_spend.json", result)
    for name, agents in DETAILS.items():
        some = [r for r in rows if r["agent"] in agents]
        data = {**about, "agents": agents, "total": total(some), "by_agent": grouped(some, lambda r: r["agent"])}
        if len(agents) == 1:
            data["by_kind"] = grouped(some, lambda r: kind(r["labels"]) or r["labels"].get("role", "other"))
            data["runs"] = grouped(some, lambda r: r["labels"].get("run") or r["labels"].get("role") or r["id"])
        write(name, data)


def write(name: str, data: dict) -> None:
    (DATA / name).write_text(json.dumps(data, indent=1) + "\n")
    print(name, json.dumps(data["total"]))


if __name__ == "__main__":
    main()
