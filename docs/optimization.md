# Best picture per second of compute

Measured on 2026-12-23/24 on `rtx-pro-6000` ($2.75/h: 1 s per frame = $0.76 per 1000 frames), Blender 5.2.6, 1920x1080 unless said otherwise. One run per setting, 12 consecutive frames of the
[benchmark scenes](../benchmarks/scenes/README.md). Seconds are the median frame after the first, one Blender process, PNG saving included, job start excluded.

How to read quality: distance to a 4096-sample render of the same frames.
**FLIP** = difference seen in a still (0.02 hard to see, 0.05 visible side by side, 0.1 obvious). **Flicker** = how much the smooth part of the error changes from one frame to the next
(RMS, 0..255; our reading of the frames: under 0.5 clean, over 1 visible boiling). Stills hide the problem: 8 denoised samples look good as a picture and boil as a video.
The reference uses the same denoiser, which favours OIDN slightly. Two references with different seeds are 0.007 to 0.019 FLIP apart (glass: 0.060).

## Do this first

| # | Do | Gain | Loss |
|---|---|---|---|
| 1 | **Cycles with few samples + OIDN on the GPU**, not thousands of samples. 128 is a final, 16 to 32 a draft | 128 instead of 512 samples: 2.4 to 3.9x faster | FLIP +0.004 to 0.013 (glass +0.028) |
| 2 | **Cycles, not EEVEE, on a GPU with RT cores**: 32 samples cost about as much as EEVEE at 64 in 4 of 6 scenes | FLIP 0.02 to 0.06 instead of 0.09 to 0.60 | up to 2.2x slower in fog and interiors |
| 3 | **Fixed seed** (`use_animated_seed = False`) with a denoiser | flicker -11 to -19% with a moving camera (forest -1%), -19 to -56% with a still one; free | none seen |
| 4 | **Keep the bounces**, lower the samples | 2 diffuse bounces save 17% in the interior | visibly darker: FLIP 0.21 instead of 0.04 |
| 5 | **Render at full size with fewer samples**, not smaller with more | product: 32 samples at 1080p (0.64 s) FLIP 0.021; 256 at 540p (0.83 s) 0.036 | |
| 6 | **Persistent data on** (`hf blender` does it) | 0.7 to 1.2 s per frame | RAM |
| 7 | **Instances, not copies** (`bpy.data.objects.new(name, same_mesh)`) | 400 objects of 250k triangles: 0.78 s instead of 2.94 s, half the VRAM | |
| 8 | **Render 12 fps and interpolate with RIFE**, only for slow camera moves | about 2x | breaks on fast or switching content, see below |

## Presets

`kit.render.quality(name)`, or `quality = "..."` in `film.toml`. Only samples and threshold change, so a draft has the light of the final film. Size and codec are chosen apart (`film.toml` and delivery presets).
All: OIDN on the GPU, albedo + normal, accurate prefilter, 12 bounces (6 diffuse, 6 glossy, 12 transmission, 16 transparent), indirect clamp 10, fixed seed.

| | samples, threshold | use for |
|---|---|---|
| `draft` | 16, 0.05 | motion, framing, light. Boils in interiors and fog |
| `social` | 64, 0.02 | feeds, clean scenes |
| `standard` | 128, 0.01 | the default for a final |
| `high` | 512, 0.005, caustics on | fog, interiors, hero shots, large screens |

Seconds per frame, FLIP, flicker:

