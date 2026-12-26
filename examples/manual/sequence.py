"""Checks the order that the pictures show against the solids of the CAD file, one straight path after the other. Writes sequence.json for idler.py.

sequence.py parts.json sequence.json
"""

import json
import sys

STEPS = [  # (parts that come in together, where they come from)
    [([1], None), ([3], "+z")],
    [([5], "+z"), ([4], "+z"), ([6], "+z")],
    [([0], "+z")],
    [([9], "+y")],
    [([10, 9], "+x")],
    [([8], "-z"), ([7], "+z")],
    [([11], "-y"), ([12], "-y")],
]
data = json.load(open(sys.argv[1]))
name = {p["i"]: p["name"] for p in data["parts"]}
pairs, placed, bad, checked = data["pairs"], [], [], 0


def way_in(part, way, others):
    global checked
    for other in others:
        checked += 1
        first, much = pairs[f"{part},{other}"][way]
        if first is not None:
            yield other, first, much


for n, step in enumerate(STEPS, 1):
    for parts, way in step:
        if n == 4:  # the insert goes into the arm on the bench, before the arm goes on
            hits = [(9, *h) for h in way_in(9, way, [10])]
        else:
            hits = [(p, *h) for p in parts if way for h in way_in(p, way, [q for q in placed if q not in parts])]
            placed += parts
        for part, other, first, much in hits:
            bad.append(
                f"step {n}: {name[part]} from {way} meets {name[other]} at {first} mm from its place ({much:.1f} mm3)"
            )
        print(f"step {n}: {' + '.join(name[p] for p in parts)}, from {way}:", "blocked" if hits else "free")
print(f"{checked} pairs on their paths, {len(data['steps'])} positions each:", bad or "no collision")
wrong = [(name[o], f) for o, f, _ in way_in(10, "+x", [7])]
print(
    "Control, the bolt before the arm:",
    f"blocked by {wrong[0][0]}, {wrong[0][1]} mm before the end" if wrong else "NOT DETECTED",
)
json.dump({"steps": STEPS, "collisions": bad, "checked": checked, "control": wrong}, open(sys.argv[2], "w"))
