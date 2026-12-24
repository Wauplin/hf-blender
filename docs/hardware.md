# Which GPU, and how many

Everything here was **measured on 2026-12-23** with Blender 5.2.6 LTS, unless marked *(extrapolated)*. 1920x1080. Seven [benchmark scenes](../benchmarks/scenes/README.md) in Cycles (OptiX,
noise threshold 0.02, denoiser on the GPU) and five in EEVEE (64 samples, raytracing on). Prices are those of `hf jobs hardware` on that day. `hf blender estimate` applies all of this to
your scene: prefer it to these tables.
This page is about finals. For a first draft in 480p, other machines win, CPUs included: [draft.md](draft.md).

## Decide

A 5 s shot (120 frames), time from launch to video. *(Extrapolated by the planner from measured seconds per frame; ten real runs below check it.)*

| Your scene, seconds per frame on an L4 | Cheapest | Balanced | Fastest |
|---|---|---|---|
| **Simple**, under 1.5 s: EEVEE, flat or emissive looks | 1 x `t4-small` or `l4x1`: 2-3 min, $0.02-0.04 | 5 x `t4-small` or 5-8 x `l4x1`: 45 s, $0.03-0.12 | 14 x `rtx-pro-6000`: 28 s, $0.60 |
| **Medium**, 2 to 5 s: Cycles product, room | 1-2 x `l4x1`: 5-7 min, $0.11-0.13 | 6 x `l4x1` or 3 x `l40sx1`: 1m40s, $0.16-0.18 | 20 x `rtx-pro-6000`: 33 s, $0.90 |
| **Heavy**, 20 to 100 s: glass, interiors, fog | 1 x `l4x1` (glass) or `l40sx1`: about 1 h, $0.77-1.74 | 5-10 x `rtx-pro-6000`: 4-5 min, $0.92-2.30 | 30 x `rtx-pro-6000`: 1-2 min, $2.40-3.80 |
| **Many instances** (48,000 trees) in Cycles | 1 x `l4x1`: 44 min, $0.60 | 5 x `rtx-pro-6000`: 3m40s, $0.92 | 30 x `rtx-pro-6000`: 1 min, $2.40 |

Rules:

1. **Under 1 s per frame, take cheap GPUs.** Every frame has about 0.3 s of overhead that no GPU shortens, so an `rtx-pro-6000` is only 1.3 to 2.3 times faster than an L4 there.
2. **Above 5 s per frame, take `rtx-pro-6000`**: 2.8 to 4.6 times an L4 at 3.4 times the price, and the only fast GPU that comes in numbers (37 at once). `l40sx1` costs 10 to 17% less per frame on `interior` and `volumetrics`, 9% more on `glass_caustics`, and rarely gives more than 5.
3. **Never**: `a100-large`, `h200` (no RT cores: slower than an L40S at 1.4 to 2.8 times its price), `a10g-large` (same speed as `a10g-small`, 50% dearer; only faster with many instances), `t4-medium` (same as `t4-small`; 8% faster with many instances).
4. **Memory did not decide anything**: the seven scenes used 1.3 to 6.3 GB. With large textures, compare the VRAM of the probe with the card: T4 16 GB, L4 and A10G 24, L40S 48, RTX PRO 96.
5. **Read the probe**: `half_size_ratio` near 0.28 = all GPU work, choose by GPU speed. Above 0.5 in Cycles = the scene update on the CPU dominates: choose by CPU
   (`rtx-pro-6000` 1.9, `a10g-large` 1.2, `l4x1` and `l40sx1` 1, `t4-medium` 0.7, `a10g-small` 0.55, `t4-small` 0.5).
6. **Jobs or minutes**: double the GPUs while each still has 2 minutes of rendering. Each extra GPU costs about one more billed minute.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/hardware-choice-dark.png"><img alt="Dollars per 1000 frames against seconds per frame, for a simple, a medium and a heavy scene" src="img/hardware-choice-light.png"></picture>

## Seconds per frame

Median of 4 to 24 frames spread over the shot, the same frames on every GPU, one Blender per GPU. In brackets: dollars per 1000 frames, without start or minute rounding.

