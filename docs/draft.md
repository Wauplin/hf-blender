# The first draft: which look, which machines

**A 90 s film of 12 shots becomes a watchable 480p draft, with text and sound, in 1m41s for $0.11.** Look `cycles` (4 samples, direct light, denoised), 8 x `l4x1`, all 24 pictures per second.
**CPU jobs can replace the GPUs**: the same film took 2m45s for $0.10 on 98 x `cpu-upgrade`. They come when no GPU does, and they are much cheaper for scenes with thousands of instances.

Measured on 2026-12-24 with Blender 5.2.6 LTS and the seven [benchmark scenes](../benchmarks/scenes/README.md), 640x360 and 854x480. For the final render, read [hardware.md](hardware.md).

## Whole films

Real runs of `hf blender film draft` in 480p, one each, from launch to the video in the bucket, dollars billed. 12 shots from six of the scenes (not the forest), titles, captions, crossfades, composed music.
Frames go to the bucket and a `cpu-upgrade` job assembles them: it is in every time and every price.

| Fleet | 10 s film | 30 s film | 90 s film |
|---|---|---|---|
| **`l4x1`, one per 250 frames** (3 Blenders each) | 2 jobs: 1m19s, $0.041 | 3 jobs: 1m37s, $0.042 | 8 jobs: 1m41s, $0.108 |
| `t4-small` x 10 | not run | 1m24s, $0.134 | 1m45s, $0.128 (12 pictures/s) |
| `rtx-pro-6000` x 3 (4 Blenders each) | not run | 1m16s, $0.276 | 1m28s, $0.139 (12 pictures/s) |
| `cpu-upgrade`, look `cycles-fast` | 16 jobs: 1m25s, $0.009 (12 pictures/s) | 48 jobs: 1m59s, $0.049 | 98 jobs: 2m45s, $0.100 |

- **34 to 48 s pass before the first frame**, whatever the fleet, when its machines come at once: sending the files, starting the assembly job, then the workers. This is why a 90 s film takes hardly longer than a 10 s one.
- **More GPUs buy little**: 6 x `l4x1` made the 30 s film in 1m06s for $0.148. A faster GPU neither: 3 x `rtx-pro-6000` won 21 s on 3 x `l4x1`, for 6 times the price.
- **The queue decides more than the hardware**: 3 of our 9 `l4x1` fleets waited 86 to 91 s for their GPUs. One run per cell: read differences under 20 s as noise.
- **Assembly**: 9 to 20 s after the last frame. With all frames there, 30 s of 480p take 24 s on `cpu-basic`, 23 on `cpu-upgrade`, 26 on `cpu-xl`; 90 s take 59, 45 and 41 s. Composing the music is one process,
  so more cores do not help: `cpu-upgrade`, at $0.0005 per minute.

## Can CPUs do it?

Seconds per 480p frame, one Blender, and dollars per 1000 frames without start or rounding:

