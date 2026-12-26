"""Asks the film's own street how much of the child each driver sees, every metre. Writes $OUT/seen.json, which has to agree with assets/data/masks.out.json.

    hf scene run three-questions --flavor cpu-upgrade --timeout 20m --out /tmp/seen --files ../../../src/hf_scene shots assets tools/seen.py -- blender -b --factory-startup --python-exit-code 1 --python-use-system-env -P seen.py
"""

import json
import os
import sys
from pathlib import Path

import bpy

HERE = Path.cwd()
sys.path[:0] = [str(HERE), str(HERE / "shots")]
import layout  # noqa: E402
import street  # noqa: E402

from hf_scene.kit import measure  # noqa: E402

street.PLAN.update(json.loads((HERE / "assets/data/street.json").read_text()))
masks = json.loads((HERE / "assets/data/masks.out.json").read_text())
said = {}
for version in layout.VERSIONS:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, child, _ = street.make(version, street.looks())
    first = layout.first_seen(masks, version)
    eye = street.PLAN["eye"]
    far = sorted({round(first + step, 2) for step in (-2, -1, -0.5, -0.25, 0, 0.25, 0.5, 1, 2) if first + step > 0.8} | {layout.brake_here(street.PLAN)})
    shares = [round(measure.seen(child, (-d, eye["y"], eye["height"])), 3) for d in far]
    last = max((i for i, share in enumerate(shares) if share >= 0.5), default=-1)
    said[version] = {"distances": far, "seen": shares, "half seen from": far[last], "on screen": round(first, 1)}
    print(version, said[version], flush=True)
Path(os.environ["OUT"], "seen.json").write_text(json.dumps(said, indent=1))
