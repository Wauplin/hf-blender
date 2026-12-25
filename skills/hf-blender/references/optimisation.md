# Too slow, too dear, or noisy

Measured numbers: [optimization.md](https://github.com/Wauplin/hf-blender/blob/main/docs/optimization.md) (engine, samples), [hardware.md](https://github.com/Wauplin/hf-blender/blob/main/docs/hardware.md) (GPUs), [costs.md](https://github.com/Wauplin/hf-blender/blob/main/docs/costs.md).

## Cheaper, in this order

1. **Shorter, or fewer shots.** The only saving that often makes the film better.
2. **`--time-value 0.02`** or `--budget`: the same picture, fewer or smaller GPUs, more waiting.
3. **The right preset per shot**: `quality = "social"` for the simple ones, `high` only for fog and interiors. `social` instead of `standard`: 0.53 to 0.83 of the time.
4. **EEVEE** for flat or stylised shots, on small GPUs. Not for metal, glass, interiors, forests.
5. **A smaller size**: 1080p instead of 4K, 3 to 4 times cheaper in Cycles, 1 to 3 in EEVEE. 720p instead of 1080p, 40 to 50% less for heavy Cycles films, nothing sure for light EEVEE ones. 24 fps instead of 30: 20%.
6. **1:1 cut out of 16:9** instead of a render: free.

## Faster frames, same picture

- Samples, not bounces: fewer bounces darken interiors and save little.
- Full size with few samples, not a small size enlarged.
- Instances, not copies. Subdivision 4 where 7 changes nothing. 16 lights, not 1000.
- Leaves and hair as geometry, not transparent cards.
- Hide what no camera sees with `hide_render`. The probe prints `Half size: x0.55`: above 0.5 in Cycles, the CPU is the limit: fewer objects, not fewer samples.

## Noise and flicker

- Flicker is judged on consecutive frames. Four times the samples halve it.
- Keep `kit.render.quality`: denoiser with albedo and normal, fixed seed. A changing seed boils.
- 720p needs about twice the samples of 1080p for the same calm: the next preset for interiors, fog and forests. There 1080p `social` costs and flickers like 720p `standard`, with more detail.
- Interiors and fog need `high`, or larger and fewer light sources, or less fog.
- Fireflies: bright small lights and caustics. Enlarge the lights, keep `sample_clamp_indirect = 10`.
- Sharp caustics never settle. `caustics=True` gives soft ones.

## More GPUs?

They are the default already: a minute of waiting counts as $0.50. Each one costs about a billed minute more; when the price matters more than the time, `--time-value 0.1`. The estimate tells what the next step up would save, in its line "Recommended".
Under 1 s per frame, several Blenders share a GPU by themselves (`--procs auto`).