| Scene | draft | social | standard | high |
|---|---|---|---|---|
| product | 0.46 s, 0.030, 0.31 | 1.03 s, 0.021, 0.17 | 1.77 s, 0.020, 0.13 | 6.50 s, 0.046*, 0.29* |
| isometric_room | 0.36 s, 0.027, 0.41 | 0.65 s, 0.020, 0.24 | 1.02 s, 0.017, 0.18 | 3.53 s, 0.021*, 0.14 |
| interior | 1.05 s, 0.063, 1.14 | 3.16 s, 0.049, 0.66 | 5.94 s, 0.044, 0.50 | 24.4 s, 0.056*, 0.34 |
| volumetrics | 1.68 s, 0.047, 1.24 | 4.13 s, 0.036, 0.75 | 7.25 s, 0.032, 0.59 | 27.0 s, 0.025, 0.35 |
| forest_or_city | 5.29 s, 0.068, 0.93 | 7.01 s, 0.044, 0.46 | 8.47 s, 0.037, 0.34 | 18.1 s, 0.030, 0.21 |
| glass_caustics, `caustics=True` | 0.45 s, 0.147, 3.2 | 1.06 s, 0.138, 3.0 | 1.78 s, 0.135, 3.0 | 5.84 s, 0.131, 2.9 |

\* `high` turns caustics on and these references have them off: part of the distance is a real change of light, not noise.

- Against the presets of the day before: `standard` is 3 to 31% faster (interior FLIP 0.089 to 0.044, because it kept too few bounces), `high` 14 to 33% faster with the same quality within 0.004 FLIP (volumetrics better). `draft` is 8 to 35% faster with a little more noise.
- On `l4x1`, `standard` takes 5.9 s (product), 3.2 s (room), 24.9 s (interior), 31.6 s (volumetrics): 3.2 to 4.4x longer.
- EEVEE presets (`eevee_quality`): 16, 32, 64, 128 samples. 8 to 256 samples give the same FLIP: they only smooth edges and soft shadows. 32 is enough for most.

## Samples and noise

![Four sample counts](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/optimize/samples-1.webp)

![The same crop in motion](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/optimize/flicker-1.webp)

Look at the lighthouse wall: with 8 and 32 samples the denoiser invents a stone texture that is not in the scene, and it moves.

| Fixed samples | product | isometric_room | interior | volumetrics | forest_or_city |
|---|---|---|---|---|---|
| 8 | 0.36 s, 0.034, 0.50 | 0.32 s, 0.029, 0.67 | 0.65 s, 0.072, 1.75 | 1.15 s, 0.055, 1.94 | 5.03 s, 0.083, 1.31 |
| 32 | 0.64 s, 0.021, 0.27 | 0.46 s, 0.021, 0.37 | 1.73 s, 0.053, 1.02 | 2.47 s, 0.041, 1.16 | 5.74 s, 0.056, 0.65 |
| 128 | 1.72 s, 0.016, 0.15 | 1.01 s, 0.014, 0.20 | 5.88 s, 0.038, 0.57 | 7.23 s, 0.031, 0.72 | 9.41 s, 0.035, 0.33 |
| 512 | 5.97 s, 0.012, 0.08 | 3.27 s, 0.010, 0.11 | 22.6 s, 0.028, 0.33 | 26.9 s, 0.023, 0.43 | 22.4 s, 0.022, 0.17 |

- **4x the samples halve the flicker.** Choose samples by flicker, not by a still.
- **Adaptive sampling does not beat a fixed count** once a denoiser runs. Product: cap 1024 at threshold 0.05 takes 1.42 s for 0.020 / 0.23; 64 fixed samples take 1.01 s for 0.019 / 0.20. Interior: 7.5 s for 0.041 / 0.66 against
  5.9 s for 0.038 / 0.57. A high cap with a threshold spends time on a few hard pixels. Set the count, and a low threshold (0.01) as a safety.
- **Denoiser**: OIDN with albedo and normal, accurate prefilter, high quality. Every faster option saved 0.15 s per frame at most, usually 0.02 to 0.06 s, with equal or worse FLIP. OptiX: same time, FLIP between 0.009 better (glass) and 0.006 worse; it leaves
  coloured squares and fireflies in glass. OIDN on the CPU: 0.9 to 1.1 s more per frame, same picture.
