"""python benchmarks/optimize/extra.py formats|tips|codecs|temporal|optix: the jobs which are not setting sweeps (codecs needs `plans.py uhd` first)."""

import json
import pathlib
import sys

import fleet

DATA = pathlib.Path(__file__).resolve().parents[1] / "data"
SCENES = ["product", "isometric_room", "interior", "volumetrics", "forest_or_city", "glass_caustics"]


def main():
    kind, code, jobs, out = sys.argv[1], fleet.push_code(), {}, None
    run = f"blender -b --python-exit-code 1 -P {code}/optimize"
    if kind == "formats":
        out = "optimize_formats.json"
        for s in ("product", "forest_or_city", "volumetrics"):
            jobs[s] = fleet.start(f"fmt-{s}", f"{run}/formats.py -- {s} 2>&1", timeout="10m")
    elif kind == "tips":
        out = "optimize_scene_tips.json"
        for g in ("empty,instancing,objects", "subdivision,lights", "hair,textures,leaves"):
            jobs[g] = fleet.start("tips-" + g.replace(",", "-"), f"{run}/tips.py -- {g} 2>&1", timeout="20m")
    elif kind == "codecs":
        out = "optimize_codecs.json"
        for s in ("product", "forest_or_city", "volumetrics"):
            for size in ("1280x720", "1920x1080", "3840x2160"):
                name = f"{s}-{size.split('x')[1]}"
                jobs[name] = fleet.start(f"cod-{name}", f"python3 {code}/optimize/codecs.py /b/frames/{s}_4k/clip16 {s} 25 48 {size} /b/codecs/{name}.json 2>&1", timeout="30m")
    elif kind == "temporal":
        for s in SCENES:
            jobs[s] = fleet.start(f"tmc-{s}", f"python3 {code}/optimize/temporal.py /b/frames {s} n16,n32,n128 2>&1", "cpu-upgrade", "30m")
    elif kind == "optix":
        for s in ("product", "interior", "volumetrics"):
            jobs[s] = fleet.start(f"optixt-{s}", f"for n in 32 128; do {run}/optix_temporal.py -- {s} $n /b/frames 2>&1; done", timeout="20m")
    done = fleet.wait(jobs)
    if out:
        rows = [json.loads(line) for _, _, lines in done.values() for line in lines if line.startswith("{")]
        (DATA / out).write_text(json.dumps(rows, indent=1))


main()
