"""python benchmarks/optimize/heights.py [scene,scene]: the CPU jobs that run sizes.py on the frames of `plans.py heights`, and the
committed table data/lowres_quality.json. BENCH_AGENT=lowres."""

import json
import sys
from pathlib import Path

from huggingface_hub import Volume

import fleet

DATA = Path(__file__).parent.parent / "data" / "lowres_quality.json"


def main():
    scenes = sys.argv[1].split(",") if len(sys.argv) > 1 else ["product", "isometric_room", "interior", "volumetrics", "forest_or_city", "motion_graphics"]
    code = fleet.push_code()
    optimize = Volume(type="bucket", source=fleet.BUCKET, path="_bench/optimize/frames", mount_path="/optimize", read_only=True)
    jobs = {}
    for scene in scenes:
        command = f"python3 {code}/optimize/sizes.py {scene} /b/frames /optimize /b/metrics/{scene}.json"
        jobs[scene] = fleet.start(f"sizes-{scene}", command, "cpu-upgrade", "40m", volumes=[optimize])
    done = {}
    for _, _, lines in fleet.wait(jobs).values():
        for row in map(json.loads, lines):
            done.setdefault(row.pop("scene"), {})[row.pop("variant")] = row
    done = {**(json.loads(DATA.read_text()) if DATA.exists() else {}), **done}
    DATA.write_text(json.dumps(done, indent=1, sort_keys=True) + "\n")


main()