| Cycles | t4-small $0.40/h | l4x1 $0.80 | a10g-small $1.00 | l40sx1 $1.80 | rtx-pro-6000 $2.75 |
|---|---|---|---|---|---|
| motion_graphics (16 samples) | 0.96 ($0.11) | 0.49 ($0.11) | 0.58 ($0.17) | 0.37 ($0.20) | 0.33 ($0.26) |
| isometric_room (192) | 8.4 ($0.94) | 3.4 ($0.76) | 3.4 ($0.96) | 1.5 ($0.74) | 1.25 ($0.93) |
| product (128) | 10.0 ($1.12) | 4.3 ($0.96) | 4.1 ($1.15) | 1.7 ($0.86) | 1.35 ($1.04) |
| forest_or_city (128) | 50 ($5.61) | 21.6 ($4.81) | 26.3 ($7.32) | 12.5 ($6.28) | 7.8 ($5.94) |
| glass_caustics (1024) | 69 ($7.66) | 28.7 ($6.34) | 30.8 ($8.50) | 13.5 ($6.72) | 8.1 ($6.14) |
| interior (384) | 173 ($19.3) | 72 ($15.9) | 53 ($14.7) | 21.7 ($10.8) | 17.1 ($13.0) |
| volumetrics (512) | 265 ($29.5) | 94 ($20.9) | 75 ($20.9) | 28.3 ($14.2) | 20.6 ($15.8) |

| EEVEE | t4-small | l4x1 | a10g-small | l40sx1 | rtx-pro-6000 |
|---|---|---|---|---|---|
| motion_graphics | 0.78 ($0.09) | 0.48 ($0.11) | 0.56 ($0.16) | 0.41 ($0.21) | 0.35 ($0.28) |
| isometric_room | 1.40 ($0.15) | 0.74 ($0.17) | 0.83 ($0.23) | 0.55 ($0.27) | 0.44 ($0.34) |
| product | 2.5 ($0.28) | 1.18 ($0.26) | 1.06 ($0.30) | 0.64 ($0.32) | 0.55 ($0.43) |
| volumetrics | 5.6 ($0.64) | 2.8 ($0.62) | 2.4 ($0.65) | 1.36 ($0.68) | 1.19 ($0.91) |
| forest_or_city | 59 ($6.53) | 31.5 ($7.03) | 22.7 ($6.30) | 16.9 ($8.43) | 8.7 ($6.71) |