| Look `cycles` | cpu-basic | cpu-upgrade | cpu-xl | t4-small | l4x1 | a10g-small | l40sx1 | rtx-pro-6000 |
|---|---|---|---|---|---|---|---|---|
| motion_graphics | 1.32 ($0.004) | 0.45 ($0.004) | 0.27 ($0.075) | 0.27 ($0.030) | 0.15 ($0.032) | 0.20 ($0.055) | 0.14 ($0.070) | 0.11 ($0.087) |
| isometric_room | 2.50 ($0.007) | 0.57 ($0.005) | 0.30 ($0.084) | 0.16 ($0.018) | 0.08 ($0.018) | 0.11 ($0.029) | 0.08 ($0.038) | 0.07 ($0.052) |
| product | 6.4 ($0.018) | 1.11 ($0.009) | | 0.21 ($0.023) | 0.11 ($0.025) | 0.14 ($0.039) | 0.10 ($0.048) | 0.10 ($0.074) |
| glass_caustics | 5.5 ($0.015) | 1.09 ($0.009) | | 0.20 ($0.022) | 0.10 ($0.022) | 0.13 ($0.035) | 0.08 ($0.039) | 0.07 ($0.053) |
| volumetrics, fog removed | 4.5 ($0.013) | 1.24 ($0.010) | | 0.94 ($0.104) | 0.39 ($0.086) | 0.64 ($0.178) | 0.38 ($0.188) | 0.39 ($0.299) |
| interior | 36 ($0.100) | 7.8 ($0.065) | 3.9 ($1.08) | 0.34 ($0.037) | 0.15 ($0.034) | 0.17 ($0.047) | 0.10 ($0.051) | 0.10 ($0.075) |
| forest_or_city, 48,000 trees | 37 ($0.10) | 11.1 ($0.09) | 7.5 ($2.07) | 17.1 ($1.90) | 8.2 ($1.82) | 15.0 ($4.16) | 8.3 ($4.16) | 4.3 ($3.27) |