- **OptiX temporal denoising** (`bpy.ops.cycles.denoise_animation`): 0.6 to 0.7 s more per frame, more flicker than plain OIDN in 5 of 6 tests. Not worth it.
- **Temporal filter after rendering** (`benchmarks/optimize/temporal.py`, optical flow over 5 frames, 2 CPU core-seconds per frame): at 32 samples flicker -42% (interior, forest), -46% (room), -25% (fog), -9% (glass), +5% (product).
  About the effect of 2 to 3x the samples, without visible ghosts in the three crops we checked. An experiment script, not part of the film pipeline.

## Light paths, at 128 samples

| Change | Time | Picture |
|---|---|---|
| max 4 bounces | 0 to -7% | interior FLIP 0.10 instead of 0.04, glass 0.17 instead of 0.11 |
| 2 diffuse bounces | -1 to -17% | interior 0.21, product 0.047 (from 0.016) |
| Fast GI after 1 bounce | -18 to -56% | wrong light: 0.12 to 0.35 |
| light tree off | -2 to -28%, **forest 69 s instead of 9 s** | noisier; at equal time the light tree wins |
| indirect clamp 0, 3, 10 | none | clamp 1 or 3 removes light; glass goes from 0.11 to 0.24 or 0.19 |
| scrambling distance | -17 to +8% | flicker 1.2 to 3x higher |
| volume bounces 0 | -31% (fog) | 0.29 instead of 0.03 |
| biased volumes (`volume_biased`) | -26% (fog), step rate 10: -46% | 0.045; 0.078. Fewer samples are better |
| motion blur, 12 frames of slow motion | -2 to +7% | use it |

No effect at all here: path guiding (ignored on the GPU), static BVH, spatial splits, compact BVH, turning tiles off, camera culling, light threshold 0.05. Tiles of 512 px: 6 to 39% slower.

**Glass**: sharp caustics do not converge. 128 samples show rainbow blotches, 4096 still flicker (3.1). Use `quality(name, caustics=True)`: it keeps `blur_glossy = 1`, which gives soft, stable caustics at 128 samples (flicker 3.0 instead of 5.1).
You lose the sharp light rays. With caustics off, glass shadows turn dark.

![Glass](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/optimize/glass-1.webp)

## EEVEE or Cycles

![EEVEE against Cycles](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/optimize/eevee-1.webp)

| Scene | EEVEE 64 | Cycles 32 | Verdict |
|---|---|---|---|
| motion graphics, flat colours | 0.33 s, 0.013 | 16 samples: 0.33 s, 0.015 | **either**; EEVEE for fast drafts on small GPUs |
| isometric_room | 0.45 s, 0.093 | 0.46 s, 0.021 | EEVEE is good enough: slightly flatter, thinner contact shadows |
| volumetrics | 1.05 s, 0.24 | 2.5 s, 0.041 | EEVEE works as its own look: the night turns purple, lamps no longer light the rock |
| forest_or_city | 8.5 s, 0.29 | 5.7 s, 0.056 | **Cycles, faster and better**: EEVEE draws all 2 billion triangles, trees become flat |
| product | 0.57 s, 0.30 | 0.64 s, 0.021 | **Cycles**: EEVEE metal is grey, since lights and off-screen objects are not reflected. A sphere light probe brings 0.19 |
| interior | 0.80 s, 0.60 | 1.7 s, 0.053 | **Cycles**: EEVEE is dark; with baked volume probes 0.44, dirty vaults and white water |
| glass_caustics | 0.53 s, 0.36 | 0.60 s, 0.14 | **Cycles**: glass is opaque even with raytraced refraction |

- On `l4x1` EEVEE keeps a larger lead: 64 EEVEE samples take 1.2 s (product), against 1.1 s for Cycles `draft` and 3.2 s for `social`.
- EEVEE settings that matter: raytracing on (room 0.138 to 0.110), then `ray_tracing_options.trace_max_roughness = 1` (room 0.110 to 0.093, product 0.298 to 0.287, forest worse: 0.29 to 0.33), shadows, and in fog volumetric shadows
  (0.37 without). More shadow rays, full-resolution tracing and more than 32 samples changed almost nothing.
