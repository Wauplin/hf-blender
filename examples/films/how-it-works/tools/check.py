"""The numbers and times of the film against the data of the repository: `python examples/films/how-it-works/tools/check.py`."""

import ast
import json
import sys
from pathlib import Path

from hf_blender.film import spec, timeline

FILM = Path(__file__).resolve().parent.parent
DATA = FILM.parents[2] / "benchmarks/data"
sys.path.insert(0, str(FILM / "shots"))
import timing  # noqa: E402

built = timeline.build(spec.load(FILM))
starts = {clip.shot.id: round(clip.start / built.fps, 3) for clip in built.clips}
assert starts == timing.STARTS and built.seconds == timing.END, f"film.toml and timing.py differ: {starts}"

runs = json.loads((DATA / "hardware_fleets.json").read_text())
tree = ast.parse((FILM / "shots/at_bill.py").read_text())
shown = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "RUNS")
measured = sorted(((r["predicted_usd"], r["actual_usd"]) for r in runs), reverse=True)
assert sorted(shown, reverse=True) == measured, measured
assert sum(abs(b / a - 1) <= 0.08 for a, b in shown) == 7

glass = next(r for r in runs if r["project"] == "glass")
assert (round(glass["predicted_usd"], 2), round(glass["actual_usd"], 2), round(glass["predicted_s"])) == (0.92, 0.92, 215)
assert [w["frames"] for w in glass["workers"]] == [23] * 5 and {w["flavor"] for w in glass["workers"]} == {"rtx-pro-6000"}
assert glass["frames"] + len(timing.SAMPLED) == timing.FRAMES
print("times and numbers match the data")
