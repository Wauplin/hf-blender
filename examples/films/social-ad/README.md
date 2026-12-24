# SOLZU, a 14 s product ad in two versions

![Highlight](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-highlight-v2.webp)

A vertical ad for a sparkling citrus drink that does not exist: 14 s, 30 fps, 120 bpm, every cut on a beat. Can, labels, fruit, ice,
liquid, music and sounds are all made by the code in this folder. The same film is rendered twice, to show what the money buys:

| | 9:16 (native) | 1:1 | 16:9 |
|---|---|---|---|
| **EEVEE**, the cheap one | [mp4](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-eevee-9x16-v2.mp4) | [mp4](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-eevee-1x1-v2.mp4) | [mp4](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-eevee-16x9-v2.mp4) |
| **Cycles**, the premium one | [mp4](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-9x16-v2.mp4) | [mp4](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-1x1-v2.mp4) | [mp4](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-16x9-v2.mp4) |

Also: [both side by side, moving](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-side-by-side-v2.mp4), [poster](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-poster-v2.jpg),
[contact sheet](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-contact-v2.jpg), [highlight as GIF](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-highlight-v2.gif).

## What do I get for my money?

![EEVEE above, Cycles below](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-compare-v2.jpg)

Details, at the pixels of the video:

![Details](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-compare-details-v2.jpg)

- **EEVEE, $0.16 for the vertical film.** On a phone, in a feed, it is the same ad. The drops and the ice are fakes (transparent with
  reflections, no refraction), the juice takes no light from the can and the can none from the juice.
- **Cycles, $0.77, 5 times more.** Drops work as lenses, ice refracts the juice behind it, orange light climbs from the pool onto the
  can, the can has a dark inside. It shows in the macro shots and in a poster, much less in the fast cuts.
- Take EEVEE for variants, tests of hooks and feeds; Cycles for the hero cut, the stills and large screens.

## Numbers

Both at 1080p, quality `social` (EEVEE 48 samples, Cycles at most 96 with denoising), motion blur on, measured on 2026-12-24.

| Version | Format | Frames | Seconds per frame | Share of the cost |
|---|---|---|---|---|
| EEVEE on t4-small | 9:16 | 416 | 2.03 | $0.155 |
| | 16:9 | 416 | 1.87 | $0.142 |
| | 1:1 | 0, cut from 16:9 | | no GPU |
| Cycles on rtx-pro-6000 | 9:16 | 420 | 1.39 | $0.767 |
| | 16:9 | 420 | 1.28 | $0.703 |
| | 1:1 | 0, cut from 16:9 | | no GPU |

A run renders all formats at once: the shares split its bill by GPU seconds. One format alone would cost a little more than its share.

| Run (all three formats) | Fleet | Estimate (p90) | Actual |
|---|---|---|---|
| EEVEE, first full render | 14 x t4-small | 2m58s, $0.280 (4m16s, $0.347) | 3m06s, $0.375 |
| EEVEE, final, 832 frames | 9 x t4-small (14 asked, 5 came too late) | none, scenes had changed | 6m44s, $0.297 |
| Cycles, first full render | 8 x rtx-pro-6000 | 3m24s, $1.329 (4m13s, $1.512) | 3m38s, $1.469 |
| Cycles, 620 changed frames | 8 x rtx-pro-6000 | none, scenes had changed | 3m33s, $1.469 |
| Cycles, final, all 840 frames | 8 x rtx-pro-6000 | none, scenes had changed | 5m27s, $1.470 |

The first EEVEE render cost more than the p90 of its estimate. Jobs are billed by started minute, so 620 frames cost as much as 840.

The whole project cost **$10.89**, iterations included:

| | |
|---|---|
| Look development and stills, 26 runs | $3.60 |
| Animatic, 442 frames at 480p | $0.55 |
| Estimates | $1.03 |
| EEVEE renders, 4 | $1.30 |
| Cycles renders, 3 | $4.41 |

## What the formats share

- 9:16 and 16:9 are rendered from the same shot scripts. Only the camera distance and target differ (`ctx.portrait`).
- 1:1 is cut out of the 16:9 frames (`crop = { "1:1" = "16:9" }`), with a `focus` per shot that keeps the words and the can. Its cut is
  better than from 9:16, where the can fills the height.
- Texts are set again for each format: `portrait = {...}` in `film.toml` has the values for 9:16. In 9:16 the headlines stay in the
  upper third, and nothing sits at the lower right, where the apps put their buttons.
- Texts, grade, transitions and sound come after the render: changing a word renders no frame.

## Make it

```bash
hf blender film still . --at slam:0.6,layers:1.5            # judge the look, a few cents
hf blender film render .                                   # EEVEE
hf blender film render . --engine cycles                   # Cycles
```

The textures and the soundtrack are in the folder. To make them again:

```bash
uv run --no-project --with numpy --with pillow --with scipy python tools/make_textures.py
uv run --with numpy --with scipy --with soundfile python audio/make_audio.py       # after any change of duration
```

| | |
|---|---|
| `shots/can.py` | the can, its label, lid, tab and condensation; glass for each engine |
| `shots/liquid.py` | liquid without simulation: points on ballistic paths, skinned with geometry nodes |
| `shots/studio.py` | softboxes painted in the world, so that both engines reflect the same studio |
| `shots/fruit.py` | slices, halves, ice, leaves |
| `shots/slam.py` ... `family.py` | one file per shot; `flavour.py` serves the four flavour beats |

## Known flaws

- The splash is a shape, not a simulation: it does not fall back, and its sheet has no holes.
- In the wide formats the exploded view is small, with much empty sky.
- In 16:9 a softbox burns out at the edge of the pool in the first shot.
- The end card is almost still for its last two seconds.
- The soundtrack was measured (-14.1 LUFS, peak -1.6 dBFS, 120 bpm), but nobody has listened to it yet.
