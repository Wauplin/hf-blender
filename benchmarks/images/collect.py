"""Raw rows of the jobs (raw/*.jsonl, not in git) -> benchmarks/data/image_*.json, and the tables of docs/images.md on the screen.

uv run benchmarks/images/collect.py
"""

import json
from collections import defaultdict
from pathlib import Path
from statistics import median

RAW, DATA = Path(__file__).parent / "raw", Path(__file__).parent.parent / "data"
DATE = "2026-12-25"
PRICES = {"cpu-upgrade": 0.03, "cpu-xl": 1.0, "t4-small": 0.4, "l4x1": 0.8, "a10g-small": 1.0, "l40sx1": 1.8, "rtx-pro-6000": 2.75}  # fmt: skip


def raw(name: str) -> list[dict]:
    path = RAW / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def save(name: str, about: str, **data) -> None:
    text = json.dumps({"date": DATE, "about": about, **data}, indent=1)
    (DATA / f"image_{name}.json").write_text(text + "\n")


def pictures(cell: dict) -> dict[tuple[str, str], list[dict]]:
    found = defaultdict(list)
    for row in cell["rows"]:
        if row.get("event") == "picture":
            found[row["scene"], row["tag"]].append(row)
    return found


def seconds_of(rows: list[dict]) -> float:
    """Without the first picture of a scene, which also builds the kernels, when there is another."""
    return round(median([row["seconds"] for row in rows if not row.get("first")] or [rows[0]["seconds"]]), 2)


def quality() -> None:
    judged = {(row["scene"], row["tag"]): row for cell in raw("judge") for row in cell["rows"] if "flip" in row}
    rows = []
    for cell in raw("quality"):
        for (scene, tag), made in pictures(cell).items():
            error = judged.get((scene, tag), {})
            settings = {key: made[0][key] for key in ("samples", "noise", "engine") if key in made[0]}
            errors = {key: error[key] for key in ("flip", "flip99", "psnr") if key in error}
            rows.append({"scene": scene, "tag": tag, **settings, "seconds": seconds_of(made), **errors})
    about = (
        "Error against a picture with 8192 samples of the same scene: the middle 1920x1080 of a 3840x2160 picture, Cycles with "
        "OIDN, rtx-pro-6000. Tags: c0256 = 256 fixed samples, a020 = noise threshold 0.02, e = EEVEE. flip: mean of the FLIP "
        "error map, flip99: its 99th percentile. Seconds are for this quarter of the picture."
    )
    save("quality", about, pictures=rows, jobs=jobs("quality") + jobs("judge"))


def jobs(name: str) -> list[dict]:
    keys = ("name", "flavor", "job", "stage", "usd")
    return [
        {key: cell[key] for key in keys} | {"queue_s": round(cell["started"] - cell["created"], 1)}
        for cell in raw(name)
        if cell.get("started")
    ]


def times() -> None:
    rows = []
    for cell in raw("times"):
        for (scene, tag), made in pictures(cell).items():
            size, seconds = made[0]["size"], seconds_of(made)
            cost = round(seconds / 3600 * PRICES[cell["flavor"]], 5) if cell["flavor"] in PRICES else None
            row = {"flavor": cell["flavor"], "scene": scene, "tag": tag, "width": size[0], "height": size[1]}
            row |= {"samples": made[0]["samples"], "seconds": seconds, "usd_of_these_seconds": cost}
            rows.append(row | {"vram_mb": max(one.get("vram_mb") or 0 for one in made)})
    about = (
        "Seconds for one finished picture, denoised, on one GPU (or CPU) once the scene is open, Cycles, fixed samples."
    )
    save("times", about, prices_per_hour=PRICES, pictures=rows, jobs=jobs("times"))
    table = defaultdict(dict)
    for row in rows:
        table[row["scene"], row["tag"]][row["flavor"]] = row["seconds"]
    for key, by_flavor in sorted(table.items()):
        print(*key, by_flavor)


def split() -> None:
    rows = [
        {**{key: cell[key] for key in ("name", "flavor", "usd")}, "job_s": round(cell["finished"] - cell["started"], 1)}
        | {"queue_s": round(cell["started"] - cell["created"], 1)}
        | {"render_s": [row["seconds"] for row in cell["rows"] if row.get("event") == "picture"]}
        for cell in [*raw("split"), *raw("merge")]
    ]
    about = (
        "One heavy picture (interior, 3840x2160, 2048 samples) on one GPU, and its samples shared between four GPUs with other "
        "seeds. The merge of the four files worked, the denoiser of Blender refused the merged file: the final picture "
        "of the shared way was never seen."
    )
    save("split", about, jobs=rows)


def runs() -> None:
    rows = raw("runs")
    about = (
        "`hf blender image` as people type it: 4K, 256 samples, defaults. wall_s: from the command to the files on disk, "
        "on a busy machine; job_s: from the launch of the jobs to the last file in the bucket."
    )
    save("runs", about, runs=rows)
    for row in rows:
        said = row["said"]
        print(row["scene"], row["pictures"], row["kind"], f"{row['wall_s']} s", f"${row['cost_usd']:.3f}", said["fleet"], f"said ${said['usd']:.3f}, at most ${said['max_usd']:.3f}")  # fmt: skip


if __name__ == "__main__":
    quality()
    times()
    split()
    runs()
