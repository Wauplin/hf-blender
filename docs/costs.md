# What it costs

`hf blender estimate` measures your scene: prefer it to this page, which is for the first conversation, before a scene exists.

## One final render

30 fps, transitions, text and one MP4 included. Each cell: **about (≤ usually under) time from launch to video**. "Usually under" is meant to hold in 9 runs out of 10, `--max-usd` is the only hard limit: [the evidence](#checked-against-real-runs).
At 24 fps, count 20% less.

<!-- cost-table -->
| | | **720p** | **1080p** | **4K** |
|---|---|---|---|---|
| **Motion graphics**<br>flat shapes, EEVEE | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $0.07&nbsp;(≤&nbsp;$0.10)&nbsp;1&nbsp;min<br>$0.18&nbsp;(≤&nbsp;$0.19)&nbsp;1&nbsp;min<br>$0.45&nbsp;(≤&nbsp;$0.64)&nbsp;1&nbsp;min | $0.07&nbsp;(≤&nbsp;$0.10)&nbsp;1&nbsp;min<br>$0.32&nbsp;(≤&nbsp;$0.45)&nbsp;1&nbsp;min<br>$0.35&nbsp;(≤&nbsp;$0.39)&nbsp;1&nbsp;min | $0.25&nbsp;(≤&nbsp;$0.26)&nbsp;1&nbsp;min<br>$0.47&nbsp;(≤&nbsp;$0.58)&nbsp;2&nbsp;min<br>$0.68&nbsp;(≤&nbsp;$0.85)&nbsp;3&nbsp;min |
| **Social ad**<br>[SOLZU](../examples/films/social-ad), 10 shots, EEVEE | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $0.15&nbsp;(≤&nbsp;$0.20)&nbsp;1&nbsp;min<br>$0.46&nbsp;(≤&nbsp;$0.53)&nbsp;1&nbsp;min<br>$0.78&nbsp;(≤&nbsp;$1.11)&nbsp;2&nbsp;min | $0.19&nbsp;(≤&nbsp;$0.28)&nbsp;2&nbsp;min<br>$0.57&nbsp;(≤&nbsp;$0.72)&nbsp;2&nbsp;min<br>$0.95&nbsp;(≤&nbsp;$1.21)&nbsp;2&nbsp;min | $0.60&nbsp;(≤&nbsp;$0.68)&nbsp;2&nbsp;min<br>$1.20&nbsp;(≤&nbsp;$1.58)&nbsp;2&nbsp;min<br>$2.18&nbsp;(≤&nbsp;$2.83)&nbsp;3&nbsp;min |
| **Product shot**<br>Cycles, `standard` | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $0.49&nbsp;(≤&nbsp;$0.61)&nbsp;1&nbsp;min<br>$1.17&nbsp;(≤&nbsp;$1.64)&nbsp;2&nbsp;min<br>$1.75&nbsp;(≤&nbsp;$2.26)&nbsp;3&nbsp;min | $0.80&nbsp;(≤&nbsp;$1.11)&nbsp;2&nbsp;min<br>$1.93&nbsp;(≤&nbsp;$2.31)&nbsp;2&nbsp;min<br>$3.62&nbsp;(≤&nbsp;$4.57)&nbsp;3&nbsp;min | $2.75&nbsp;(≤&nbsp;$3.27)&nbsp;2&nbsp;min<br>$6.35&nbsp;(≤&nbsp;$7.31)&nbsp;5&nbsp;min<br>$12&nbsp;(≤&nbsp;$14)&nbsp;7&nbsp;min |
| **Photoreal interior**<br>Cycles, `standard` | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $1.41&nbsp;(≤&nbsp;$1.97)&nbsp;2&nbsp;min<br>$3.34&nbsp;(≤&nbsp;$4.09)&nbsp;3&nbsp;min<br>$5.66&nbsp;(≤&nbsp;$6.90)&nbsp;4&nbsp;min | $2.31&nbsp;(≤&nbsp;$2.99)&nbsp;3&nbsp;min<br>$5.78&nbsp;(≤&nbsp;$7.01)&nbsp;4&nbsp;min<br>$11&nbsp;(≤&nbsp;$13)&nbsp;6&nbsp;min | $7.03&nbsp;(≤&nbsp;$8.09)&nbsp;6&nbsp;min<br>$19&nbsp;(≤&nbsp;$22)&nbsp;12&nbsp;min<br>$35&nbsp;(≤&nbsp;$41)&nbsp;23&nbsp;min |
| **Fog, moving lights**<br>Cycles, `high` | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $4.06&nbsp;(≤&nbsp;$4.82)&nbsp;4&nbsp;min<br>$10&nbsp;(≤&nbsp;$12)&nbsp;7&nbsp;min<br>$19&nbsp;(≤&nbsp;$23)&nbsp;10&nbsp;min | $7.70&nbsp;(≤&nbsp;$9.24)&nbsp;7&nbsp;min<br>$21&nbsp;(≤&nbsp;$24)&nbsp;11&nbsp;min<br>$39&nbsp;(≤&nbsp;$47)&nbsp;21&nbsp;min | $27&nbsp;(≤&nbsp;$34)&nbsp;18&nbsp;min<br>$75&nbsp;(≤&nbsp;$93)&nbsp;41&nbsp;min<br>$146&nbsp;(≤&nbsp;$184)&nbsp;80&nbsp;min |
<!-- /cost-table -->

- 480p, 10 s / 30 s *(extrapolated)*: motion graphics $0.05 / $0.10, social ad $0.12 / $0.22, product $0.19 / $0.43, interior $0.59 / $1.42, fog $1.73 / $4.82.
- Fog at `standard` costs about a quarter of `high`, an interior at `high` about four times more: these scenes need samples to stop flickering
  ([presets](optimization.md#presets)).
- A vertical 1080 x 1920 costs the same as 1920 x 1080. 1:1 cut out of 16:9 is free ([formats](film.md#several-aspect-ratios)).
- The balance values one minute of your time at $0.50 (`--time-value`). `--budget` finds the fastest fleet under a price, `--deadline` the cheapest under a time. `render` refuses a `--budget` that no fleet meets.

The fleets behind the 30 s lines. `estimate` lists all the others, down to one small GPU:

<!-- fleet-table -->
| 30 s of video | 720p | 1080p | 4K |
|---|---|---|---|
| Motion graphics | 2 x rtx-pro-6000 (4 Blenders each) | 4 x rtx-pro-6000 (4 Blenders each), coordinator on cpu-performance | 4 x rtx-pro-6000 (4 Blenders each), coordinator on cpu-performance |
| Social ad | 5 x rtx-pro-6000 (3 Blenders each) | 6 x rtx-pro-6000 (3 Blenders each) | 8 x rtx-pro-6000 (3 Blenders each), coordinator on cpu-performance |
| Product shot | 12 x rtx-pro-6000 | 14 x rtx-pro-6000 | 2 x l40sx1 + 24 x rtx-pro-6000 |
| Photoreal interior | 24 x rtx-pro-6000 | 2 x l40sx1 + 28 x rtx-pro-6000 | 2 x l40sx1 + 32 x rtx-pro-6000 |
| Fog, moving lights | 32 x rtx-pro-6000 | 40 x rtx-pro-6000 | 40 x rtx-pro-6000 |
<!-- /fleet-table -->

### Measured or extrapolated

| | |
|---|---|
| **Measured** (2026-12-23/24) | Seconds per frame. At 480p, 720p, 1080p and 4K: product and interior on RTX PRO 6000 and L4, motion graphics on several GPUs. At 1080p only: fog on RTX PRO 6000 and L4, the social ad on a T4 (the 10 shots of [SOLZU](../examples/films/social-ad/README.md)). Price list, billing rule, start times, CPU time of post |
| **Extrapolated** | Fog and the social ad in other sizes than 1080p: a frame is a fixed part plus a part that grows with the pixels ([error](hardware.md#from-480p-to-4k): 5 to 15%). Other GPUs: relative speeds of [hardware.md](hardware.md), about 20% error. Fleet, price and time: the planner behind `hf blender estimate`, on data of our own scenes |
| **Not included** | Making the scene: stills, previews, estimates, versions that you throw away. See below |

"Interior" can mean 6 s or 60 s per frame. The table gives the order of magnitude; the estimate gives the price.

### Checked against real runs

The same method, from the tables of seconds per frame alone, against finished runs. It never sees what the run's own estimate measured.
Those with a preset or a size in their name were made at the settings of the table. How-it-works is a film that has nothing to do with our benchmarks.

<!-- check-table -->
| Real run | Frames | Fleet | Table method | Actual | Price error | Time error |
|---|---|---|---|---|---|---|
| motion_graphics, EEVEE | 115 | 5 x t4-small | 45s, $0.04 (≤ $0.07) | 42s, $0.03 | -23% | -6% |
| motion_graphics, EEVEE | 240 | 3 x rtx-pro-6000 (4 Blenders each) | 38s, $0.16 (≤ $0.29) | 41s, $0.28 | +68% | +8% |
| isometric_room | 115 | 6 x rtx-pro-6000 | 49s, $0.39 (≤ $0.58) | 47s, $0.28 | -29% | -4% |
| product | 115 | 3 x l40sx1 | 1m57s, $0.18 (≤ $0.25) | 2m04s, $0.21 | +17% | +5% |
| product | 120 | 1 x rtx-pro-6000 | 3m01s, $0.19 (≤ $0.20) | 2m55s, $0.18 | -1% | -3% |
| forest_or_city | 115 | 8 x rtx-pro-6000 | 2m20s, $1.10 (≤ $1.35) | 2m35s, $1.10 | +0% | +10% |
| glass_caustics | 115 | 5 x rtx-pro-6000 | 3m30s, $0.97 (≤ $1.21) | 3m36s, $0.92 | -5% | +3% |
| interior | 115 | 8 x rtx-pro-6000 | 4m38s, $1.94 (≤ $2.31) | 4m44s, $1.84 | -5% | +2% |
| motion_graphics, EEVEE, 720p | 900 | 1 x rtx-pro-6000 (4 Blenders each) | 1m45s, $0.11 (≤ $0.15) | 1m40s, $0.14 | +28% | -5% |
| product, `standard`, 1080p | 300 | 4 x rtx-pro-6000 | 2m46s, $0.61 (≤ $0.77) | 3m09s, $0.55 | -9% | +14% |
| interior, `standard`, 720p | 300 | 5 x rtx-pro-6000 | 3m32s, $0.97 (≤ $1.21) | 3m32s, $0.92 | -5% | +0% |
| product, `standard`, 4K | 90 | 4 x rtx-pro-6000 | 3m27s, $0.74 (≤ $0.87) | 3m45s, $0.74 | +0% | +9% |
| how-it-works, a whole film, EEVEE, 1080p | 1135 | 1 x rtx-pro-6000 (4 Blenders each) | 2m14s, $0.14 (≤ $0.15) | 2m52s, $0.18 | +32% | +28% |
| product, `standard`, 720p | 300 | 2 x rtx-pro-6000 | 2m28s, $0.29 (≤ $0.39) | 2m54s, $0.28 | -4% | +17% |
| motion_graphics, EEVEE, 4K | 300 | 1 x rtx-pro-6000 (4 Blenders each) | 2m13s, $0.11 (≤ $0.15) | 2m14s, $0.14 | +24% | +0% |
| how-it-works, a whole film, EEVEE, 720p | 1135 | 10 x t4-small (2 Blenders each) | 1m32s, $0.13 (≤ $0.14) | 2m34s, $0.12 | -10% | +68% |
| how-it-works, a whole film, EEVEE, 480p | 1170 | 10 x t4-small | 1m34s, $0.13 (≤ $0.14) | 1m57s, $0.13 | +4% | +24% |
| SOLZU, a whole film in 3 formats, EEVEE, 720p | 771 | 20 x t4-small | 2m07s, $0.27 (≤ $0.35) | 2m23s, $0.36 | +35% | +12% |
<!-- /check-table -->

16 of the 18 cost less than their "usually under". The Cycles runs at our presets were within 9% of the price, and up to 17% longer. Small EEVEE runs are off by more, in dollars by cents:
a job that crosses a clock minute pays one more. The planner itself, fed by a real estimate, is checked on 36 runs by [`benchmarks/estimates.py`](../benchmarks/estimates.py):
All 36 stayed under both upper figures. Some of these runs also served to tune the planner, so this is not an independent test. A later film,
[Paper Plane](../examples/films/paper-plane/README.md#real-numbers), stayed under its price in 3 renders of 3, but exceeded its time in 2 of 3 (by 2 and 5%).
The nine films [below](#720p-1080p-or-4k) are independent: against the plan printed at launch, 8 stayed under the price (the other cost 17% more) and 6 within the time (the others took 8 to 15% longer).
So the upper figures were raised on 25 December 2026, by 5% in price and 20% in time; the counts of the nine films are those before it. Against the quote of the `estimate` before it, 7 of 9 in price: short jobs at small sizes are where one more minute weighs most.

Make this page again: `PYTHONPATH=src python3 benchmarks/cost_table.py --write` (1 minute, no job).

## 720p, 1080p or 4K?

**Heavy Cycles films: render 720p first.** It is a finished film, good enough for a feed, a phone or an approval, for about half the price of 1080p.
**Light EEVEE films: render 1080p at once.** The saving is a few cents or nothing: each job pays its start and whole clock minutes, whatever the size.

Whole films, 2026-12-24, real bills without the probe ([data](../benchmarks/data/lowres_films.json)). The 1080p ones are earlier renders of the same films, with other fleets:

| Film | 480p | 720p | 1080p | 4K | 720p instead of 1080p |
|---|---|---|---|---|---|
| Space museum, 15 s, Cycles `standard` | $0.28, 2m46 | $0.55, 2m49 | $0.92, 3m12 | $2.94, 8m14 | **-40%** |
| Paper Plane, 40 s, Cycles | | $3.49, 8m55 | $6.20, 13m37 | | **-44%** |
| SOLZU, 14 s, 3 formats, Cycles | | $0.46, 2m36 | $1.47, 5m27 | | **-69%**, part of it from several Blenders per GPU |
| Film of `film init`, 10 s, Cycles | | $0.18, 1m44 | $0.37, 1m50 | | **-50%** |
| How it works, 39 s, EEVEE | $0.13, 1m57 | $0.12, 2m34 | $0.18, 2m52 | | -37%, 7 cents |
| SOLZU, 3 formats, EEVEE | | $0.36, 2m23 | $0.30, 6m44; $0.38, 3m06 | | **none** |

- A frame in 720p takes 0.45 to 0.5 of the time of 1080p in Cycles, 0.6 to 0.75 in EEVEE and in forests, whose cost is not in the pixels. 4K takes 3.6 to 4.6 times 1080p in Cycles, about 3 in EEVEE.
- 480p saved half on the museum, and nothing on How it works. Keep it for tests of heavy scenes.
- 720p with the same preset flickers more. In interiors, fog and forests take the next preset, or 1080p: then most of the saving is gone ([why](optimization.md#smaller-pictures)).

### Proof, then commit

```bash
hf blender film render my-film --resolution 720p --max-usd 1     # my-film/out/720p/film.mp4
hf blender film render my-film --resolution 4k --max-usd 4       # my-film/out/4k/film.mp4
```

The first command ends with the price of the larger sizes, computed from its own frames: no new measurement. On the space museum *(all measured)*:

| | Announced | Real |
|---|---|---|
| Estimate, 5 frames per shot | | $0.14 |
| Proof, 720p | $0.45 (≤ $0.55), 2m35s | $0.55, 2m49s |
| Final, 4K, priced from the proof alone | $2.80 (≤ $3.21), 7m02s (≤ 8m20s) | $2.94, 8m14s |

- The proof cost 19% of the 4K final, 23% with its estimate. It pays for itself when it avoids one bad 4K render in four or five.
- **No frame is shared**: 4K renders everything again. A proof before a 1080p final costs about half of it: go straight to 1080p, unless you doubt the film.
- The proof looks like the final: same light, bloom, motion blur and layout in the frames that we compared. Small differences: stars and other tiny points are a little larger, noise is stronger, and letters round to whole pixels, so
  text is about 2% wider in 720p (4% in 480p) and a line at the limit can break elsewhere.
- `estimate` shows 720p, 1080p and 4K side by side from one measurement. For a scene or a `.blend`: `--size 1280x720`.

## What `--max-usd` does

It is the limit of **one `render` command**, not of the project:

- Refused before any render: an estimate whose "usually under" is above the cap or, without an estimate, a fleet that costs more only to start.
- Counted in it: the GPU jobs, the coordinator, the post-production, and the frames that this command measures first because the scene changed.
- Not counted: earlier `estimate`, `still` and `preview` commands, and earlier renders. `hf blender costs <project>` adds everything up.
- The run stops before the clock minute that could cross the cap, and keeps the price of the post-production in reserve. So it can stop well below. Finished frames are saved.
- After a stop (by the cap or `hf blender stop`), the same command renders only the frames that are missing, **with a new full cap**: twice `--max-usd 1` can cost $2.

Measured on 2026-12-24: 4 RTX PRO 6000 with a cap of $0.80 were billed $0.735, 10 T4 with a cap of $0.30 $0.291.
**It is not absolute**: a GPU that arrives just before the end of a clock minute can cost one minute more than counted ($0.046 for an RTX PRO 6000).

Tried on a T4 with a scene that was too heavy: `--max-usd 0.02` stopped at $0.007 with 6 frames of 240 saved, and $0.007 was billed. The same command again was refused: the
rest was now known to cost up to $0.16. The dollars come from the clock and the price list: the Jobs API has the final word.

## A whole project

The final render is the smaller part. Real bills, everything included:

| Project | Last final render | All | What the rest was |
|---|---|---|---|
| [Film of `film init`](../src/hf_blender/film/templates/totem), used as it is | $0.37 | **$0.42** | preview $0.01, two stills $0.01, estimate $0.02 |
| [Five loops](../examples/loops/README.md) | $0.96 for the five | **$2.11** | earlier renders $0.66, 27 stills $0.23, simulations $0.14, estimates $0.12 |
| [SOLZU](../examples/films/social-ad/README.md), 14 s, 3 formats, 2 engines | $1.47 (Cycles) | **$10.89** | 6 other renders $4.24, 26 looks at stills $3.60, estimates $1.03, animatic $0.55 |
| [How it works](../examples/films/how-it-works/README.md), 39 s with a voice, EEVEE | $0.18 | **$1.70** | 5 other renders $0.89, estimates $0.53, stills $0.07, animatic $0.03 |
| [Paper Plane](../examples/films/paper-plane/README.md), 40 s in 1080p, 24 fps, 7 worlds, Cycles | about $6.20 | **$22.28** | 3 other renders $9.82, 34 looks at stills $2.90, motion tests $1.84, estimates $1.53 |

So multiply a final render by 2 for a simple piece, by 4 to 10 for one that you polish: when the final is cheap, everything around it weighs more.

## Spend less

1. **Send a [draft of the whole film](draft.md) before any full-price render**: order, rhythm, words, music and framing are settled while they cost little. After that, a change pays for its shots only.
2. **Judge stills, not renders.** One or two pictures cost $0.007 to $0.014 on a T4, and take 20 to 60 s. The same on an RTX PRO 6000: $0.05 to $0.09.
3. **Fix timing in the draft, not in the final.** Its older form, the animatic, of the first film cost $0.013 (10 s of film, 3 light shots). Heavy scenes cost more: $0.92 for our paper plane on RTX PRO 6000.
4. **Finish text, grade and music for almost nothing.** They render no frame: 64 s and $0.001 for a 25 s film.
   `--fast` takes a larger CPU when the film is long: 56 s and $0.063 for one of 39 s.
5. **Change one shot at a time.** The other ones are reused.
6. **720p for a feed, a phone or an approval** of a heavy scene: about half of 1080p. For a 1080p file, lower the samples and not the size, never below what stops the flicker: [optimization.md](optimization.md).
7. **Do not split small work.** Each job pays the clock minutes that it touches: 620 frames of SOLZU cost as much as 840.
8. **EEVEE on a T4** for flat or stylised films: SOLZU cost $0.16 in EEVEE and $0.77 in Cycles for the vertical version, with faked drops and painted reflections. For metal, glass, interiors and forests it is not a saving
   but another, worse picture.
9. **Do not render on CPUs to save money.** A `cpu-upgrade` costs $0.03/h, but 10 s of a product shot cost $0.34 on 99 of them (11 min), against $0.20 on one L4 (14 min) and $0.37 on two RTX PRO 6000 (3 min) ([measured](hardware.md#rendering-on-cpus)).
10. **Set `--max-usd`** on every render ([what it covers](#what---max-usd-does)), and end with `hf blender status`: it must say that nothing is running.

Finished? `hf blender clean my-film --dry-run`, or the [studio](https://wauplin-hf-blender-studio.static.hf.space), says how much space the frames take and what rendering them again would cost.
`hf blender costs` reads the real bills back, per project; `hf blender costs my-film` per run.

## What is billed

- Every clock minute that a job touches, even for one second. Waiting in the queue is free. ([Measured](platform.md#billing-whole-clock-minutes).)
- The coordinator: $0.03/h. When the post-production is heavy (4K), a larger CPU at $1 to $1.90/h, if the time it saves is worth it.
- Storage of the bucket: see [your plan](https://huggingface.co/docs/hub/storage-limits). The frames of old versions stay until you delete them.