- **Hybrid**: do not mix engines on the same set, the colours do not match (see fog and product). Mix per shot: EEVEE for flat graphics and stylised sets, Cycles for the rest. To save on secondary shots use `social`, not EEVEE.

## Fewer pixels, fewer frames

![Upscaling to 4K](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/optimize/upscale-1.webp)

- **To 1080p: do not upscale.** From 67%, 128 samples: product 0.80 s, FLIP 0.030; 32 samples at full size: 0.64 s, 0.021. Fine lines and text blur first.
- **To 4K: 1080p at 64 samples + Lanczos is the cheap way**: 1.0 s instead of 3.5 s (product, FLIP 0.031 against 0.023 for 16 samples in 4K), 4.0 s instead of 7.6 s (fog, 0.041 against 0.044: no loss),
  7.0 s instead of 9.7 s (forest, leaves are clearly softer). A 4K frame has 2 to 3 s of fixed cost (denoising, saving), so 16 and 32 samples cost nearly the same: use 32 or more.
- **Real-ESRGAN (x2plus, general-x4v3) is worse than Lanczos** in every test: FLIP 0.08 to 0.11 against 0.03 to 0.08. It shifts colours and turns leaves into painted blobs. It is fast (0.05 s at 1080p, 0.27 s at 4K). SwinIR (product only) is faithful, but takes 2.5 s
  per frame, more than rendering at full size. Video super-resolution models (SeedVR2, FlashVSR) were not tested.

![Interpolation](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/optimize/interpolation-1.webp)

- **RIFE 4.25** (MIT, `benchmarks/optimize/neural.py`): 0.008 s of GPU per new frame. 12 to 24 fps with slow cameras: FLIP of the new frames 0.021 (room), 0.032 (fog), 0.045 (forest), 0.049 (interior), against 0.014 to 0.038 when rendered.
  Clean to the eye, except thin things that move over detail: the needle of the radio garbles the "100" behind it.
- **RIFE breaks** on motion graphics: a digit that changes becomes a melted shape (FLIP 0.074 against 0.009; from 8 fps 0.104). Never use it on changing text, cuts, blinking or fast parts.
- **Motion blur**: Cycles is right and nearly free. EEVEE with 1 step takes +15% and is approximate at fast edges; with 4 or more steps it evaluates the scene between frames, so anything that switches (numbers, visibility) shows double.
  Blur made in post and Blender's vector pass were not tested.

## Smaller pictures

720p is enough on a phone and in a feed. **It is not a way to hide noise**: the denoiser has fewer pixels to work with. Flicker at each picture's own size, by samples
([data](../benchmarks/data/lowres_quality.json), 12 consecutive frames; under 0.5 clean, over 1 visible):

| Cycles | 720p: 64 | 128 | 256 | 512 | 1080p: 64 | 128 | 256 | 480p: 128 |
|---|---|---|---|---|---|---|---|---|
| product | 0.25 | 0.19 | 0.14 | | 0.17 | 0.12 | 0.10 | |
| isometric_room | 0.33 | 0.26 | 0.20 | | 0.24 | 0.18 | 0.15 | |
| forest_or_city | 0.71 | 0.51 | 0.37 | | 0.46 | 0.33 | 0.24 | |
| volumetrics | 1.13 | 0.85 | 0.70 | 0.57 | 0.75 | 0.59 | 0.45 | 1.16 |
| interior | 0.93 | 0.71 | 0.55 | 0.44 | 0.66 | 0.50 | 0.39 | 1.00 |

- **The same calm needs about twice the samples in 720p, 4 to 5 times in 480p**: as many samples for the whole picture. Then the render costs the same.
- **Clean scenes** (product, room, motion graphics): keep the preset, 720p is half the price. EEVEE: 32 to 64 samples are enough.
- **Interiors, fog, forests**: take the next preset in 720p, or render 1080p at the lower one. 720p `standard` and 1080p `social` cost and flicker about the same, and 1080p `social` reduced to 720p looks like 720p `standard`:
  so 1080p is the better buy there, and 720p a proof.
