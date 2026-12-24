"""How good are the estimates? The planner of today on finished runs whose probe we kept, against what they took and cost.

    python3 benchmarks/estimates.py            # a table, then the error over all runs
    python3 benchmarks/estimates.py --leave-one-out

With --leave-one-out, what is learnt from runs is learnt again without the run that is predicted: how many GPUs start at
once (queue_times.fit) and how long the others wait.
"""

import json
import math
import sys
from pathlib import Path
from statistics import mean, median
from unittest import mock

from queue_times import QUICK, fit, quantile

from hf_blender import hardware
from hf_blender.planner import ShotWork, evaluate
from hf_blender.spec import Finish

DATA = json.loads((Path(__file__).parent / "data" / "estimates.json").read_text())
KNOWN = hardware.data()


def flavor(name: str, law: tuple[float, float]) -> hardware.Flavor:
    entry, machine = KNOWN["flavors"][name], DATA["flavors"][name]
    split = {key: entry[key] for key in ("overhead", "gpu", "cpu")}
    shown = {"gpu": name, "availability": "available", "cores": 0.87 * machine["cpus"], **machine}
    model = {"speed": entry["speed"], "source": entry["source"], "spread": entry["spread"], "split": split}
    return hardware.Flavor(name=name, supply=law[0], supply_spread=law[1], **shown, **model)


def learn(without: str | None) -> tuple[dict, dict]:
    """({flavor: (median, spread) of the jobs that start at once}, law of the wait of the others)."""
    laws, late = {}, []
    for name, entry in KNOWN["flavors"].items():
        groups = [s["waits"] for s in DATA["starts"] if s["flavor"] == name and s["run"] != without]
        waits = [wait for group in groups for wait in group if wait is not None and wait > QUICK]
        late += waits
        quick = [(sum(wait is not None and wait <= QUICK for wait in group), len(group)) for group in groups]
        laws[name] = fit(quick) if without and len(quick) > 5 else (entry["supply"], entry["supply_spread"])
    return laws, {"p50": quantile(late, 0.5), "p90": quantile(late, 0.9)}


def predict(case: dict, leave_out: bool, clock_known: bool):
    laws, late = learn(case["run"] if leave_out else None)
    work = []
    for shot in case["work"]:
        shot = {**shot, "trials": {name: tuple(trial) for name, trial in shot["trials"].items()}}
        work.append(ShotWork(**shot))
    fleet = [(flavor(name, laws[name]), count) for name, count in case["fleet"]]
    finish = Finish(**case["finish"]) if case["finish"] else None
    machine = case["coordinator"]
    coordinator = hardware.Coordinator(machine, **DATA["coordinators"][machine]) if machine else None
    procs = set(case["procs"].values())
    options = {"procs": procs.pop() if len(procs) == 1 else None, "second": case["second"] if clock_known else None}
    seconds = {**KNOWN["seconds"], "queue_late": late} if leave_out else KNOWN["seconds"]
    with mock.patch.dict(KNOWN, seconds=seconds):
        return evaluate(work, fleet, finish=finish, coordinator=coordinator, **options)


def summary(title: str, ratios: list[float]) -> str:
    logs = [math.log(ratio) for ratio in ratios]
    error = math.exp(math.sqrt(mean(log * log for log in logs))) - 1
    late = sum(ratio > 1.1 for ratio in ratios)
    return f"{title:34} actual / announced: median {median(ratios):.2f}, typical error {error:.0%}, more than 10% above in {late} of {len(ratios)}"


def main(leave_out: bool) -> None:
    cases = DATA["cases"]
    for clock_known in (True, False):
        options = [predict(case, leave_out, clock_known) for case in cases]
        if clock_known:
            for case, o in zip(cases, options):
                print(
                    f"{case['name'][:32]:33}{o.text[:44]:45} {o.time_p50:5.0f}s (p90 {o.time_p90:4.0f}) actual {case['time_s']:4.0f}"
                    f"  ${o.price:.3f} (p90 {o.cost_p90:.3f}) actual {case['cost_usd']:.3f}"
                )
        print("\nLaunched now (render)" if clock_known else "\nLaunched at an unknown second (estimate)")
        print(summary("time", [c["time_s"] / o.time_p50 for c, o in zip(cases, options)]))
        print(summary("price", [c["cost_usd"] / o.price for c, o in zip(cases, options)]))
        within = sum(c["time_s"] <= o.time_p90 for c, o in zip(cases, options))
        paid = sum(c["cost_usd"] <= 1.01 * o.cost_p90 for c, o in zip(cases, options))
        print(f"within p90: time {within}, cost {paid} of {len(cases)}")
    before = [case for case in cases if case["announced"]]
    print("\nWhat was announced at the time, by older versions")
    print(summary("time", [c["time_s"] / c["announced"]["time_s"] for c in before]))
    print(summary("cost p50", [c["cost_usd"] / c["announced"]["cost_usd"] for c in before]))


if __name__ == "__main__":
    main("--leave-one-out" in sys.argv)
