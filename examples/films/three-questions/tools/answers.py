"""assets/data/bathroom.json from the record of examples/places/bathroom: the answers that its scene measured. python tools/answers.py made-of.json"""

import json
import sys
from pathlib import Path

records = json.loads(Path(sys.argv[1]).read_text())["records"]
layouts = {}
for record in records:
    answers = {answer["name"]: answer for answer in record["answers"]}
    circle, mirror = answers["free circle to turn"], answers["lowest point of yourself in the mirror"]
    layouts[record["params"]["layout"]] = {
        "name": record["version"], "free circle": circle["value"], "wanted": circle["at_least"], "lowest point in the mirror": mirror["value"],
        "eyes": next(a["value"] for a in record["assumed"] if a["name"].startswith("eyes")),
    }  # fmt: skip
out = Path(__file__).parents[1] / "assets/data/bathroom.json"
out.write_text(json.dumps({"from": "examples/places/bathroom, made-of.json", "layouts": layouts}, indent=1) + "\n")
print(out.read_text())