- **Light scenes: a frame is 2 to 9 times cheaper on `cpu-upgrade` than on an L4 with one Blender**, 2 to 4 times with four (two scenes). A [final](hardware.md#rendering-on-cpus) is different: there the GPU has real work.
- **Interiors stay on GPUs**: 50 times slower on a CPU for twice the price.
- **Thousands of instances: CPUs.** The frame is spent preparing the scene, which no GPU does. 120 frames of the forest: 40 x `cpu-upgrade` 2m30s and $0.042, 4 x `rtx-pro-6000` 1m49s and $0.506.
- **In a fleet, `cpu-upgrade` is up to twice as slow as alone**: they share their machines. The interior took 8.3 s per frame at 2 samples in a fleet of 24, 4.2 s alone. The tables above are of single jobs, the films are of fleets.
- **`cycles-fast`** (2 samples) takes 0.55 to 0.87 of the time of `cycles` on `cpu-upgrade`, nothing less for the forest.
- **EEVEE and Workbench without a GPU** (Mesa llvmpipe): 20 to 64 s for the first EEVEE frame, then 2.4 to 37 s, slower than Cycles in most scenes. Workbench: 0.3 to 3 s, no faster than Cycles on the two simplest scenes.
- **Not useful**: `t4-medium` (like `t4-small`), `a10g-large` (like `a10g-small`, except with many instances), `cpu-xl` and `cpu-performance` (16 to 22 times dearer per frame than `cpu-upgrade`; the second waited minutes, or did not come).
  `a100-large` and `h200` were not run: no ray tracing cores, slower than an `l40sx1` in [our earlier runs](hardware.md#seconds-per-frame).

**Several Blenders on one GPU**, frames per second of `cycles` in 480p:

| | t4-small, 1 / 2 | l4x1, 1 / 2 / 4 | l40sx1, 1 / 4 / 6 | rtx-pro-6000, 1 / 4 / 8 |
|---|---|---|---|---|
| motion_graphics | 3.7 / 6.1 | 6.9 / 11.3 / 16.5 | 7.1 / 16.9 / 18.9 | 8.8 / 25 / 22 |
| isometric_room | 6.3 / 11.1 | 12 / 21 / 27 | 13 / 32 / 35 | 14 / 34 / 35 |
| interior | 3.0 / 3.2 | 6.6 / 8.8 / 9.3 | 9.8 / 17.6 / 18.0 | 10 / 18 / 17 |

Two on a T4, 3 or 4 on an L4, 4 on the larger ones. On `cpu-upgrade`, two Blenders add 13 to 35% on the lightest scenes and nothing on the others.

## Which look

![Seven scenes, five raw looks and the final](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/drafts/looks.jpg)

Judged on these pictures against a normal final (Cycles, preset `social`) of the same size: can somebody approve the framing, the movement, the objects, the colours, the text?

| Look | Verdict | Where it misleads | SSIM of the edges, lowest to highest |
|---|---|---|---|
| **`cycles`**, 4 samples, denoised | **Yes, in all seven** | Shadows of glass are missing; a night scene in fog is a clear night | 0.71 to 0.98 |
| `cycles-fast`, 2 samples | Yes | Fine relief on glass and distant trees is smeared | 0.62 to 0.96 |
| `cycles-noisy`, 16 samples, no denoiser | Yes, but ugly indoors: grain on every wall | Small text on noisy walls | 0.45 to 1.00 |
| `eevee`, 8 samples | Framing and movement yes, light no | Interior pale, metal turns brown, glass is a ghost, autumn trees too yellow | 0.45 to 1.00 |
| `eevee-flat`, no shadows | Same, and things float | The same | 0.34 to 1.00 |
| `workbench` | Layout only | The forest is a grey drawing, colours and skies are wrong, no light | 0.17 to 0.78 |

- Cycles costs no more than EEVEE on a GPU at this size, and starts faster: 0.5 to 1.4 s for its first frame against 1.4 to 3.9 s on an L4, the forest apart. So nothing speaks for a cheaper look.
- The number supports the eye: SSIM of the edges says if things are in the same place, whatever the light. The fog scene is left out of it: its final hides the edges.
- **What a draft never shows**: fog, smoke, beams of light, caustics, light that bounces, depth of field, motion blur. If one of these is the subject, send a few `film still` too.
- **What `film draft` does with this**: look `auto`, that is `cycles`, or `eevee` for a film made in EEVEE and for shots with heavy geometry, where preparing each frame for Cycles took up to 15 times longer
  (a canyon of `examples/films/paper-plane`: 6.8 s against 0.41 s). It plans `l4x1` and `t4-small` together, and turns to CPUs when no GPU comes within a minute: [film.md](film.md).
- A toon material (Shader to RGB) does not exist in Cycles: such a scene is drawn in EEVEE by itself.

**360p or 480p.** 360p takes 0.6 to 1 times the time of a frame, a gain that disappears in the fixed 34 to 48 s. [Side by side](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/drafts/360p.jpg), the small print of a product is lost in 360p. Take 480p.

**Pictures per second.** Half the pictures means half the frames, not half the bill, because of the fixed part: the 90 s film cost $0.108 with 24 and $0.121 with 12 (two different fleets, one minute more or less decides).

| Pictures per second, 90 s film | Frames | Good for |
|---|---|---|
| 24 or 30 | 2184 / 2700 | everything: the default |
| 12 to 15 | 1096 / 1350 | camera moves, animation, cuts: for heavy scenes or CPU fleets |
| 10 | 900 | slow cameras only |
| 6 | 540 | framing, order and length of the shots; a fast move is a slide show |

The last column is a judgement from motion sheets of these scenes, whose cameras are slow.

## Limits

- Six scenes in films of equal shots, one account, one evening. Your scene differs: heavy geometry nodes or simulations cost the same in a draft, since a raw look only makes the picture cheaper.
- Subdivision is limited to 2 levels: a displacement that needs more looks smoother.
- `cpu-performance`: no machine came for `workbench`, nor for `cycles` with one Blender. `cycles` was measured with 4 to 16.

## Reproduce

[`benchmarks/draft/`](../benchmarks/draft): `python3 launch.py <plan>` runs a plan of `plans.py`, `collect.py` makes the tables, `quality.py` the SSIM, `sheet.py` the sheets, `assemble.py` the assembly,
`film.py` and `fleet.sh` the real films, `fleets.py` reads them back, `check.sh` tries [`raw.py`](../src/hf_blender/remote/raw.py) on odd scenes.
Data: `benchmarks/data/draft_{frames,blocks,jobs}.csv`, `draft_{summary,quality,fleets,assembly,choice,spend}.json`. The fleet rule for the planner is `draft_choice.json`.
