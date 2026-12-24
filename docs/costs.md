# What it costs

`hf blender estimate` measures your scene: prefer it to this page, which is for the first conversation, before a scene exists.

## One final render

30 fps, transitions, text and one MP4 included. Each cell: **about (≤ at most) time from launch to video**. "At most" is meant to hold in 9 runs out of 10: [the evidence](#checked-against-real-runs).
At 24 fps, count 20% less.

<!-- cost-table -->
| | | **10 s** | **30 s** | **60 s** |
|---|---|---|---|---|
| **Motion graphics**<br>flat shapes, EEVEE | 720p<br>1080p<br>4K | $0.06&nbsp;(≤&nbsp;$0.08)&nbsp;1&nbsp;min<br>$0.09&nbsp;(≤&nbsp;$0.09)&nbsp;1&nbsp;min<br>$0.09&nbsp;(≤&nbsp;$0.11)&nbsp;2&nbsp;min | $0.13&nbsp;(≤&nbsp;$0.17)&nbsp;1&nbsp;min<br>$0.18&nbsp;(≤&nbsp;$0.18)&nbsp;1&nbsp;min<br>$0.26&nbsp;(≤&nbsp;$0.31)&nbsp;3&nbsp;min | $0.22&nbsp;(≤&nbsp;$0.28)&nbsp;2&nbsp;min<br>$0.28&nbsp;(≤&nbsp;$0.28)&nbsp;2&nbsp;min<br>$0.50&nbsp;(≤&nbsp;$0.55)&nbsp;3&nbsp;min |
| **Social ad**<br>[SOLZU](../examples/films/social-ad), 10 shots, EEVEE | 720p<br>1080p<br>4K | $0.13&nbsp;(≤&nbsp;$0.13)&nbsp;2&nbsp;min<br>$0.15&nbsp;(≤&nbsp;$0.20)&nbsp;2&nbsp;min<br>$0.32&nbsp;(≤&nbsp;$0.38)&nbsp;3&nbsp;min | $0.27&nbsp;(≤&nbsp;$0.28)&nbsp;3&nbsp;min<br>$0.34&nbsp;(≤&nbsp;$0.38)&nbsp;3&nbsp;min<br>$0.94&nbsp;(≤&nbsp;$1.15)&nbsp;4&nbsp;min | $0.44&nbsp;(≤&nbsp;$0.54)&nbsp;4&nbsp;min<br>$0.59&nbsp;(≤&nbsp;$0.67)&nbsp;5&nbsp;min<br>$1.65&nbsp;(≤&nbsp;$1.93)&nbsp;6&nbsp;min |
| **Product shot**<br>Cycles, `standard` | 720p<br>1080p<br>4K | $0.29&nbsp;(≤&nbsp;$0.37)&nbsp;3&nbsp;min<br>$0.61&nbsp;(≤&nbsp;$0.74)&nbsp;3&nbsp;min<br>$1.97&nbsp;(≤&nbsp;$2.20)&nbsp;5&nbsp;min | $0.86&nbsp;(≤&nbsp;$1.10)&nbsp;3&nbsp;min<br>$1.61&nbsp;(≤&nbsp;$1.84)&nbsp;4&nbsp;min<br>$5.22&nbsp;(≤&nbsp;$5.97)&nbsp;11&nbsp;min | $1.44&nbsp;(≤&nbsp;$1.65)&nbsp;5&nbsp;min<br>$2.93&nbsp;(≤&nbsp;$3.21)&nbsp;6&nbsp;min<br>$10&nbsp;(≤&nbsp;$12)&nbsp;14&nbsp;min |
| **Photoreal interior**<br>Cycles, `standard` | 720p<br>1080p<br>4K | $0.92&nbsp;(≤&nbsp;$1.10)&nbsp;3&nbsp;min<br>$1.67&nbsp;(≤&nbsp;$1.93)&nbsp;6&nbsp;min<br>$5.96&nbsp;(≤&nbsp;$6.88)&nbsp;12&nbsp;min | $2.40&nbsp;(≤&nbsp;$2.75)&nbsp;5&nbsp;min<br>$4.64&nbsp;(≤&nbsp;$5.05)&nbsp;10&nbsp;min<br>$18&nbsp;(≤&nbsp;$20)&nbsp;16&nbsp;min | $4.32&nbsp;(≤&nbsp;$5.05)&nbsp;9&nbsp;min<br>$9.11&nbsp;(≤&nbsp;$10)&nbsp;12&nbsp;min<br>$34&nbsp;(≤&nbsp;$39)&nbsp;31&nbsp;min |
| **Fog, moving lights**<br>Cycles, `high` | 720p<br>1080p<br>4K | $3.36&nbsp;(≤&nbsp;$4.04)&nbsp;9&nbsp;min<br>$7.19&nbsp;(≤&nbsp;$8.21)&nbsp;11&nbsp;min<br>$26&nbsp;(≤&nbsp;$31)&nbsp;24&nbsp;min | $9.69&nbsp;(≤&nbsp;$11)&nbsp;13&nbsp;min<br>$20&nbsp;(≤&nbsp;$23)&nbsp;18&nbsp;min<br>$75&nbsp;(≤&nbsp;$87)&nbsp;68&nbsp;min | $19&nbsp;(≤&nbsp;$22)&nbsp;17&nbsp;min<br>$39&nbsp;(≤&nbsp;$43)&nbsp;35&nbsp;min<br>$147&nbsp;(≤&nbsp;$172)&nbsp;2.2&nbsp;h |
<!-- /cost-table -->

- Fog at `standard` costs about a quarter of `high`, an interior at `high` about four times more: these scenes need samples to stop flickering
  ([presets](optimization.md#presets)).
- A vertical 1080 x 1920 costs the same as 1920 x 1080. 1:1 cut out of 16:9 is free ([formats](film.md#several-aspect-ratios)).
- The balance values one minute of your time at $0.10 (`--time-value`). `--budget` finds the fastest fleet under a price, `--deadline` the cheapest under a time. `render` refuses a `--budget` that no fleet meets.

The fleets behind the middle column. `estimate` lists all the others, down to one small GPU:

<!-- fleet-table -->
| 30 s of video | 720p | 1080p | 4K |
|---|---|---|---|
| Motion graphics | 4 x l4x1 (3 Blenders each) + 5 x t4-small | 2 x rtx-pro-6000 (4 Blenders each) | 4 x l4x1 (4 Blenders each) + 5 x t4-small (2 Blenders each), coordinator on cpu-xl |
| Social ad | 14 x t4-small | 14 x t4-small | 5 x rtx-pro-6000 (3 Blenders each) |
| Product shot | 6 x rtx-pro-6000 | 8 x rtx-pro-6000 | 10 x rtx-pro-6000 |
| Photoreal interior | 10 x rtx-pro-6000 | 10 x rtx-pro-6000 | 24 x rtx-pro-6000 |
| Fog, moving lights | 16 x rtx-pro-6000 | 24 x rtx-pro-6000 | 24 x rtx-pro-6000 |
<!-- /fleet-table -->

### Measured or extrapolated

| | |
|---|---|
| **Measured** (2026-12-23/24) | Seconds per frame at 1080p: product and interior on RTX PRO 6000 and L4, fog too, motion graphics on five GPUs, the social ad on a T4 (the 10 shots of [SOLZU](../examples/films/social-ad/README.md)). Price list, billing rule, start times, CPU time of post |
| **Extrapolated** | 720p and 4K: a frame is a fixed part plus a part that grows with the pixels. This gives 720p frames within 4% of 11 measured scenes on average, 22% for the worst. Other GPUs: relative speeds of [hardware.md](hardware.md), about 20% error. Fleet, price and time: the planner behind `hf blender estimate`, on data of our own scenes |
| **Not included** | Making the scene: stills, previews, estimates, versions that you throw away. See below |

"Interior" can mean 6 s or 60 s per frame. The table gives the order of magnitude; the estimate gives the price.

### Checked against real runs

The same method, from the tables of seconds per frame alone, against finished runs. It never sees what the run's own estimate measured.
Four were made for this check, at the settings of the table; the last one is a film that has nothing to do with our benchmarks.

<!-- check-table -->
| Real run | Frames | Fleet | Table method | Actual | Price error | Time error |
|---|---|---|---|---|---|---|
| motion_graphics, EEVEE | 115 | 5 x t4-small | 45s, $0.04 (≤ $0.07) | 42s, $0.03 | -23% | -6% |
| motion_graphics, EEVEE | 240 | 3 x rtx-pro-6000 (4 Blenders each) | 38s, $0.16 (≤ $0.28) | 41s, $0.28 | +68% | +8% |
| isometric_room | 115 | 6 x rtx-pro-6000 | 49s, $0.39 (≤ $0.55) | 47s, $0.28 | -29% | -4% |
| product | 115 | 3 x l40sx1 | 1m57s, $0.18 (≤ $0.24) | 2m04s, $0.21 | +17% | +5% |
| product | 120 | 1 x rtx-pro-6000 | 2m52s, $0.18 (≤ $0.18) | 2m55s, $0.18 | +0% | +2% |
| forest_or_city | 115 | 8 x rtx-pro-6000 | 2m20s, $1.10 (≤ $1.29) | 2m35s, $1.10 | +0% | +10% |
| glass_caustics | 115 | 5 x rtx-pro-6000 | 3m30s, $0.97 (≤ $1.15) | 3m36s, $0.92 | -5% | +3% |
| interior | 115 | 8 x rtx-pro-6000 | 4m38s, $1.94 (≤ $2.20) | 4m44s, $1.84 | -5% | +2% |
| motion_graphics, EEVEE, 720p | 900 | 1 x rtx-pro-6000 (4 Blenders each) | 1m38s, $0.14 (≤ $0.14) | 1m40s, $0.14 | +0% | +2% |
| product, `standard`, 1080p | 300 | 4 x rtx-pro-6000 | 2m47s, $0.61 (≤ $0.74) | 3m09s, $0.55 | -9% | +13% |
| interior, `standard`, 720p | 300 | 5 x rtx-pro-6000 | 3m08s, $0.92 (≤ $0.92) | 3m32s, $0.92 | +0% | +13% |
| product, `standard`, 4K | 90 | 4 x rtx-pro-6000 | 3m11s, $0.74 (≤ $0.74) | 3m45s, $0.74 | +0% | +18% |
| how-it-works, a whole film, EEVEE, 1080p | 1135 | 1 x rtx-pro-6000 (4 Blenders each) | 2m21s, $0.15 (≤ $0.18) | 2m52s, $0.18 | +23% | +22% |
<!-- /check-table -->

Prices of the four runs at our settings were within 9%, their times 2 to 18% longer than predicted. Small runs are off by more, in dollars by cents: a job that crosses
a clock minute pays one more. The planner itself, fed by a real estimate, is checked on 36 runs by [`benchmarks/estimates.py`](../benchmarks/estimates.py):
36 cost less than their "at most", 34 were done within it. Some of these runs also served to tune the planner, so this is not an independent test. A later film,
[Paper Plane](../examples/films/paper-plane/README.md#real-numbers), stayed under its price in 3 renders of 3, but exceeded its time in 2 of 3 (by 2 and 5%).

Make this page again: `PYTHONPATH=src python3 benchmarks/cost_table.py --write` (1 minute, no job).

## What `--max-usd` does

It is the limit of **one `render` command**, not of the project:

- Refused before any render: an estimate whose "at most" is above the cap or, without an estimate, a fleet that costs more only to start.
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

1. **Judge stills, not renders.** One or two pictures cost $0.007 to $0.014 on a T4, and take 20 to 60 s. The same on an RTX PRO 6000: $0.05 to $0.09.
2. **Fix timing in the preview.** The animatic of the first film cost $0.013 (10 s of film, 3 light shots). Heavy scenes cost more: $0.92 for our paper plane on RTX PRO 6000.
3. **Finish text, grade and music for almost nothing.** They render no frame: 64 s and $0.001 for a 25 s film.
   `--fast` takes a larger CPU when the film is long: 56 s and $0.063 for one of 39 s.
4. **Change one shot at a time.** The other ones are reused.
5. **Lower the samples before the size**, and never below what stops the flicker: [optimization.md](optimization.md).
6. **Do not split small work.** Each job pays the clock minutes that it touches: 620 frames of SOLZU cost as much as 840.
7. **EEVEE on a T4** for flat or stylised films: SOLZU cost $0.16 in EEVEE and $0.77 in Cycles for the vertical version, with faked drops and painted reflections. For metal, glass, interiors and forests it is not a saving
   but another, worse picture.
8. **Set `--max-usd`** on every render ([what it covers](#what---max-usd-does)), and end with `hf blender status`: it must say that nothing is running.

`hf blender costs` reads the real bills back, per project; `hf blender costs my-film` per run.

## What is billed

- Every clock minute that a job touches, even for one second. Waiting in the queue is free. ([Measured](platform.md#billing-whole-clock-minutes).)
- The coordinator: $0.03/h. When the post-production is heavy (4K), a larger CPU at $1 to $1.90/h, if the time it saves is worth it.
- Storage of the bucket: see [your plan](https://huggingface.co/docs/hub/storage-limits). The frames of old versions stay until you delete them.