- **On a phone** (pictures reduced to the width of a phone screen, 128 samples), FLIP to the reference: 1080p 0.009 to 0.033, 720p 0.017 to 0.042, 480p 0.026 to 0.056. Hard to tell 720p from 1080p; 480p is softer.
  On a full screen 720p is visibly softer. Captions of 1080p films stay readable in 720p and 480p.

## Files and encoding

Saving one frame from Blender (seconds, MB), mean of 3 scenes at 1080p; 4K takes about 4 times more:

| | time | size | |
|---|---|---|---|
| PNG 8 bit, compression 15 | 0.16 s | 2.7 | what `hf blender` uses |
| PNG 8 bit, compression 0 / 90 | 0.08 / 5.1 s | 6.2 / 2.3 | never above 50 |
| PNG 16 bit, 15 | 0.41 s | 8.8 | |
| EXR half ZIP or PIZ | 0.01 s | 5.2 / 4.1 | lossless, best speed; scene-linear, so apply the view transform later |
| EXR half DWAA | 0.05 s | 1.7 | smallest for grading, lossy |
| JPEG 95 | 0.02 s | 0.5 | fine for drafts |
| WebP 90 / 100 | 0.20 / 1.0 s | 0.3 / 1.8 | slow |

PNG costs 0.16 s of a 0.4 s frame: for very light scenes use JPEG drafts or several processes per GPU ([hardware.md](hardware.md)).

Encoding 48 frames at 1080p, 24 fps, on the 23 vCPU of `rtx-pro-6000`: frames per second, Mbit/s, SSIM (product / fog / forest):

| | fps | Mbit/s | SSIM |
|---|---|---|---|
| x264 medium CRF 18 | 148 / 119 / 88 | 5.0 / 6.2 / 19.3 | 0.995 / 0.994 / 0.978 |
| x264 slow CRF 18 | 93 / 72 / 38 | 4.9 / 6.1 / 19.7 | 0.995 / 0.994 / 0.978 |
| x264 slow CRF 23 | 122 / 105 / 49 | 2.4 / 2.7 / 8.0 | 0.992 / 0.991 / 0.961 |
| x265 medium CRF 20, 10 bit | 13 / 9 / 6 | 3.1 / 3.0 / 13.2 | 0.997 / 0.995 / 0.979 |
| SVT-AV1 preset 6 CRF 24, 10 bit | 47 / 35 / 32 | 2.5 / 2.3 / 9.1 | 0.998 / 0.995 / 0.979 |
| SVT-AV1 preset 6 CRF 32, 10 bit | 53 / 36 / 30 | 1.5 / 1.3 / 5.2 | 0.996 / 0.993 / 0.971 |
| NVENC H.264 p4 CQ 19 | 210 / 211 / 203 | 11.2 / 13.5 / 17.5 | 0.996 / 0.996 / 0.975 |
| NVENC AV1 p4 CQ 26, 10 bit | 192 / 196 / 181 | 4.2 / 6.8 / 9.1 | 0.998 / 0.997 / 0.973 |

![Banding, contrast x5](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/optimize/banding-1.webp)

- **8 bit bands in dark gradients, 10 bit does not** (contrast raised 5 times above). More bitrate or `aq-mode=3` did not remove it in H.264; light noise (`noise=alls=2`) breaks the edges of the bands. AV1 dropped some of the smallest stars.
- **YouTube**: H.264 `medium` CRF 18 (`slow` gives the same size and SSIM, up to 2.3x slower), or 10-bit AV1 or HEVC for skies and fog. **Social**: H.264 CRF 20, 8 bit, plays everywhere. **Web**: SVT-AV1 preset 6, CRF 32, 10 bit
  (about 3.5x smaller than x264 CRF 18) with an H.264 CRF 23 fallback. We did not upload anything: these come from file measurements, not from what the sites do with them.
