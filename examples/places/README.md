# Places: see it before you build it

Scenes that answer a question with a number under the picture. Each measures its own finished meshes and compares them with what it was given ([how](../../docs/measure.md)): when they differ, nothing is rendered.

Start with [yard.py](yard/yard.py): 40 lines, a wall, the sun of one day, its shade in % (`hf scene draft yard.py --vary height=1.2,2,3 --frames 1-121`: three walls side by side).

## A bathroom and a wheelchair

Can a wheelchair turn here, and do you see your face in the mirror? Three plans of the same room of 2.20 x 2.40 m. The room is invented, nobody lives there.

```bash
cd examples/places/bathroom
hf scene image bathroom.py --assets plans.json check.py things.py --vary layout=today,swap,open --camera Entrance,Above,Seated --size 1600x1200 --draft
```

| | Free circle (wanted 1.50 m) | Beside the toilet (wanted 0.80 m) | Lowest point of yourself in the mirror |
|---|---:|---:|---:|
| Today: a bath | 1.12 m | 0.87 m | 1.45 m: not your face |
| A shower instead of the bath | 1.31 m | **0.67 m, worse than before** | 1.45 m |
| Everything moved, no step | 1.69 m | 1.52 m | 0.77 m |

| File | |
|---|---|
| [plans.json](bathroom/plans.json) | every size, with its source. Change it for your own room |
| [bathroom.py](bathroom/bathroom.py) | the room, the questions, the cameras |
| [check.py](bathroom/check.py) | the same answers from the plan alone, without Blender: 1.08, 1.31, 1.71 m; 0.87, 0.67, 1.57 m; 1.45, 1.45, 0.77 m. The toilet is round in the scene and square on the plan, the grab bar and the folded seat are not on the plan |
| [things.py](bathroom/things.py) | how the things look |

The wanted sizes are those of the French order of 24 December 2015 for new homes; the person's own chair matters more. It is no proof of conformity and no advice of an occupational therapist.
