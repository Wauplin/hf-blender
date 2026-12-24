# Paper Plane

[![A paper plane crosses a neon city, a canyon, a clockwork, a reef and a sea of clouds](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1-highlight.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1.mp4)

One letter folds itself, crosses seven worlds without a break and unfolds on the desk where it started. 40 s, 1080p, 24 fps, a perfect loop.
Everything is made by the Python files of this folder: no downloaded model, texture or sound.

[Film](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1.mp4) (58 MB) ·
[small](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1-small.mp4) (480p, 5.5 MB) ·
[poster](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1-poster.jpg) ·
[contact sheet](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1-contact.jpg) ·
[GIF](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1-highlight.gif) ·
[what went wrong on the way](FRICTION.md)

```bash
hf blender film check examples/films/paper-plane
hf blender film render examples/films/paper-plane --flavor rtx-pro-6000:12 --max-usd 9
```

## The idea that holds it together

There is **one flight for the whole film** (`shots/flight.py`): bank, climb, wing flex, and where the camera stands around the plane are curves of
film time, in beats. They know nothing about shots. A shot chooses only how fast its world goes by and how hard the plane turns, and builds that world
around the resulting path. So the plane has the same place, size and attitude on both sides of every cut: computed, the largest difference is
0.006 pixels. Every cut is a match cut, and even a cross dissolve keeps the plane solid.

90 bpm at 24 fps is exactly 16 frames per beat, and every cut falls on the first beat of a bar.

## Storyboard

| | Beats | World | What happens | To the next |
|---|---|---|---|---|
| 0.0 s | 0-12 | **Desk** at dawn | The sheet folds itself, hovers, leaves by the open window. The other worlds lie on the desk as souvenirs | cut on the bar |
| 8.0 s | 12-20 | **City**, neon and rain | Over the traffic, through three rings of light | the last ring opens: circle wipe |
| 13.3 s | 20-28 | **Canyon**, golden hour | Dive to the river, under the arch, into the sun with the birds | whip pan |
| 18.7 s | 28-36 | **Clockwork** in a tower | Past the lit dial and the balance wheel, through a turning wheel | cut |
| 24.0 s | 36-44 | **Reef** of glass | Between corals and fish, then up to the surface | through the surface: white flash |
| 29.3 s | 44-52 | **Sea of clouds** under an aurora | Slalom between balloons, a barrel roll, a dive into the clouds | dissolve, 14 frames |
| 34.7 s | 52-60 | **Home** | Past the books to the desk, the folds come undone. Last frame = first frame | loop |

## Files

`flight.py` the flight and the camera · `sheet.py` the folds · `plane.py` mesh, printed paper, lights that touch only the plane · `craft.py` geometry, shader
and haze helpers · one file per world · `tools/wire.py` a wire animatic without Blender, in seconds · `tools/sound.py` the soundtrack: the music of
`hf_blender.audio` on the beat grid, plus rain, ticking, bubbles, paper and wind; under water the music loses its high notes.

## Real numbers

Measured on 2026-12-24. All shots: Cycles on OptiX, OIDN, preset `social` (96 samples, noise 0.03); the clouds use 64 samples, noise 0.05.
Raw data: [`film_paper_plane.json`](../../../benchmarks/data/film_paper_plane.json).

| Shot | Frames | s/frame, RTX PRO 6000 | s/frame, L40S |
|---|---|---|---|
| desk | 192 | 4.24 | |
| city | 133 | 2.63 | |
| canyon | 133 | 3.86 | |
| clockwork | 128 | 3.06 | 4.43 |
| reef | 128 | 4.05 | 3.67 |
| aurora (volumetric clouds) | 132-135 | 29.2 | 37.3 |
| home | 135 | 4.30 | |

On each GPU the numbers average the frames that this GPU got: in the reef they were different parts of the shot, so the two columns do not compare there.

| Render | Fleet | Estimated | Actual |
|---|---|---|---|
| First final, 949 new frames | 12 x RTX PRO 6000 | 10m13s, $6.06 (p90 11m22s, $6.61) | 11m38s, $6.29 |
| Second final, 984 frames | 12 x RTX PRO 6000 + 2 x L40S | 9m37s, $6.47 (p90 12m57s, $8.33) | 13m37s, $6.20 |
| Clouds again, 132 frames | 10 x RTX PRO 6000 | 7m42s, $3.78 (p90 11m02s, $5.14) | 8m56s, $3.58 |
| New thumbnail, 0 frames | none | | 2m02s, $0.002 |

The estimated cost was about 5% off or less each time. The estimated time was 14 to 42% too short, and beyond its p90 in two of the three. The clouds are 14% of the frames and more than half of the
GPU time.

**Whole production: $22.28**, 91 jobs. Finals $16.02, look stills $2.90 (34 runs), motion tests $1.84, estimates $1.53. Rendering the finished film once from
nothing costs about $6.20.

## Known flaws

- The "glass" corals read as glossy candy more than as glass; only the brain corals refract visibly.
- Thin blue outlines around the baskets of the nearest balloons, probably motion blur in front of a volume.
- The clockwork has a second of almost empty brown wall (about 20.5 s), and the first second at home is dim.
- For three frames, fish swim above the surface when the plane breaks through it.
- Fast parts of the city and the canyon have so much motion blur that details are only seen in stills.
- The soundtrack was checked by measurement only (-14 LUFS, true peak -1.3 dB, events on their beats). Nobody has listened to it yet.
