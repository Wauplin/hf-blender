# Places: see it before you build it

Scenes that answer a question with a number under the picture. Each measures its own finished meshes and compares them with what it was given ([how](../../docs/measure.md)): when they differ, nothing is rendered.

Start with [yard.py](yard/yard.py): 40 lines, a wall, the sun of one day, its shade in % (`hf scene draft yard.py --vary height=1.2,2,3 --frames 1-121`: three walls side by side).

## A bathroom and a wheelchair

![Three plans of a small bathroom from the door, from above and in the mirror, with their numbers](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/places/bathroom-sheet-v3.jpg)

Can a wheelchair turn here, and do you see your face in the mirror? Three plans of the same room of 2.20 x 2.40 m. The room is invented, nobody lives there.

```bash
cd examples/places/bathroom
hf scene image bathroom.py --assets plans.json check.py things.py --vary layout=today,swap,open --camera Entrance,Above,Seated --size 1600x1200 --draft
```

| | Free circle (wanted 1.50 m) | Beside the toilet (wanted 0.80 m) | Lowest point of yourself in the mirror |
|---|---:|---:|---:|
| Today: a bath | 1.12 m | 0.87 m | 1.45 m: not your face |
| A shower and a cabinet instead of the bath | 1.31 m | **0.67 m, worse than before** | 1.45 m |
| No bath, no cabinet, no step, a wider sliding door | 1.69 m | 1.52 m | 0.77 m |

With the shower alone, without the cabinet, the circle just reaches the wanted 1.50 m (1.51 m in the scene, 1.50 m from the plan), but the space beside the toilet stays at 0.67 m: the cabinet limits the turn, and the width of the shower limits the space beside the toilet. (`--vary layout=shower`)

| File | |
|---|---|
| [plans.json](bathroom/plans.json) | every size, with its source. Change it for your own room |
| [bathroom.py](bathroom/bathroom.py) | the room, the questions, the cameras |
| [check.py](bathroom/check.py) | `uv run --with numpy python check.py`: the same answers from the plan alone, without Blender: 1.08, 1.31, 1.71 m; 0.87, 0.67, 1.57 m; 1.45, 1.45, 0.77 m. The toilet is round in the scene and square on the plan, the grab bar and the folded seat are not on the plan |
| [things.py](bathroom/things.py) | how the things look |

The wanted sizes are those of the French order of 24 December 2015 for new homes; the person's own chair matters more. It is no proof of conformity and no advice of an occupational therapist.

## A kitchen for two

![Two plans of a small kitchen from the door and from above, with somebody at the open oven and somebody behind, and their numbers](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/places/kitchen-sheet-v1.jpg)

Can we pass each other, and open the oven with somebody behind? Two plans of an invented kitchen of 2.60 x 3.10 m.

```bash
cd examples/places/kitchen
hf scene image kitchen.py --assets plan.json check.py people.py --vary version=L,facing --camera Door,Above --size 1600x1200 --draft
```

| | Free in front of the units (wanted 1.22 m) | To pass behind somebody at work (wanted 0.60 m) | Behind the open oven door (wanted 0.90 m) |
|---|---:|---:|---:|
| An L: oven wall and window wall | 2.00 m | 1.55 m | 1.55 m |
| Two lines that face each other | 1.40 m | 0.95 m | **0.95 m: close, not a yes** |

The last number is above the wanted one, but it is shown in amber: it rests on an oven door of 0.45 ± 0.05 m and on two bodies of 0.55 ± 0.10 and 0.35 ± 0.05 m that nobody measured. Together that is 0.20 m, more than the 5 cm that are left. Measure your oven and yourselves, then write it in `plan.json`.

| File | |
|---|---|
| [plan.json](kitchen/plan.json) | every size; `assumed` has those that nobody gave, with their range |
| [kitchen.py](kitchen/kitchen.py) | the room, the questions, the cameras |
| [check.py](kitchen/check.py) | `python check.py`: the same six numbers without Blender, by counting free squares of 5 mm on the plan |
| [people.py](kitchen/people.py) | two simple figures, only drawn |

