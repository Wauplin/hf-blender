"""The order of assembly, found by taking the thing apart: what can leave in a straight line, against all that is still there?

order.py parts.json order.json      only json: knows nothing of the manual
"""

import json
import sys

data = json.load(open(sys.argv[1]))
parts, pairs = data["parts"], data["pairs"]
names = {p["i"]: p["name"] for p in parts}
ways = ["+x", "-x", "+y", "-y", "+z", "-z"]


def free(i, others):
    """The ways out of a part, and for the closed ones what is in the way."""
    result = {}
    for way in ways:
        result[way] = [(j, pairs[f"{i},{j}"][way][0]) for j in others if pairs[f"{i},{j}"][way][0] is not None]
    return result


left, rounds, stuck = set(names), [], None
while left:
    out = []
    for i in sorted(left):
        ways_out = free(i, left - {i})
        open_ways = [w for w in ways if not ways_out[w]]
        if open_ways:
            out.append({"part": i, "name": names[i], "ways": open_ways})
    if not out or len(left) == 1:
        stuck = (
            None
            if len(left) == 1
            else {names[i]: {w: [names[j] for j, _ in v] for w, v in free(i, left - {i}).items()} for i in left}
        )
        rounds.append([{"part": i, "name": names[i], "ways": []} for i in left]) if len(left) == 1 else None
        break
    rounds.append(out)
    left -= {o["part"] for o in out}
    if len(left) == 0:
        break
for n, layer in enumerate(rounds):
    print(f"round {n + 1}:", "; ".join(f"{o['name']} {'/'.join(o['ways'])}" for o in layer))
print("stuck:", json.dumps(stuck, indent=1) if stuck else "nothing")
json.dump({"rounds": rounds, "stuck": stuck}, open(sys.argv[2], "w"), indent=1)