- **720p**: x264 CRF 18 takes 2.8 Mbit/s (product, fog) to 8 (forest). Our films in 720p: 3 to 29 MB. Sites compress again, so send them the `youtube` file (CRF 18) rather than `social`.
- **What sites accept** *(their documentation, read on 2026-12-24; we uploaded nothing)*: [YouTube](https://support.google.com/youtube/answer/1722171) advises 5 Mbit/s for 720p, 8 for 1080p, 35 to 45 for 4K.
  [X](https://docs.x.com/x-api/media/quickstart/best-practices) recommends 1280x720 or 720x1280.
  [Instagram Reels](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media): at most 1920 pixels wide, 23 to 60 fps, 300 MB.
  [TikTok](https://developers.tiktok.com/doc/content-posting-api-media-requirements): 360 to 4096 pixels per side, 23 to 60 fps.
  [LinkedIn](https://www.linkedin.com/help/linkedin/answer/a548372): 256x144 to 4096x2304. Our 720p H.264 files fit all of them; YouTube and X advise more bits than our light scenes need.
- 720p and 4K rank the same (`benchmarks/data/optimize_codecs.json`; 4K forest is incomplete). In 4K x264 medium does 27 to 31 fps, SVT-AV1 preset 6 about 14 to 17.
- NVENC works on `rtx-pro-6000`. H.264 NVENC needs twice the bitrate; use it only when the encoder is the bottleneck, which rendering almost never lets happen.

## Building the scene

Synthetic scenes, 64 samples, next frames (`benchmarks/optimize/tips.py`):

| Do | Instead of | Seconds per frame |
|---|---|---|
| linked objects | 400 real copies of a 250k-triangle mesh | 0.78 / 2.94, VRAM 4.7 / 10 GB |
| geometry-nodes instances, or one joined mesh | 20,000 linked objects | 0.99, 0.95 / 1.07; first frame 1.6 / 3.5 |
| subdivision 4 on what deforms | subdivision 7 | 0.60 / 2.05 (rigid: 0.51 / 0.85) |
| 16 lights | 128, 1024 lights | 0.71 / 1.06, 3.38 |
| leaves as geometry | alpha cards | 0.73 / 1.08 |
| thick hair curves | ribbons, 500,000 strands | 2.34 / 2.83 |

- Textures of 8192 px do not slow frames (0.59 s with or without a limit). A 2048 limit saves 1.9 GB of VRAM and 0.6 s on the first frame.
- `forest_or_city` spends about 5 s per frame before and around sampling, whatever the samples: with 48,000 instances, reduce objects before samples.

## Not worth it

Adaptive sampling with a high cap, cutting bounces, Fast GI, lower denoiser quality, OptiX denoising (still or temporal), path guiding on GPU, BVH and tile options, scrambling distance, biased volumes, upscaling to 1080p, Real-ESRGAN,
SwinIR, x264 `slow` and `veryslow`, PNG compression above 15, EEVEE for metal, glass, interiors or forests.

## Limits

One run per setting, one 12-frame window per scene, mostly slow cameras. Flicker thresholds are our judgment from frames and difference maps, not a viewer test. `rtx-pro-6000` has strong RT cores: on small or RT-less GPUs EEVEE compares better.

## Reproduce

`benchmarks/optimize/`: `plans.py refs`, then `samples`, `denoise`, `paths`, `eevee`, `pixels`, `more`, `locked`, `reflections`, `presets`, `before`, `fast`, `uhd` (render jobs), `measure.py metrics|neural <scenes>`, `collect.py --sync` (table),
`extra.py formats|tips|codecs|temporal|optix`, `sheet.py` (crops), `cost.py`. Sizes: `heights.py`. Data: `benchmarks/data/lowres_quality.json`, `benchmarks/data/optimize_{sweep,codecs,formats,scene_tips}.json`. All of it cost $58.54 (235 jobs).
