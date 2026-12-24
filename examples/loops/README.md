# Loops

Five seamless loops of 5 to 6 seconds. Each is one Python file with a `build(ctx)`, rendered with `hf blender still`, `estimate` and `render`: no `film.toml`.
Click a picture for the full-size MP4.

| | |
|---|---|
| <a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/marbles-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/marbles-1.webp" width="480" alt="Two streams of steel marbles cross on coloured bars"></a><br>**[marbles](marbles.py)**: rigid bodies, every hit on the beat | <a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/twirl-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/twirl-1.webp" width="480" alt="A red silk skirt rises and falls around a porcelain figure"></a><br>**[twirl](twirl.py)**: cloth |
| <a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/bloom-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/bloom-1.webp" width="480" alt="A flower that never stops opening"></a><br>**[bloom](bloom.py)**: geometry nodes, 24,000 petals | <a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/islet-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/islet-1.webp" width="480" alt="A tiny island through one day and one night"></a><br>**[islet](islet.py)**: a day on a diorama |

<a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/daylight-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/daylight-1.webp" width="960" alt="Glass tubes filled with light: hours of daylight in nine cities over a year"></a>

**[daylight](daylight.py)**: hours of daylight in nine places over one year, in glass, walnut and brass. The values are calculated from the latitude (Spencer, 1971), not measured.

## Numbers

All with Cycles and OpenImageDenoise at 30 fps, on 2026-12-23 and 24. Costs come from the billing records of the jobs.

| Loop | Size, frames, samples | s/frame on t4-small | Final render | Wall time | Cost | Seam |
|---|---|---:|---|---:|---:|---:|
| marbles | 1080x1080, 144, 160 | 3.53 | 4 x t4-small | 2m59s | $0.082 | 0.94 |
| twirl | 1080x1080, 150, 160 | 6.79 | 2 x rtx-pro-6000 (5 frames reused) | 1m42s | $0.277 | 0.88 |
| bloom | 1080x1080, 150, 128 | 11.10 | 4 x t4-small | 8m10s | $0.218 | 1.00 |
| daylight | 1920x1080, 150, 192 | 13.50 | 4 x t4-small | 9m11s | $0.272 | 1.00 |
| islet | 1080x1080, 180, 160 | 2.62 | 8 x t4-small (6 frames reused) | 1m33s | $0.108 | 0.96 |

*s/frame*: measured by the probe of `estimate`. *Seam*: the step from the last frame to the first, divided by the steps around it. 1 is an ordinary step; `--finish loop` warns above 1.3.

### Estimate against actual

| Render | Estimate | Actual |
|---|---|---|
| islet, final | 1m30s, $0.107 | 1m33s, $0.108 |
| twirl, final | 1m35s, $0.183 | 1m42s, **$0.277** (+51%) |
| marbles, earlier version, 8 x t4-small | 1m30s, $0.107 | **4m10s**, $0.103 |
| bloom, earlier version, 24 x t4-small | 1m55s, $0.320 | **4m48s**, $0.349 (13 of the 24 GPUs did the work) |

The final renders of marbles, bloom and daylight have no estimate: a bug, since fixed, lost their probes ([friction log](FRICTION.md)), and they took the default 4 T4.

### What it cost to get there

| | Jobs cost |
|---|---:|
| 5 final renders | $0.956 |
| 6 earlier renders and look tests: bloom $0.349, marbles $0.103, islet $0.082, twirl 3 x $0.042 | $0.659 |
| 27 stills: bloom 9, twirl 5, marbles 4, islet 4, daylight 3, bake tests 2 | $0.227 |
| Simulations, failed ones included | $0.143 |
| Probes of `estimate` | $0.120 |
| **Total** | **$2.105** |

The bakes that are used cost $0.001 (marbles, 19 s) and $0.006 (twirl, 11 min), on CPU jobs.

## How each loop closes

- **marbles**: one simulated marble, copied with a shift of one beat, so frame 145 is frame 1. The simulator also places the bars: each goes where the marble is on the beat.
  The bake drops the whole crowd together, collisions on, and finds the same paths (0.00 mm apart, closest pass 17 mm).
- **twirl**: cloth never repeats exactly. Several periods are simulated, `kit.bake.close_loop` finds where two are most alike and blends them there: 6.6 cm apart on average, over 36 frames.
- **bloom**: petal *i* becomes petal *i* + 987. For a Fibonacci number, that is a turn of 0.2 degrees. No crossfade.
- **daylight** and **islet**: everything is a periodic function of time.

## Make them again

```bash
hf blender bake   examples/loops/marbles_sim.py --fps 30     # once, writes examples/loops/bakes/marbles-sim
hf blender still  examples/loops/marbles.py --assets examples/loops/bakes/marbles-sim --frames 1-144 --fps 30 --at 40 --size 1080x1080
hf blender render examples/loops/marbles.py --assets examples/loops/bakes/marbles-sim \
    --frames 1-144 --fps 30 --size 1080x1080 --samples 160 --finish loop
```

The command of each loop is at the top of its file. How bakes work: [docs/simulation.md](../../docs/simulation.md).

## Known flaws

- **bloom**: the WebP is only 480 pixels wide to stay under 3 MB, and the MP4 has a faint pulse of sharpness at the seam (encoding: the frames are fine).
- **daylight**: the small labels cannot be read in the WebP, and the liquid looks flat.
- **twirl**: the silk is a little leathery, and 1.2 s of the motion is a blend, not physics.
- **marbles**: the recoil and glow of the bars are animated, not simulated.
- **islet**: the stand's upper part floats, and the stars are too even.
- The files were reformatted after the final renders, without a change meant to show; the published videos were not rendered again.
