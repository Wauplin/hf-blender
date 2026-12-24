---
name: hf-blender
description: Make videos with Blender on Hugging Face Jobs, from an idea to a finished MP4, with the price and duration known before paying. Use when the user asks for a 3D video, animation, motion graphics, product shot, social ad, seamless loop, explainer or title sequence made with Blender or rendered in the cloud; wants to render a .blend file or a bpy script faster or without a GPU; asks what a Blender render would cost or how long it would take; or mentions hf-blender, `hf blender` or film.toml. Not for editing filmed footage, for generative video models, or for driving an open Blender window.
---

# Blender videos on Hugging Face Jobs

You write the scenes in Python, `hf blender` renders them on rented GPUs. Nothing to install locally but the CLI: no Blender, no GPU, no ffmpeg.
**Jobs cost the user real money.** You are responsible for the price, for the look, and for leaving nothing running.

```bash
hf extensions install Wauplin/hf-blender && hf blender doctor     # already installed: hf extensions update blender
```

`doctor` must say `ok` on every line. Not logged in: ask the user to run `hf auth login`. Jobs refused for lack of credits: the user adds some, you cannot.

## Workflow

Do the steps in order. Each one is cheap compared to the next, and catches what would be expensive there.

**1. Brief.** You need: subject, message, length, format (16:9, 9:16, 1:1), where it will be seen, mood, budget. Ask at most one round of questions, only for what
changes the film. Otherwise assume, and say what you assumed: 10 s, 1080p, 30 fps, 16:9 (9:16 for a social feed), under $3 for the whole project.
For a phone, a feed or an approval, 720p is enough: half the price for heavy Cycles scenes, no real saving for light EEVEE ones (stay in 1080p). 480p: tests only.

**2. Storyboard.** Write it before any code: one line per shot with its length, what is seen, what moves, the camera, the light, the words. 2 to 5 s per shot, **one idea and one main
movement per shot**. Choose one palette, one or two fonts, one or two kinds of transition. For a precious brief, show it to the user first.

**3. Build.** Start from the film that works, then replace its shots one at a time:

```bash
hf blender film init my-film && hf blender film check my-film     # check is free: errors, timeline, frames to render
```