Nobody gave the wanted sizes either: 1.22 m is 48 inches, the usual American advice for two cooks ([NKBA guideline 6, as a kitchen firm quotes it](https://www.crddesignbuild.com/blog/kitchen-dimensions-code-requirements-nkba-guidelines/)), the other two are our choice. Water, power and extraction are not in it.

## A crossing and a child behind a van

![A crossing in five versions, seen by the driver and from the corner, with the distance from which the child is seen](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/places/crossing-sheet-v2.jpg)

When does the driver see the child who waits? Five versions of an invented street. In France, no parking place is allowed in the [5 m before a crossing](https://www.assemblee-nationale.fr/dyn/17/questions/QANR5L17QE9402).

```bash
cd examples/places/crossing
hf scene image crossing.py --assets street.json check.py looks.py --vary version=today,law,ten,built,both --camera Driver,Corner --size 1200x900 --draft
hf scene draft crossing.py --assets street.json check.py looks.py --vary version=today,law,built --params '{"drive": 1}' --frames 1-101   # the driver comes closer
```

To stop before the crossing, the driver must see the child from 15.3 m at 30 km/h, and from 29.7 m at 50: one second to react, a dry road, and 2 m of bonnet.

| | Half of the child is seen from | Straight lines, without Blender | By hand, two triangles |
|---|---:|---:|---:|
| Parked up to the crossing | 1.4 m | 1.3 m | 1.1 m |
| 5 m free, the law | 8.9 m | 8.7 m | 8.5 m |
| 10 m free | **17.2 m** | 17.0 m | 16.7 m |
| 5 m free, pavement out to the lane | **20.0 m** | 19.8 m | 19.4 m |
| 10 m free, pavement out to the lane | **37.9 m** | 37.9 m | 37.5 m |

[street.json](crossing/street.json) has every size, [check.py](crossing/check.py) the two other ways (`uv run --with numpy python check.py`), [looks.py](crossing/looks.py) what is only drawn. Counted in rendered pictures the day before, one every 50 cm, it was 1.4, 8.9, 17.2, 20.1 and 38.1 m.

It depends on where the child stands: 1 m from the kerb instead of 0.5, "5 m and a wider pavement" gives about 13 m, too late at 30 km/h. Change `from kerb` and see. The windows of parked cars count as closed. Not in it: rain, night, slopes, a child who runs. It is no road safety study.

## A square in July

![A square in five versions from the air and from the ground, with the share in the shade](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/places/square-sheet-v1.jpg)

Who is in the shade at 15:00 on 21 July, and what would 24 trees or 8 sails change? Place de la République in Paris, from open data; the plans are invented and nobody proposes them.

```bash
cd examples/places/square
hf scene image square.py --assets square.json roofs.npz plans.json looks.py --vary plan=today,planted,grown,old,sails --at 85 --camera Air,Walk --size 1200x900 --draft
```

| | In the shade, lines to the sun | Grey pixels of a map rendered from above |
|---|---:|---:|
| Today | 4.5% | 4.9% |
| 24 trees, first summer | 6.2% | 6.5% |
| The same trees, about ten years later | 21.4% | 22.2% |
| As large as the old trees of the square | 61.2% | 61.6% |
| 8 sails of 10 x 10 m | 26.4% | 26.7% |

Of a zone of 60 x 60 m, without the monument. The scene stops when the two are more than 1 point apart.

| File | |
|---|---|
| [square.json](square/square.json), [roofs.npz](square/roofs.npz) | buildings, roofs, kerbs and 502 trees, from IGN and Ville de Paris: its `sources` and `terms` say which files. Look at their terms before you publish your own picture |
| [plans.json](square/plans.json) | the trees and sails of each plan, and the numbers of the maps |
| [square.py](square/square.py) | the square, the sun of the day (frame 1 is 08:00, one every 5 minutes), the count |

Measured by others: buildings, places and heights of the trees. Assumed: the width of the crowns, fitted to an aerial photo, and how dense they are. So trust the order more than the figures. Shade is not temperature.
