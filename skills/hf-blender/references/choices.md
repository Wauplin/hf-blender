# Engine, quality, GPU, first price

**Engine.** Test it with one still in each (`--engine eevee`), on your own scene.

| Scene | Take |
|---|---|
| flat colours, emissive shapes, stylised sets | EEVEE: several times cheaper on a small GPU |
| metal, glass, products, interiors, natural light, forests | Cycles: EEVEE is wrong there, not just rougher |
| many variants for a feed | EEVEE; Cycles for the hero version |

**Quality** (`quality` in film.toml, or per shot). Only samples change, the light stays the same.

| | samples | for |
|---|---|---|
| `draft` | 16 | motion and light tests; boils in interiors and fog |
| `social` | 64 | feeds, clean scenes |
| `standard` | 128 | the default of a final |
| `high` | 512 | fog, interiors, hero shots: about 4 times the price |

In 720p noise shows more: same preset for clean scenes, the next one for interiors, fog and forests (or render them in 1080p).

**Finished pictures** (`hf blender image`): 256 samples at 4K, whatever the scene, but 2048 for light through glass. Leave the rest to the command.

**GPU.** Leave it to `estimate`. By hand: under 1 s per frame `t4-small` or `l4x1`; above 5 s `rtx-pro-6000`; never `a100-large` or `h200`. CPU jobs ($0.01 to $0.03/h) work and are no saving: a frame takes at least 20 times longer, for the same bill or more ([measured](https://github.com/Wauplin/hf-blender/blob/main/docs/hardware.md#rendering-on-cpus)).

**One job or many.** The tool decides, and by default pays up to $0.50 to save a minute of waiting (`--time-value`): expect 12 to 40 GPUs for 30 s in Cycles. Each job costs about one billed minute more. Fleets of T4, L4, A10G or L40S often arrive incomplete,
RTX PRO 6000 rarely. One frame never needs more than one GPU.

**Price before anything exists** (10 s, 30 fps, final render only, extrapolated), 720p / 1080p / 4K: motion graphics $0.07 / $0.07 / $0.25, social ad in EEVEE $0.15 / $0.19 / $0.60,
product in Cycles $0.49 / $0.80 / $2.75, interior $1.41 / $2.31 / $7.03, fog at `high` $4.06 / $7.70 / $27.
Twice the length, about twice the price. The whole project costs 2 to 10 times the final. [Table](https://github.com/Wauplin/hf-blender/blob/main/docs/costs.md).

**720p, 1080p, 4K.** For a phone, a feed or an approval, 720p is enough: half the price for heavy Cycles scenes, no real saving for light EEVEE ones (stay in 1080p).

**A 720p proof**, before a 4K final, or when the user doubts a heavy film whose draft is approved:

```bash
hf blender film render my-film --resolution 720p --max-usd 1      # my-film/out/720p/film.mp4, a finished film
```

It ends with `4K would cost about $X, usually under $Y, in about Z` and the command. Show the film, repeat that price, **wait for the yes**, then run the command. Our test: proof $0.55, 4K announced $2.80, billed $2.94.
Nothing is reused between sizes: before a 1080p final, a proof adds about half of its price, so skip it unless there is a doubt.