`film.toml` holds timing, words, colours, sound; `shots/<id>.py` builds one scene with `def build(ctx)`. Read `my-film/film.toml` and one shot, then
[film.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/film.md) for all keys. Before writing bpy: [references/bpy.md](references/bpy.md), your memory of older Blender versions is wrong in places.
A single scene or a `.blend` needs no film: see [below](#one-scene-or-a-blend).

**4. Look: stills.** Full size and quality, about $0.01 on a T4, under a minute.

```bash
hf blender film still my-film --at stack:2,garden:1.5             # shot:seconds -> my-film/out/stills/*.jpg
```

**Open every picture and criticise it** with [references/art-direction.md](references/art-direction.md). Fix, render again. The first picture is never good enough: expect 3 to 10 rounds.
Judge the real engine: EEVEE and Cycles do not give the same light. Do not go on until each shot has one still that you would publish.

**5. Timing: animatic.** The whole film, small, 6 pictures per second of film, in EEVEE. **It judges timing and framing only**: metal, glass and light look wrong in it
(a visor may be black). Judge those on the stills of step 4.

```bash
hf blender film preview my-film                                    # my-film/out/preview/contact.jpg and film.mp4
```

Look at `contact.jpg`: reading order, framing, words long enough to be read twice, transitions. About 1 min and $0.01 for light scenes on a T4; heavy ones cost more.

**6. Motion.** You cannot watch a video, so look at consecutive pictures: a sheet of the preview, then stills a few hundredths of a second apart where something moves fast.

```bash
ffmpeg -i my-film/out/preview/film.mp4 -vf "fps=6,scale=320:-1,tile=8x8" -frames:v 1 motion.jpg      # if ffmpeg is there
hf blender film still my-film --at detail:1.00,detail:1.04,detail:1.08
```

Look for: jumps, things that pop, objects that pass through each other, a camera that starts or stops dead, a subject that leaves the frame.

**7. Price.** Always before the final render.

```bash
hf blender film estimate my-film                                   # heavy scenes: --probe rtx-pro-6000
```

On a T4, about 3 minutes for a light film, **4 to 5 for a film in Cycles**: it renders a few frames of each shot. The last sentence is a quote: **repeat it to the user** ("about $0.31, at most $0.41, in about 1m40s"), with what was spent so far (`hf blender costs my-film`). Within the agreed budget, go on.
Above it, stop and ask, with a cheaper option: see [references/optimisation.md](references/optimisation.md). `--budget 0.5` or `--deadline 5m` choose another fleet.
It also prints 720p, 1080p and 4K side by side: show them when the size is still open.

`--shot detail` and `--format 9:16` (one of the film's `formats`) work on `preview`, `estimate` and `render`: one part, with its sound.

**8. Render**, with a cap a little above the "at most":

```bash
hf blender film render my-film --max-usd 0.5                       # my-film/out/film.mp4, poster.jpg, contact.jpg, preview.webp
```

It plans again at launch and may take other GPUs than the estimate: the cap holds. The cap is for this command alone: estimates and stills are not in it, and a second launch gets a new one. A long one: `--detach`, then the `Follow:` command that it prints, with `--wait`.

**A 720p proof first**, when the final is in 4K, or when the user doubts a heavy film:

```bash
hf blender film render my-film --resolution 720p --max-usd 1      # my-film/out/720p/film.mp4, a finished film
```

It ends with `4K would cost about $X, at most $Y, in about Z` and the command. Show the film, repeat that price, **wait for the yes**, then run the command. Our test: proof $0.55, 4K announced $2.80, billed $2.94.
Nothing is reused between sizes: before a 1080p final, a proof adds about half of its price, so skip it unless there is a doubt.

**9. Look again.** Read `Delivery check` in the output, open `out/contact.jpg` and `out/poster.jpg`. Something wrong: fix that shot only, the others are reused. Words, grade, music: no
frame is rendered again: a minute or more, under a cent (`--fast` takes a larger CPU).

**10. Deliver and stop.**

```bash
hf blender status                                                  # must not list a run of yours
hf blender stop <run id>                                           # if it does
hf blender costs my-film                                           # the real bill
```

Tell the user: the file, the link to the studio that the render printed (their projects, versions and prices on a page), the real price and time, what you assumed, known flaws, how to change it. If there is music, say that you could not listen to it.

## Golden rules

1. **Say the price before, the bill after.** `--max-usd` on every render, `--timeout` on jobs that you start yourself.
2. **Never call a picture good that you did not open.** Same for motion and consecutive frames.
3. **Same code, same scene.** Every worker builds the scene alone: only `ctx.rng` for chance, no clock, no download, no simulation that is not baked.
4. **Text goes in `film.toml`**, not in 3D, unless it is an object of the scene. Changing it is then free.
5. **One change at a time** once the look is good. A helper used by all shots renders them all again.
6. **Less.** Fewer objects, colours, movements and effects, each one better.
7. **Do not touch other jobs** of the account. `hf blender stop --all` stops every hf-blender run, also those of other agents: use the run id.

## Decisions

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

**GPU.** Leave it to `estimate`. By hand: under 1 s per frame `t4-small` or `l4x1`; above 5 s `rtx-pro-6000`; never `a100-large` or `h200`. CPU jobs ($0.01 to $0.03/h) work and are no saving: a frame takes at least 20 times longer, for the same bill or more ([measured](https://github.com/Wauplin/hf-blender/blob/main/docs/hardware.md#rendering-on-cpus)).

**One job or many.** More jobs save time and cost about one billed minute each: worth it while each still has 2 minutes of frames. Fleets of T4, L4, A10G or L40S often arrive incomplete,
RTX PRO 6000 rarely. One frame never needs more than one GPU.

**Price before anything exists** (10 s, 30 fps, final render only, extrapolated), 720p / 1080p / 4K: motion graphics about $0.10 for each, social ad in EEVEE $0.11 / $0.15 / $0.32,
product in Cycles $0.30 / $0.60 / $2, interior $1 / $1.90 / $6.60, fog at `high` $3.40 / $7.20 / $26.
Twice the length, about twice the price. The whole project costs 2 to 10 times the final. [Table](https://github.com/Wauplin/hf-blender/blob/main/docs/costs.md).

## One scene, or a .blend

```bash
hf blender still    scene.blend --at 1,60,120                      # JPGs in hf-blender-out/
hf blender estimate scene.blend --frames 1-240
hf blender render   scene.blend --frames 1-240 --max-usd 1 --out out
```

The same with `scene.py` that has a `build(ctx)` ([scenes.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/scenes.md)); `hf blender init my-scene` writes one. Files that it needs: `--assets`.
Pack the textures of a `.blend`, or send them with `--assets`: a relative path is not enough. It renders at its own size, `resolution_percentage` included; `--size` replaces both.
The frames: [references/storage.md](references/storage.md). A `.blend` runs the code inside it: open only files that the user trusts. Seamless loop: `--finish loop`.

## Read when you need it

| File | When |
|---|---|
| [references/bpy.md](references/bpy.md) | before writing bpy: what changed up to Blender 5.2, traps, the kit |
| [references/art-direction.md](references/art-direction.md) | each time you look at a picture |
| [references/optimisation.md](references/optimisation.md) | too slow, too dear, or noisy |
| [references/simulation.md](references/simulation.md) | cloth, rigid bodies, fluids, loops |
| [references/audio.md](references/audio.md) | music, effects, a voice (`hf blender film narrate`), captions |
| [references/storage.md](references/storage.md) | come back to a project, find files, free space |
| [references/troubleshooting.md](references/troubleshooting.md) | an error, a black frame, a run that does not move |
| [references/parts.md](references/parts.md) | the image, the kit, the post or the sound without the rest |

`--json` on every command that reads gives the same data for programs.
