# Pictures with numbers that can be checked

For a picture that answers a question before something is built: does it fit, who is in the shade, what is hidden? A good picture of a wrong scene is worse than none. So the scene writes down what it was given,
and measures itself again before it is rendered. When the two differ, nothing is rendered.

Examples: [a yard and its wall](../examples/places/yard/yard.py) (40 lines, used below), then [a kitchen, a bathroom for a wheelchair, a crossing, a square in July](../examples/places/README.md).

## The record: given, built, assumed

```python
from hf_scene.kit import measure, record, solid, sunlight

record.question("How much of the yard does the wall shade?")          # the title of the page
record.version("A wall of 2 m")                                       # the name of this version
wall = solid.box("Wall", (-5, 5, -3.2, -3, 0, 2), paint)
record.given("wall", [-5, 5, -3.2, -3, 0, 2], "the plan", built=wall) # its sides are measured in the scene, to 1 cm (tolerance=0.01)
record.assumed("eyes", 1.60, "a standing adult")                      # nobody gave it: you chose it, and say why (a whole number is a count: 24 trees)
record.answer("from the wall to the bench", lambda: measure.distance(wall, bench), at_least=1.50, check=4.0, tolerance=0.01)
```

- `built` is an object, or a function that measures. A number is refused: it would be a copy of what was typed.
- An answer is a function too, called on the finished scene. `at_least` and `at_most` say what is wanted, `check` is the same number found in another way (by hand, by plane geometry). Too far from its check: nothing is rendered.
- **A wish that nobody gave is an assumption**: write it down, then name it. `record.assumed("room to pass", 0.90, "usual for one person")` and `at_least="room to pass"`: the sheet says "wanted 0.90 m or more, assumed".
- **`plus_minus`: how far the number may be from reality.** `record.assumed("oven door, open", 0.45, "see its leaflet", plus_minus=0.05)` is said "0.45 ± 0.05 m". On an answer, add up what it rests on:
  `record.answer(..., at_least=0.90, plus_minus=0.20)` with 0.95 m is **close**, in amber, not a green yes. Without `plus_minus`, 0.901 m is as green as 2 m.
- `live=True`: it changes along a video, and the video shows it. Its check is then `{frame: number}`.

What comes out: a table in the terminal, **`made-of.json`** next to the pictures (all of it), and the same words inside of each PNG (text `made-of`) and MP4 (comment), for a file that travels alone.
A dimension without `built` says `NOT MEASURED`. What the record cannot see: a wrong measurement at the start, or a thing that you forgot to write down.

## Measures

They read the meshes as they are rendered, modifiers included, in metres. What `hide_render` hides is not there; all the rest is solid, glass and curtains too. Leave something out with `ignore=`.

| | |
|---|---|
| `measure.box(thing)`, `measure.size(thing)` | its sides, its size |
| `measure.distance(a, b)` | the smallest gap |
| `measure.free_circle((0, 2.2, 0, 2.4), low=0.02, high=1.0)` | the largest circle free on a floor: `.radius .x .y` |
| `measure.clearance(face, "-x")` | how far a flat face moves before it touches something |
| `measure.hit(eye, point)` | the first thing on a line, and its distance |
| `measure.seen(thing, eye)` | share of a thing that is seen from a point or by a camera, 0 to 1, by a grid of 120 lines across it |
| `measure.seen_by_lines(thing, eye)` | the same from the other end, lines from its surface to the eye: a counter-check |
| `measure.shade(measure.points(outline, 0.5), sun)` | share of a ground in the shade |

`solid.box` and `solid.slab` make walls, floors and mirrors from the numbers of a plan, sharp and flat. (`stage.box` is for props: with `bevel=0` it bends a mirror. The tool warns when it sees such a box.)

## The sun of a place and a day

```python
sun = sunlight.sun(48.85, 2.35, "2026-07-21 15:00", "Europe/Paris", north=12)      # true north is 12 degrees clockwise from +Y
sun = sunlight.sun(48.85, 2.35, "2026-07-21 08:00", "Europe/Paris", until="2026-07-21 20:00", frames=(ctx.frame_start, ctx.frame_end))
```

Without a time zone it stops: an hour turns the sun by 15 degrees. The place of the sun is within 0.01 degree of [JPL Horizons](https://ssd.jpl.nasa.gov/horizons/) on nine dates from Quito to Tromsø, and of the worked example of
[NREL's algorithm](https://www.osti.gov/biblio/15003974) (26 December 2026, `tests/test_sunlight.py`). Refraction is left out, hills are yours to build, and nothing here knows clouds or heat.

## Versions side by side

```bash
hf scene image yard.py --vary height=1.2,2,3 --at 61          # contact.jpg: a column for each version, its numbers under it
hf scene draft yard.py --vary height=1.2,2,3 --frames 1-121   # one video with all of them at the same moment, live numbers and the hour
hf scene render yard.py --vary height=1.2,2,3 --frames 1-121
```

The words of the page come from the record. A wanted number that is reached is green, amber when it is closer to its limit than its `plus_minus`, else red. Several cameras (`--camera View,Plan`) go under each other.

**A map keeps its scale.** A script that makes an orthographic camera decides how many metres it shows, whatever `--size` says. The camera of a `.blend` is still opened or closed to keep the middle of the picture, and the tool says from how many metres to how many.

**Many small pictures share GPUs**, since each GPU is paid for a whole minute: 24 maps of 600 x 600 took 1m18s and $0.084 (26 December 2026, 64 samples).

## What it is not

Not a survey, not a proof of conformity, no engineering. The numbers are those of the scene, not of the place. Say who measured, link the source, and let a professional sign what needs a signature.
