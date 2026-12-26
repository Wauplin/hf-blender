# Three questions

[![Five versions of the same street, seen by the driver, with the distance from which the child is seen](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.jpg)](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.mp4)

Can a wheelchair turn in this bathroom? When does the driver see the child behind the van? Who is in the shade in July? Three questions, each answered
by a number that can be checked. 70 s, 1080p, 30 fps, understood without sound.

[Film](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.mp4) (47 MB) ·
[smaller](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-social-v1.mp4) (36 MB)

```bash
hf scene check examples/films/three-questions                                      # free
hf scene draft examples/films/three-questions --engine cycles --resolution 540p    # the whole film, about $0.40
hf scene render examples/films/three-questions --max-usd 7
```

## Where the numbers come from

No number is typed: `tools/write.py` reads them in `assets/data` and writes `film.toml`. Change that script, not `film.toml`.

| On screen | From | Checked by |
|---|---|---|
| Free circle of 1.1, 1.3, 1.7 m; mirror from 1.45 and 0.77 m | `bathroom.json`: the answers of [the bathroom](../../places/README.md#a-bathroom-and-a-wheelchair) | `shots/room.py` measures the film's own room again, and stops when it differs |
| Child seen from 1.4, 8.9, 17, 20, 38 m | `masks.out.json`: half of the child, counted in pictures seen by the driver | `tools/seen.py` measures the film's own street; `write.py` stops when the two differ once rounded |
| Brake at 15 m | computed from `street.json`: 30 km/h, 1 s to react, dry road, 2 m of bonnet | [the crossing](../../places/README.md#a-crossing-and-a-child-behind-a-van) has the same |
| 4.5%, 6.2%, 21%, 61% in the shade | `shade-lines.json`: copied from the table of [the square](../../places/README.md#a-square-in-july), lines to the sun | there, by a second count |
| Model and photo agree on 92% of the open ground | `check.json`, by `tools/against_photo.py` | a map without any shadow would score 59% |

`against_photo.py` needs two pictures that are not here: the aerial photo of 600 x 600 m and a map of the shadows seen from above. Its results are here.

## Data and terms

The bathroom, the street, the people and the new trees are invented. The square is Place de la République in Paris, from open data:

| File in `assets` | Source | Terms |
|---|---|---|
| `data/square.json`: buildings | IGN [BD TOPO](https://geoservices.ign.fr/bdtopo), heights from [LiDAR HD](https://geoservices.ign.fr/lidarhd) | Licence Ouverte 2.0 |
| `data/square.json`: trees, kerbs, crossings | Ville de Paris, [les arbres](https://opendata.paris.fr/explore/dataset/les-arbres/) and [plan de voirie](https://opendata.paris.fr/explore/?q=plan-de-voirie) | ODbL |
| `data/roof.npz` | IGN LiDAR HD, flown 3 March 2023 | Licence Ouverte 2.0 |
| `photo.jpg` | IGN [BD ORTHO](https://geoservices.ign.fr/bdortho), 27 August 2024, cropped | Licence Ouverte 2.0 |

Read the terms before you use the data elsewhere, and name the sources, as the film does. The sound is made by `tools/bed.py`; no model, texture or music was downloaded.

## Real numbers

Measured on 26 December 2026.

| | |
|---|---|
| Final, 2,240 new frames in Cycles on 20 x RTX PRO 6000 | 4m40s, **$4.59** |
| Words changed after that, all frames reused | 2m19s, $0.002 |
| Everything, with drafts, stills, estimates and measurements | **$6.55** |

## Known flaws

- The 92% is partly a fit: the hour, the widths of the trees and the monument were set with this same photo. Roofs, trees and the monument are not counted; with the trees and the monument it is 84%. The film says what is fitted, not the 84%.
- The sizes of the grown trees and the density of their leaves are assumed: trust the order of the four numbers more than the figures.
- Roofs look stepped (one height per metre), the monument is crude, and the same people stand in the same pose while decades pass.
- The sound was measured (-23 LUFS), nobody has listened to it yet.
- No proof of conformity, no road safety study: [the limits of each question](../../places/README.md).

## Files

`shots/room.py`, `street.py`, `place.py`: the three places · `figure.py`: the people · `layout.py`: where the five streets go, and when · the other shots: cameras ·
`tools/write.py`, then `tools/bed.py`: the film and its sound · `tools/answers.py`: `bathroom.json` from the record of the example
