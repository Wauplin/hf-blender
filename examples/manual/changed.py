"""What changed between two releases of a printed part: what was taken away, what was added. Needs trimesh, manifold3d, scipy."""

import json
import sys

import numpy as np
import trimesh

folder = sys.argv[1]
rows = []
for name in ("tensioner_left", "front_idler_left_lower", "front_idler_left_upper"):
    old, new = (trimesh.load(f"{folder}/{w}-{name}.stl") for w in ("before", "published"))
    print(
        name,
        "old",
        np.round(old.bounds, 2).tolist(),
        "new",
        np.round(new.bounds, 2).tolist(),
        old.is_volume,
        new.is_volume,
    )
    best = None
    for dx in (
        np.zeros(3),
        new.bounds.mean(0) - old.bounds.mean(0),
        new.bounds[0] - old.bounds[0],
        new.bounds[1] - old.bounds[1],
    ):
        moved = old.copy()
        moved.apply_translation(dx)
        gone, added = (
            trimesh.boolean.difference([moved, new], engine="manifold"),
            trimesh.boolean.difference([new, moved], engine="manifold"),
        )
        if best is None or gone.volume + added.volume < best[0]:
            best = (gone.volume + added.volume, dx, gone, added)
    _, dx, gone, added = best
    gone.export(f"{folder}/gone-{name}.stl")
    added.export(f"{folder}/added-{name}.stl")
    row = {
        "part": name,
        "shift": np.round(dx, 3).tolist(),
        "old_mm3": old.volume,
        "new_mm3": new.volume,
        "gone_mm3": gone.volume,
        "added_mm3": added.volume,
        "balance_error_mm3": (added.volume - gone.volume) - (new.volume - old.volume),
    }
    rows.append(row)
    print({k: round(v, 2) if isinstance(v, float) else v for k, v in row.items()})
json.dump(rows, open(f"{folder}/changed.json", "w"), indent=1)
