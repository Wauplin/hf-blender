# Pictures

For one picture, or the same place in several versions to choose from. Start here before any video. One command, no project file:

```bash
hf scene image robot.blend --draft            # small, 1 to 4 cents, a minute or several: how it looks, and the price of the finished one
hf scene image robot.blend                    # out/images/robot.png
```

It takes a `.blend`, or a [`.py` with a `build(ctx)`](scenes.md) (`hf scene init my-picture` writes one). Nothing to install but the CLI, no GPU at home.

[![A red pocket radio on red steps, with shadows of palm leaves](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/radio-tomato-16x9.webp)](../examples/images/README.md)

*[Four examples](../examples/images/README.md), with their code: this radio (nine pictures, 1m08s, $0.46), a poster, a cut-out, a miniature in 8K.*

## What you want, what you type

| | |
|---|---|
| One picture | `hf scene image robot.blend` |
| Several angles | `--camera Front,Side`, or `--camera all`: one picture for each camera of the file |
| Several moments of an animation | `--at 1,60,120` |
| Versions to compare: plans, colours, shapes | `--vary colour=tomato,moss,cobalt` with a `.py` that reads `ctx.params["colour"]` |
| The formats of a campaign | `--size 16:9,square,story,a3` |
| A cut-out, to place on another page | `--transparent`: the object and its shadow. `--transparent clean`: no shadow |
| A poster | `--size a3 --text "Night market\|Every Friday, 6 pm"`, or [`--text poster.toml`](#text) |
| Retouching | `--color-depth 16` (a PNG with 16 bits), or [`--format exr`](#files) |
| Your own values for the scene | `--params '{"cap": "red"}'`: the same for all pictures, and not in their names |

A name that the scene never reads, like `--vary color=` when it says `colour`, is refused before anything is paid. Options multiply: three colours in three sizes are nine pictures, on as many GPUs as it is worth. A page with all of them comes with the files: `contact.jpg`.

**Sizes**: `hd`, `4k`, `8k`; `square`, `portrait` (4:5), `story` (9:16) or any ratio like `3:2`, with a short side of 2160; paper from `a6` to `a1` and `letter` at 300 dpi, upright,
`a3-wide` lying down, `a1@150` for less dpi; or pixels, `1200x630`. Without `--size`: the size of the `.blend`, 4K for a `.py`.

**The framing follows the shape**: the square in the middle of the picture shows the same in every size, the rest opens around it. Blender alone would shrink the object in a square
and cut it in a story. A script that reads `ctx.width` or uses `kit.camera.distance_for` frames each shape itself, and is left alone.

## The draft, then the price

`--draft` keeps the light, the materials and the engine: only the size (720 pixels on the short side) and the samples (64) go down. So it can be judged, unlike the raw draft of a film.
It is a little soft; small text and fine grain are not in it. It ends with the price of the finished pictures, measured on it, and the command to type:

```text
27s, $0.014 (said before: about $0.01)
Finished: 1 picture on 1 x rtx-pro-6000: about $0.09, usually under $0.11, in about 48s (from the times of its pictures so far).
  hf scene image echeveria.py --transparent
```

Without a draft the price is a rule of thumb, which can be wrong by three times. Nothing goes above `--max-usd`, **$1 unless you say more**: what will probably cost more is not started, and a run
stops at the cap.

**A finished picture is not paid twice.** Ask for one more size and only that one is rendered. A `--text` on it, other words, or `--format jpg` after a PNG, renders nothing: a CPU job makes the file from the picture in your bucket,
for less than a cent.

## What to expect

Measured on 25 December 2026 with `hf scene image` and its defaults (4K, 256 samples, Cycles), on three [benchmark scenes](../benchmarks/scenes). The wait goes from the command to the files on the disk.

| | Flat shapes | Product shot | Photoreal interior |
|---|---|---|---|
| Draft | 32 s, $0.01 | 30 to 41 s, $0.01 | 41 to 75 s, $0.01 |
| 1 picture | 39 s, $0.05 | 49 s, $0.05 | 80 s, $0.09 |
| 4 pictures | | 59 s, $0.28 | 1m43s, $0.37 |
| 12 pictures | 65 s, $0.28 | 1m40s, $0.37 | 1m37s, $1.10 |
| 50 pictures | | 2m53s, $0.92 | |

A draft of all versions and views together: 1 to 4 cents, in a minute, or several when GPUs are busy.
<a id="many-small-pictures"></a>75 small maps of the [square](../examples/places/README.md#a-square-in-july) (600 x 600, 32 samples): 2m29s and $0.33 on 50 `t4-small`, announced as about $0.17, usually under $0.36. Each GPU is paid for a whole minute; since then the tool takes fewer of them.

One run of each, so count on differences of a minute when GPUs are scarce. The four [examples](../examples/images/README.md#time-and-price) are real pictures, with their times.
The first command on a `.blend` also opens it on a CPU, to know its cameras and its size: about 30 seconds, less than a cent, once for each version of the file.

**Which GPU.** You do not choose. Startup and the minute that one pays anyway matter more than the speed of the GPU for one picture, so finished ones go to `rtx-pro-6000`: the fastest, the only fast one that comes in
tens, and no dearer per picture. Seconds and dollars of GPU time for one 4K picture with 256 samples, without the start of the job:

| | t4-small | l4x1 | l40sx1 | rtx-pro-6000 |
|---|---|---|---|---|
| Flat shapes | 18 s, $0.002 | 8.7 s, $0.002 | 5.1 s, $0.003 | 4.2 s, $0.003 |
| Product shot | 108 s, $0.012 | 46 s, $0.010 | 17 s, $0.009 | 14 s, $0.011 |
| Photoreal interior | 487 s, $0.054 | 196 s, $0.044 | 60 s, $0.030 | 49 s, $0.037 |
| Forest | 412 s, $0.046 | 171 s, $0.038 | 58 s, $0.029 | 43 s, $0.033 |
| Fog | 723 s, $0.080 | 241 s, $0.054 | 75 s, $0.037 | 58 s, $0.044 |

An L40S waited 93 to 219 s in the queue that day, an rtx-pro-6000 about 7. 8K takes about 4 times longer than 4K (18 to 227 s on an rtx-pro-6000, less than 10 GB of its memory).
A CPU is no way to save: 2 minutes for a small product shot (1080p, 64 samples) and 21 for the interior, against 2 and 4 seconds.

**One heavy picture on several GPUs?** Not offered. We tried it on a picture of 6 minutes (4K, 2048 samples): four GPUs with a quarter of the samples each needed about 2 minutes instead of 7, for twice the price ($0.64
instead of $0.32), and Blender could not denoise the merged file. At the default settings a 4K picture takes less than a minute anyway.

Raw data: [quality](../benchmarks/data/image_quality.json), [times](../benchmarks/data/image_times.json), [runs](../benchmarks/data/image_runs.json), [splitting](../benchmarks/data/image_split.json).

## Samples

Leave them alone first. At 4K, **256 samples and the denoiser look like a picture with 8192 at 100% zoom** in six of our seven scenes; we compared the crops by eye, and the errors ([FLIP](../benchmarks/data/image_quality.json)) agree. A `.blend` keeps its own number.

- Light through glass or water (caustics), many small lights in a dark room: `--samples 2048` or more. At 256 the bright lines in the shadow of the glass are blurred.
- Four times the samples is four times the time, and is rarely seen elsewhere.
- `--noise 0.02` stops each pixel when it is clean enough: about as good as 256 samples, as fast on simple pictures and up to 6 times slower on hard ones, so nobody can say the price before. It is not the default.
- `--engine eevee` is another picture, not a faster one: light does not bounce the same way. It takes 2 s for flat shapes, where it looks the same.

## Cut-outs

`--transparent` finds what fills the corners of the picture (floor, wall, backdrop), makes it invisible, and keeps its light and the shadow on it. It says what it took: `Cut out, only the shadow stays: Floor`.
A scene that has its own shadow catchers or holdouts is respected. The command warns when the background is still there, or when the shadow is cut by the border.

- One shadow looks better than three: keep it for the main light, and set `light.data.use_shadow = False` on the others.
- Shadow cut by the border: move the camera back, raise the light, or `--transparent clean`.
- PNG or WebP. EEVEE has no shadow catcher: it always gives `clean`.

## Text

`--text "Title|A line under it"` writes at the top of the picture, dark or light, whichever reads better there. For more, a `poster.toml`, with the same words as a [film](film.md#text):

```toml
palette = "midnight"            # or [palette] with bg, ink, muted, accent

[fonts]
display = "Instrument Serif"    # or MyFont.ttf, a file next to this one

[[text]]
text = "The Long Tide"
kicker = "Songs from the sea"
position = "top"
size = 178                      # thousandths of the short side; too long a line breaks: look at a draft
[[text]]
style = "subtitle"              # better than `detail` for a date or a place: it has its own size
text = "14 June, from sunset"
position = "bottom"

[grade]                         # optional: grain, vignette, contrast...
grain = 0.1
```

Fonts by name: Inter, Space Grotesk, Bricolage Grotesque, Instrument Serif (and Italic), Anton, JetBrains Mono. `only = ["story"]` keeps a text for some sizes, `portrait = { size = 120 }` changes it in the tall ones. Keep a calm area in the scene for the words. Changing them later renders nothing. Not with `--transparent`, EXR or 16 bits.

## Files

```text
out/images/                 next to the scene (--out for another folder)
  can-lemon-square.png      <scene>-<camera>-<variant>-<frame>-<cutout>-<text>-<size>: only what you asked for
  contact.jpg               all of them on one page
  images.json               how each was made: size, samples, seed, camera, parameters, GPU, seconds
  draft/                    never replaces a finished picture
```

A change in the scene, other words or more samples **replace** the picture of the same name. To keep both, give `--out` another folder, or make them variants. (The bucket keeps the earlier ones, in `runs/`.)
The same names are in your bucket, always at the same address: `<project>/latest/images/`. A scene of a film folder uses the project of its film. The [studio](https://wauplin-hf-scene-studio.static.hf.space) shows them side by side, with their versions and what each cost.
`hf scene clean` never deletes a finished picture. Commands that end at the same moment on one project can leave a picture out of the list `latest/images/images.json`: the file is there, and `runs/<run>/out/images.json` says how it was made.

- **PNG** is the default: exactly what Blender wrote, with the dpi of a paper size. `--format webp` or `jpg` for the web.
- **EXR** holds light, not colours (scene linear, half float, before the view transform): for a compositor or a raw converter, not for a web page. A preview in true colours stays in the bucket.
- The paper sizes have no bleed. A printer who wants 3 mm: ask for `3579x5031` instead of `a3`.

## For agents and programs

`--json` prints one object: `images` (each with `path`, `link`, `width`, `height`, `bytes`, `params`...), `contact`, `link`, `warnings`, `cost_usd`, `wait_s`, `estimate`, and after a draft `finished`, the price to say.
`--detach` comes back once the jobs have started.

```python
# uv run --with git+https://github.com/Wauplin/hf-scene my_script.py
from hf_scene.images import render_images

result = render_images("can.py", vary={"flavour": ["lemon", "lime"]}, size="square,story", max_usd=1)
result.files, result.cost_usd, result.warnings
```

The arguments have the names of the options.

## `image` or `still`?

`hf scene still` and `still` give test pictures of a **video**: JPGs with the look and the size of its frames, to judge a shot. `image` gives the picture itself.
