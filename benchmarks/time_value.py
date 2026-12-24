"""What each value of a minute of waiting gives, over five kinds of film: the reason of planner.DEFAULT_TIME_VALUE.

    uv run python benchmarks/time_value.py      # no job, about a minute; writes data/time_value.json

The prices are extrapolated by the planner from the measured frame times of cost_table.py.
"""

import json
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import cost_table

from hf_blender.hardware import Coordinator
from hf_blender.planner import choose, make_plan

VALUES = (0.1, 0.2, 0.3, 0.5, 1.0)  # dollars per minute
FPS = 30


def film(case: tuple[int, str, int]) -> list[dict]:
    index, size, seconds = case
    kind, _, shots = cost_table.CASES[index]
    megapixels, frames = cost_table.SIZES[size], seconds * FPS
    known = sum(shot.frames for shot in shots)
    work = [cost_table.resize(shot, megapixels, cost_table.PRESETS.get(kind)) for shot in shots]
    for shot in work:
        shot.frames = round(frames * shot.frames / known) if known else frames
    machines = [Coordinator(name, **entry) for name, entry in cost_table.RUNS["coordinators"].items()]
    plan = make_plan(work, cost_table.flavors(), finish=cost_table.post(megapixels, frames), coordinators=machines)
    rows = []
    for value in VALUES:
        option = choose(plan.options, None, None, value)[0]
        rows.append({"film": kind, "size": size, "seconds": seconds, "time_value": value, "fleet": option.text}
                    | {"usd": round(option.price, 3), "wait_s": round(option.time_p50)})  # fmt: skip
    return rows


if __name__ == "__main__":
    cases = list(product(range(len(cost_table.CASES)), ("720p", "1080p"), (10, 30, 90)))
    with ProcessPoolExecutor(6) as pool:
        rows = [row for found in pool.map(film, cases) for row in found]
    totals = []
    for value in VALUES:
        same = [row for row in rows if row["time_value"] == value]
        totals.append({"time_value": value, "usd": round(sum(row["usd"] for row in same), 2),
                       "wait_min": round(sum(row["wait_s"] for row in same) / 60)})  # fmt: skip
        print(totals[-1])
    note = "Extrapolated by the planner from the frame times of data/cost_table.json: no render."
    target = Path(__file__).parent / "data" / "time_value.json"
    target.write_text(json.dumps({"note": note, "totals": totals, "films": rows}, indent=1) + "\n")
