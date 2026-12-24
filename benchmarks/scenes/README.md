# Benchmark scenes

Seven original scenes, built only with `bpy` and numpy (Blender 5.2 LTS): no downloaded model, texture, HDRI or font. Each one stresses a different part of the renderer.
All are 120 frames at 24 fps by default, with a camera move and object animation.

| | |
|---|---|
| ![](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/motion_graphics.webp) `motion_graphics` | ![](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/product.webp) `product` |
| ![](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/isometric_room.webp) `isometric_room` | ![](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/interior.webp) `interior` |
| ![](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/glass_caustics.webp) `glass_caustics` | ![](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/forest_or_city.webp) `forest_or_city` |
| ![](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/volumetrics.webp) `volumetrics` | |

The stills above use more samples than the defaults below (motion 64, product and room 800, interior 1500, glass 5000, forest 500, volumetrics 2000).

## What each one costs

Measured on 2026-12-23, `l4x1` (NVIDIA L4), runtime image, Cycles OptiX, 1920x1080, OIDN denoiser on the GPU, adaptive threshold 0.02, persistent data on.
One run of two consecutive frames per scene: the first frame includes loading, "next frame" is what a long animation pays. Raw rows: [`../data/scenes_first_timings.jsonl`](../data/scenes_first_timings.jsonl).

| scene | stresses | max samples | triangles (instanced) | unique triangles | peak VRAM | first frame | next frame |
|---|---|---:|---:|---:|---:|---:|---:|
| `motion_graphics` | nothing: emission only, engine overhead | 16 | 0.24 M | 0.02 M | 2.2 GB | 1.2 s | 0.6 s |
| `isometric_room` | many small objects, soft GI | 192 | 0.22 M | 0.22 M | 2.2 GB | 4.4 s | 3.7 s |
| `product` | area lights, glossy metal, depth of field | 128 | 0.12 M | 0.12 M | 2.2 GB | 5.1 s | 4.4 s |
| `forest_or_city` | 48k instanced trees, long views, scene sync | 128 | 2,013 M | 5.6 M | 3.6 GB | 23.6 s | 22.4 s (8.2 s of it sync) |
| `glass_caustics` | 24 bounces, 6-lobe dispersion, path-traced caustics | 1024 | 0.09 M | 0.09 M | 2.2 GB | 29.5 s | 29.2 s |
| `interior` | indirect light through windows, 14 bounces | 384 | 0.14 M | 0.14 M | 2.3 GB | 72.4 s | 71.7 s |
| `volumetrics` | heterogeneous fog, moving spots, many lamps | 512 | 2.2 M | 2.2 M | 2.7 GB | 95.2 s | 94.5 s |

VRAM is the whole card's use reported by `nvidia-smi`, sampled twice a second: about 2 GB of it is Cycles and the denoiser themselves. None of these scenes needs a big card.
`forest_or_city` takes 5.4 GB of system RAM. Persistent data does not help it: 8.8 s of sync per frame without, 8.2 s with.

Flicker, checked on 8 consecutive frames at 960x540 with the default samples (all but `motion_graphics`): only `glass_caustics` boils visibly, in the caustics on the table.
Give it more samples for a film (the still has 5000).

## Run

```bash
blender -b -P benchmarks/scenes/run.py -- --scene product --frames 1,60 --res 1280x720 --samples 64 --engine cycles --out /tmp/out
```

`--frames` accepts `1,60`, `1-120`, `1-120:15`, `all`. Without `--samples`, the scene's own `SAMPLES` is used. `--save-blend FILE` keeps the built scene.
Other options: `--threshold`, `--denoise auto|optix|oidn|none`, `--device auto|OPTIX|CUDA|CPU`, `--no-persistent`, `--length`, `--fps`, `--seed`.
Output: one `HFB {json}` line for the scene (build time, triangles), then one per frame: `total_s`, `sync_s`, `bvh_s`, `render_s` (samples and denoising), `save_s`, `last_sample`, `peak_ram_mb`, `peak_vram_mb`.
The phases come from Cycles' status messages. For EEVEE, `sync_s` includes shader compilation, so ignore the first frame.

Each scene follows the film shot contract: `build(ctx)` in an empty file, with `ctx.fps, frames, width, height, seed`. Helpers are in `_common.py`.

## EEVEE

The first look, on stills. Measured since against references, with a stricter verdict (Cycles for `product`, `forest_or_city`, `interior` and `glass_caustics`):
[docs/optimization.md](../../docs/optimization.md#eevee-or-cycles).

`--engine eevee` needs `blender -b --gpu-backend vulkan -P …` in the runtime image. All seven render. Compared with Cycles:

- `motion_graphics`, `isometric_room`, `volumetrics`: close.
- `forest_or_city`: close, but not faster (25 s for the first 1280x720 frame on an L4).
- `product`: good, metals look flatter.
- `interior`: darker and greyer. EEVEE does not block sky light with walls unless light probes are baked, so `run.py` dims the sky for it.
- `glass_caustics`: no caustics or dispersion, plain dark shadows. Use Cycles.