- EEVEE (64 samples) against Cycles **at these sample counts**; with 32 samples and a denoiser, Cycles costs about the same in 4 of 6 scenes on an RTX PRO 6000
  ([optimization.md](optimization.md#eevee-or-cycles)): EEVEE is 17 to 47 times faster on `volumetrics`, 2.5 to 6 on `product` and `isometric_room`, about equal on `motion_graphics` and `forest_or_city`. Not measured on `interior` and `glass_caustics`: wrong look.
- The p90 of a frame is within 10% of its median (motion_graphics: 22%, `h200`: 20%). The first frame of a worker takes 0.5 to 6 s more, opening the `.blend` 0.1 to 3 s.
- GPU use on `rtx-pro-6000`: 15 to 54% on the simple scenes, over 90% on the heavy ones. RAM: 1 to 2.6 GB, 6 GB for `forest_or_city`. Memory per card in the raw data.
- `a100-large`: product 5.1 s, EEVEE motion 0.59 s. `h200`: 3.3 s and 1.09 s. Two cells each.
- **CPUs** cost 13 to 40 times less per hour than a T4, and a frame there costs about the same or more: [below](#rendering-on-cpus).

**From one GPU to another.** One speed factor per GPU predicts the time on another GPU with 30% error (rms, Cycles; 27% EEVEE) on scenes it was not fitted on, up to 2.9 times wrong. The planner instead splits a frame
in overhead (0.24 to 0.39 s at 1080p) + scene update (CPU) + GPU work: 20% and 17%. The numbers are in [`hardware.json`](../src/hf_blender/data/hardware.json). To do better, probe the GPU that you will use: `--probe rtx-pro-6000`.

## Scaling laws

Three frames each on `rtx-pro-6000` and `l4x1`. Exponents of `time ~ pixels^a` from 640x360 to 1440p and `time ~ samples^b` from 1/16 to 2 times the scene's own count, with the standard error of the fit.

| | a, rtx-pro-6000 | a, l4x1 | b, rtx-pro-6000 | b, l4x1 | 1440p / 1080p | half the samples |
|---|---|---|---|---|---|---|
| interior | 0.94 ± 0.01 | | 0.87 ± 0.02 | | x1.75 | x0.53 |
| volumetrics | 0.88 ± 0.03 | | 0.70 ± 0.05 | | x1.72 | x0.62 |
| glass_caustics | 0.84 ± 0.03 | 0.97 ± 0.01 | 0.73 ± 0.02 | 0.77 ± 0.01 | x1.70 | x0.58 |
| product | 0.82 ± 0.04 | 0.96 ± 0.01 | 0.42 ± 0.04 | 0.57 ± 0.05 | x1.78 | x0.75 |
| isometric_room | 0.77 ± 0.05 | 0.93 ± 0.02 | 0.43 ± 0.06 | 0.58 ± 0.01 | x1.78 | x0.66 |
| motion_graphics | 0.56 ± 0.08 | 0.63 ± 0.08 | 0 | 0.07 ± 0.07 | x1.7 | x0.85 |
| forest_or_city | 0.27 ± 0.05 | 0.41 ± 0.06 | 0.17 ± 0.02 | 0.27 ± 0.02 | x1.34 | x0.89 |
| EEVEE, 4 scenes | 0.37 to 0.40 | 0.36 to 0.60 | 0.10 to 0.40 | 0.12 to 0.55 | x1.3 to 1.55 | x0.66 to 0.85 |

- These are not true power laws: time is a constant plus a part proportional to the pixels, so the exponent grows with the size. **Above 720p, Cycles time follows the pixel count** (1.78 times the pixels: 1.7 to 1.9 times the time).
- Vertical 1080x1920 costs the same as 1920x1080 within 14%, except when it crops the expensive part (glass: 0.74).
- On these scenes, with their high sample counts, the **noise threshold** is the stronger lever (with our presets, set the samples instead: [optimization.md](optimization.md#samples-and-noise)): 0.05 instead of 0.02 takes 0.30 to 0.65 of the time, 0.1 takes 0.18 to 0.63 (motion and forest: 0.83 to 0.9). 0.01 costs up to 1.3 times. Look at a still before you raise it.
- **4K was slower than it should be.** Above 4.2 megapixels Blender renders in tiles through the disk, whatever `use_auto_tile` says. `cycles.tile_size = 4096` avoids it, for 0.1 to 0.2 GB more VRAM: 3.0 to 1.3 s (motion, rtx-pro-6000),
  6.8 to 4.7 s (room, rtx-pro-6000), 8.0 to 3.8 s and 38 to 33 s (same scenes, T4). `hf blender` now sets it; our 4K run took 4.5 s per frame for the room.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/hardware-scaling-dark.png"><img alt="Time of a frame against picture size and samples" src="img/hardware-scaling-light.png"></picture>

## From 480p to 4K

Seconds per frame on `rtx-pro-6000` with our `standard` preset (3 to 5 frames, one Blender, [`lowres_sizes.json`](../benchmarks/data/lowres_sizes.json) has all GPUs):

| | 480p | 720p | 1080p | 4K | 720p / 1080p | 4K / 1080p |
|---|---|---|---|---|---|---|
| product | 0.41 | 0.84 | 1.76 | 7.45 | 0.48 | 4.2 |
| isometric_room | 0.27 | 0.52 | 1.07 | 4.60 | 0.49 | 4.3 |
| glass_caustics | 0.39 | 0.83 | 1.77 | 7.51 | 0.47 | 4.2 |
| interior | 1.66 | 3.13 | 6.43 | 24.5 | 0.49 | 3.8 |
| volumetrics | 2.34 | 4.03 | 7.85 | 28.4 | 0.51 | 3.6 |
| forest_or_city | 5.67 | 6.63 | 9.15 | 21.6 | 0.72 | 2.4 |
| motion_graphics, EEVEE | 0.18 | 0.23 | 0.31 | 0.98 | 0.74 | 3.2 |
| product, EEVEE | 0.27 | 0.38 | 0.56 | 1.68 | 0.68 | 3.0 |

- **One size predicts the others**: a fixed part plus a part per pixel, from the frame and its half-size ratio that every estimate measures. Error (rms): Cycles 720p to 1080p 5%, 720p to 4K 14%; EEVEE 13% and 15%.
  This is how `estimate` shows three sizes, and `render` the price of the next one.
- **Small pictures do not call for more Blenders per GPU.** We expected 6 to 8 at 480p; the CPU is the limit, not the GPU. Four remain right on `l40sx1` and `rtx-pro-6000` (6 to 8 add 10 to 30% at best, in EEVEE), two on `t4-small`
  and `a10g-small`, one or two for Cycles products and rooms.

## How many frames to sample

11 ordinary shots of 120 frames and 3 where the subject leaves the picture on purpose (glass: 1.1 to 8.0 s per frame), every frame timed. Error of the mean frame time from k evenly spaced frames (first and last included), over 400 random parts of 40 to 120 frames of each shot:

| k | 2 | 3 | 4 | **5** | 6 | 8 | 10 | 20 |
|---|---|---|---|---|---|---|---|---|
| ordinary shots, median / p90 | 1.2 / 3.7% | 0.8 / 2.7% | 0.6 / 2.1% | **0.5 / 1.9%** | 0.4 / 1.6% | 0.4 / 1.5% | 0.3 / 1.3% | 0.2 / 0.8% |
| varying shots, median / p90 | 15 / 49% | 5 / 21% | 1.7 / 7.1% | **1.1 / 5.5%** | 0.7 / 2.3% | 0.5 / 1.3% | 0.3 / 1.0% | 0.2 / 0.5% |

Five is the default. Random frames are much worse on varying shots (32% at k = 5, p90). The error that the planner announces is cautious: it covered the truth in 97% of the cases or more at k = 5, for a nominal 80%.
Our shots change smoothly: an effect that starts abruptly needs more samples.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/hardware-sampling-dark.png"><img alt="Error of the estimate against the number of sampled frames" src="img/hardware-sampling-light.png"></picture>

## Rendering on CPUs

**Not worth it.** A small CPU job costs 13 to 40 times less per hour than a T4, but a frame takes at least 18 times longer than on the best GPU. In real renders a single GPU cost 28% and 41% less than the cheapest CPU fleet on a light and a medium scene.
On the scene that suits CPUs best, 99 of them saved 2 cents of 50 and took nearly twice as long. So `estimate` does not propose them.

Measured on 2026-12-24, real frames at both sizes, Cycles with OpenImageDenoise. Dollars per 1000 frames, without start or minute rounding, against the best GPU for that scene (several Blenders on it where that was measured).

Preset `social` (64 samples), 1080p, seconds per frame of one Blender:

| | cpu-basic, 2 vCPU, $0.01/h | cpu-upgrade, 8, $0.03 | cpu-xl, 16, $1.00 | cpu-performance, 32, $1.90 | Best GPU |
|---|---|---|---|---|---|
| motion_graphics | 52 ($0.14) | 35 ($0.29) | 11.2 ($3.11) | 6.6 ($3.46) | `l40sx1` x6 Blenders: 0.57 ($0.12) |
| isometric_room | 167 ($0.47) | 69 ($0.58) | 32 ($8.84) | 15.2 ($8.02) | `l40sx1` x2 Blenders: 0.82 ($0.32) |
| product | 392 ($1.09) | 211 ($1.76) | 70 ($19.41) | 36 ($19.14) | `l40sx1` x4 Blenders: 1.27 ($0.59) |
| glass_caustics | 327 ($0.91) | 119 ($0.99) | 64 ($17.80) | 30 ($15.70) | `l4x1`: 3.4 ($0.75) |
| volumetrics | 1204 ($3.35) | 509 ($4.24) | 200 ($55) | 92 ($48) | `l40sx1`: 5.5 ($2.73) |
| forest_or_city | 1560 ($4.33) | 524 ($4.36) | 274 ($76) | 107 ($57) | `rtx-pro-6000` x4 Blenders: 7.0 ($2.98) |
| interior | over 100 min | 1749 ($14.57) | 795 ($221) | 362 ($191) | `l40sx1`: 3.9 ($1.95) |

Price of a frame on the best CPU, best GPU = 1:

| | 1080p, table settings | 1080p, 64 samples | 1080p, 32 | 720p, table settings | 720p, 64 samples | 720p, 32 |
|---|---|---|---|---|---|---|
| motion_graphics | 1.14 | 1.22 | 1.16 | 0.98 | 1.07 | 1.05 |
| isometric_room | 1.19 | 1.43 | 1.02 | 1.16 | 1.40 | 1.06 |
| product | 1.67 | 1.79 | 1.20 | 1.60 | 1.34 | 1.33 |
| glass_caustics | 1.12 | 1.21 | 1.00 | 1.13 | 1.10 | 1.09 |
| volumetrics | 1.19 | 1.22 | **0.89** | **0.91** | **0.78** | **0.68** |
| forest_or_city | 1.25 | 1.44 | 0.95 | **0.67** | **0.80** | **0.50** |
| interior | not finished | 7.4 | 4.0 | 7.2 | 6.4 | 3.4 |

- Bold: cheaper on a CPU. Only fog and the 48,000 trees, mostly in 720p. There a frame still takes 18 to 160 times longer. Table settings: samples of the [table above](#seconds-per-frame), noise threshold 0.02.
- One to four frames per cell, as many as fit in the time; a comparison uses the same frames on both sides. Over N min: stopped before its first frame. "Not finished": 15 min on `cpu-xl` and `cpu-performance`, 100 min on the two others.
- **`cpu-xl` and `cpu-performance` cost 11 to 36 times more per frame** than the cheaper of the two small ones, for 1.6 to 7 times the speed of `cpu-upgrade`. Never render on them.
- **`cpu-upgrade` seems to share its machine**: the same `product` frames took 103 s in a busy moment and 69 s later, and Blender got 4 to 8 of its 8 cores. `cpu-basic` was steadier.
- **RAM is no limit**: 1.3 to 3.3 GB, 5.4 to 6.7 GB for the forest, one Blender per machine.
- **Levers**: threads beyond the vCPU, two Blenders on `cpu-upgrade` or tiles of 512 px change the price by -20 to +40%. The denoiser takes more than half of a light frame (17.0 s, 7.3 s without).
- **Same picture** as on a GPU: 51 to 59 dB, invisible, where two GPU types give 51 to 64 dB. One exception: where two surfaces touch exactly, the CPU showed the other one, a thin line in `motion_graphics` (37 dB). Do not mix CPUs and GPUs in one shot.
- **EEVEE** on a CPU: 12 to 26 s per frame of motion graphics in 1080p, $0.21 per 1000 frames at best against $0.09 on a T4.

**The whole bill.** The same 240 frames (10 s) with `hf blender render`, preset `social`, from launch to video, dollars billed by the Hub:

| | Cheapest GPU fleet | Usual GPU fleet | 99 x `cpu-basic` | 99 x `cpu-upgrade` |
|---|---|---|---|---|
| motion_graphics, 1080p | 1 x `t4-small`, 2 Blenders: $0.047, 6m02s | 1 x `rtx-pro-6000`, 4 Blenders: $0.138, 1m19s | $0.065, 6m04s | $0.106, 2m43s |
| product, 1080p | 1 x `l4x1`: $0.200, 13m50s | 2 x `rtx-pro-6000`: $0.369, 3m11s | $0.342, 38m03s | $0.337, 11m15s |
| forest_or_city, 720p | 1 x `rtx-pro-6000`, 4 Blenders: $0.504, 9m26s | 4 x `rtx-pro-6000`, 4 Blenders each: $0.736, 3m41s | $0.502, 59m29s | $0.488, 17m20s |

- **Which one is the cheapest?** Light and medium scenes: one small GPU. The forest in 720p: CPUs and one GPU cost the same, within 3%, for a wait of 17 min to 1 h instead of 9 min.
  The advantage of the table above (0.80) is lost to loading, first frames and stragglers. Fog was not rendered as a fleet; at 0.68 to 0.78 per frame it might save a little.
- **With a deadline**, 99 x `cpu-upgrade` fall between our two GPU fleets, in time and in price. For the same time, the planner finds GPUs for less *(calculated, not run)*: 5 x `t4-small` for the light shot, 1m44s and $0.08; 3 x `l40sx1` for the product, 4m20s and $0.23.
- **More CPU machines cost more**: 20 x `cpu-upgrade` made the light shot for $0.065 in 5m46s, 99 for $0.106 in 2m43s. Each one loads the scene, and they slow each other down.
- **All 99 CPU machines started, every time**: half within 9 to 24 s, the last after 25 to 80 s. This is their one advantage: use them when no GPU comes, with `--flavor cpu-upgrade --workers 20`. There is no `estimate` for it: try with `--frames 1-3` first.
- Reproduce: plans `cpu_*` and `gpu_*` of `benchmarks/hardware/plans.py`, then `cpu.py`, `cpu_fleets.py`, `cpu_pictures.py`. Data: `benchmarks/data/cpu_{frames.csv,summary.json,fleets.json,pictures.json}`.

## Several Blenders on one GPU

Frames per second of the whole GPU against one process:

| | t4-small, 2 | a10g-small, 2 | l40sx1, 4 | rtx-pro-6000, 4 |
|---|---|---|---|---|
| EEVEE motion_graphics | x1.62 | x1.41 | x2.83 | x3.40 |
| Cycles motion_graphics | x1.75 | x1.75 | x2.72 | x3.50 |
| EEVEE isometric_room | x1.35 | x1.37 | x2.21 | x2.73 |
| Cycles isometric_room | x0.90 | x0.93 | x0.99 | x1.01 |
| Cycles forest_or_city | x0.90 | x0.93 | x1.16 | x1.45 |

- Worth it **when one process keeps the GPU under about 50% busy**: 2 processes on small GPUs, 4 on `l40sx1` and `rtx-pro-6000` (6 and 8 add little, [also in small sizes](#from-480p-to-4k)). Useless when the GPU is busy. VRAM and RAM add up: up to 25 GB for four `forest_or_city`.
- With four processes, an `rtx-pro-6000` renders EEVEE motion graphics for about $0.07 per 1000 frames, a T4 with two for $0.05: simple scenes become cheap on every GPU.
- `hf blender estimate` tries it on the probed GPU when a frame takes less than 2 s, predicts it for the others from their overhead, CPU and memory (17% rms error on this table), and `hf blender render` applies it:
  `--procs auto` by default, `--procs N` to decide yourself. A process that runs out of memory leaves its frames to the others.
  Without an estimate, each GPU starts with one process and adds others while the frames per second rise by 5% or more.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/hardware-processes-dark.png"><img alt="Throughput against the number of Blender processes on one GPU" src="img/hardware-processes-light.png"></picture>

## Several GPUs in one job

- **One process per GPU scales like separate jobs**: per GPU, `a10g-largex2`, `a10g-largex4` and `rtx-pro-6000x2` rendered each frame in the same time as the single-GPU flavor (within 5%). Letting Blender put all GPUs on one frame wastes them: glass 1.7 to 1.9 times faster with
  2 and 2.6 with 4, room 1.1 to 1.4 with either, motion graphics 1.0.
- **Price per GPU and hour**: `a10g-largex2` $1.50, `a10g-largex4` $1.25, against $1.00 for `a10g-small`. `l40sx4` $2.08 against $1.80. `rtx-pro-6000x2` $2.75, the same.
- **Minutes**: all GPUs of a job share one rounding but it is paid for each of them, so nothing is saved. An `rtx-pro-6000x2` only saves a place in the network group (limit: 99 workers).
- **Supply**: `a10g-largex4` waited 6 min, `l40sx4` never started in 20 min, `rtx-pro-6000x2` waited 5 to 115 s. Use single GPUs.
- EEVEE ignores `CUDA_VISIBLE_DEVICES`: without a Vulkan device chosen in the preferences, every process uses GPU 0 (83% and 0% busy on an `rtx-pro-6000x2`). `hf blender` chooses it, one per process (checked on `a10g-largex2`).

## Jobs against minutes

`cost = price per minute x (render seconds / 60 + N x (start seconds / 60 + 1))`: a worker starts Blender, loads and warms up in 5 to 10 s, and touches one extra clock minute ([why](platform.md#billing-whole-clock-minutes)).
120 frames of `glass_caustics` on `rtx-pro-6000` *(extrapolated by the planner, 5 GPUs checked below)*:

| GPUs | 1 | 2 | 4 | 8 | 16 | 30 |
|---|---|---|---|---|---|---|
| time | 16m27s | 8m35s | 4m33s | 2m31s | 1m31s | 1m04s |
| cost | $0.78 | $0.83 | $0.92 | $1.10 | $1.47 | $2.66 |

**Ten real runs** of `hf blender render`, 120 frames of which 5 came from the probe (`product`, `room` and `forest` were probed on a T4 only):

| Scene | Fleet | Speed | Predicted (p90) | Actual | Predicted (p90) | Actual |
|---|---|---|---|---|---|---|
| motion, EEVEE | 5 x t4-small | measured | 44 s (52) | 42 s | $0.03 (0.07) | $0.03 |
| volumetrics, EEVEE | 4 x a10g-small, 3 came | scaled | 97 s (115) | 117 s | $0.13 (0.20) | $0.17 |
| room | 6 x rtx-pro-6000 | scaled | 49 s (58) | 47 s | $0.41 (0.55) | $0.28 |
| room | 14 x t4-small, 12 came | measured | 105 s (116) | 144 s | $0.21 (0.28) | $0.22 |
| product | 3 x l40sx1, 2 came | scaled | 92 s (126) | 124 s | $0.18 (0.27) | $0.21 |
| product | 4 x l4x1 + 4 x t4-small, 7 came | scaled | 122 s (150) | 124 s | $0.24 (0.24) | $0.22 |
| product | 1 x rtx-pro-6000 | scaled | 172 s (208) | 175 s | $0.18 (0.18) | $0.18 |
| forest | 8 x rtx-pro-6000 | scaled | 146 s (173) | 155 s | $1.10 (1.47) | $1.10 |
| glass | 5 x rtx-pro-6000 | measured | 215 s (229) | 216 s | $0.92 (1.15) | $0.92 |
| interior | 8 x rtx-pro-6000 | measured | 279 s (295) | 284 s | $1.83 (2.20) | $1.84 |

When every GPU came, the time was within 7% of the prediction. **The three large misses (+21 to +37%) are GPUs that did not arrive or came late**, not slow frames. Cost was within 8% in seven runs, and -33 to +26% in small ones, where one clock minute more or less counts.

## Supply

Our own jobs on 2026-12-23 from 23:05 to 23:40 UTC, one account, minutes apart; other hours differ, see also [platform.md](platform.md#jobs-scheduling-and-capacity).

| | t4-small | l4x1 | a10g-small | a10g-large | l40sx1 | rtx-pro-6000 |
|---|---|---|---|---|---|---|
| most at once | 10 | 10 | 10 | 5 | 5 | 37 |
| time in the queue, median / longest | 5 / 140 s | 9 / 148 s | 5 / 12 s | 155 / 221 s | 96 / 183 s | 15 / 203 s |

## Reproduce

`benchmarks/hardware/`: `python3 launch.py <plan>` starts the jobs of a plan of `plans.py` (they read the scenes from a bucket: see `launch.py` to use yours), `collect.py` makes the tables, `analyse.py` the laws and `hardware.json`, `charts.py` the pictures,
`fleets.py` the real runs. Data: `benchmarks/data/hardware_{jobs,blocks,frames}.csv` (one row per job, Blender process group, frame), `hardware_summary.json`, `hardware_fleets.json`.
