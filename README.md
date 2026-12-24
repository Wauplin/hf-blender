# hf-blender

**Your coding agent makes a Blender video on Hugging Face Jobs, and tells you the price before you pay.**

<!-- HERO SLOT: the film "Paper Plane" (examples/films/paper-plane) is still rendering. When it is published, replace the picture and the
     line under it with a WebP under 5 MB linked to its MP4, with its real time and cost. New file name for each version: GitHub caches for a year. -->
[![Four seamless loops: a silk skirt, marbles on a beat, an opening flower, an island at night](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/readme/strip-1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/readme/strip-1.mp4)

*Four of the [loops](examples/loops), 5 to 6 seconds each. Their final renders cost $0.08 to $0.28 and took 1.5 to 8 minutes. No Blender and no GPU on your machine.*

## Start

You need a Hugging Face account with [credits for Jobs](https://huggingface.co/docs/hub/jobs-pricing), and the [`hf` CLI](https://huggingface.co/docs/huggingface_hub/guides/cli) logged in.

**Ask your agent.** Paste this into Claude Code, Codex, Cursor or another agent with a shell:

```text
Read https://raw.githubusercontent.com/Wauplin/hf-blender/main/skills/hf-blender/SKILL.md and follow it.
Make me a 10-second video: <what it shows, for whom, the mood, where it will be posted>.
Show me stills first. Tell me the price and the time before the final render. Stay under $3 in total.
```

**Install it for good:**

```bash
hf extensions install Wauplin/hf-blender      # the command line: hf blender
npx skills add Wauplin/hf-blender             # the skill, for any agent
```

**Or do it yourself.** Three commands to a first video:

```bash
hf blender film init my-film                  # a small film that works as it is, ready to edit
hf blender film estimate my-film              # measures 15 frames, prints price and time of every fleet
hf blender film render my-film --max-usd 1    # my-film/out/film.mp4
```

We ran exactly this: the estimate took 2m44s and $0.02, the render 1m50s and $0.37, for 10 seconds in 1080p with titles, transitions and music.

## Made with it

Every picture links to the full video. Times and prices are those of the final render, read back from the Jobs API.

| | |
|---|---|
| [![A can of citrus drink slams into a pool of juice](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-highlight-v2.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-9x16-v2.mp4) | [![A small totem builds itself, then a garden of them](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/readme/first-film-1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/readme/first-film-1.mp4)<br>**[The film of `film init`](src/hf_blender/film/templates/totem)**, 10 s: 1m50s, $0.37<br><br>[![Twelve transitions](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/transitions-preview.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/transitions.mp4)<br>**[Every transition](examples/transitions)**, 25 s: 4m41s, $0.92<br>The same with new post-production only: 64 s, $0.001 |
| **[Social ad](examples/films/social-ad)**, 14 s in 9:16, 1:1 and 16:9<br>[EEVEE](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-eevee-9x16-v2.mp4): 6m44s, $0.30 for the three<br>[Cycles](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-9x16-v2.mp4): 5m27s, $1.47 for the three | [![Glass tubes of light: hours of daylight in nine cities](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/daylight-1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/daylight-1.mp4)<br>**[Daylight](examples/loops/daylight.py)**, a chart in glass, 5 s: 9m11s, $0.27 |
| [![Marbles bounce on the beat](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/marbles-1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/marbles-1.mp4)<br>**[Marbles](examples/loops/marbles.py)**, rigid bodies: 2m59s, $0.08 | [![A silk skirt turns](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/twirl-1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/twirl-1.mp4)<br>**[Twirl](examples/loops/twirl.py)**, cloth: 1m42s, $0.28 |

Heavier scenes, a [benchmark](benchmarks/scenes) each. The price is that of a 5 s shot in 1080p; the stills have more samples than the shots.

| | | |
|---|---|---|
| ![Indoor pool under a vault](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/interior.webp)<br>**Interior**: 4m44s, $1.84 | ![Coloured glass and its caustics](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/glass_caustics.webp)<br>**Glass**: 3m36s, $0.92 | ![A red radio](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/product.webp)<br>**Product**: 2m04s, $0.21 |

## What will it cost?

One final render at 30 fps, with the default balance between price and waiting: **about (≤ at most), time from launch to video**.

<!-- cost-table -->
| | | **10 s of video** | **30 s of video** | **60 s of video** |
|---|---|---|---|---|
| **Motion graphics**<br>flat shapes, EEVEE | 720p<br>1080p<br>4K | $0.06 (≤ $0.08), 1 min<br>$0.09 (≤ $0.09), 1 min<br>$0.09 (≤ $0.11), 2 min | $0.13 (≤ $0.17), 1 min<br>$0.18 (≤ $0.18), 1 min<br>$0.26 (≤ $0.31), 3 min | $0.22 (≤ $0.28), 2 min<br>$0.28 (≤ $0.28), 2 min<br>$0.50 (≤ $0.55), 3 min |
| **Social ad**<br>[SOLZU](examples/films/social-ad), 10 shots, EEVEE | 720p<br>1080p<br>4K | $0.13 (≤ $0.13), 2 min<br>$0.15 (≤ $0.20), 2 min<br>$0.32 (≤ $0.38), 3 min | $0.27 (≤ $0.28), 3 min<br>$0.34 (≤ $0.38), 3 min<br>$0.94 (≤ $1.15), 4 min | $0.44 (≤ $0.54), 4 min<br>$0.59 (≤ $0.67), 5 min<br>$1.65 (≤ $1.93), 6 min |
| **Product shot**<br>Cycles, `standard` | 720p<br>1080p<br>4K | $0.29 (≤ $0.37), 3 min<br>$0.61 (≤ $0.74), 3 min<br>$1.97 (≤ $2.20), 5 min | $0.86 (≤ $1.10), 3 min<br>$1.61 (≤ $1.84), 4 min<br>$5.22 (≤ $5.97), 11 min | $1.44 (≤ $1.65), 5 min<br>$2.93 (≤ $3.21), 6 min<br>$10 (≤ $12), 14 min |
| **Photoreal interior**<br>Cycles, `standard` | 720p<br>1080p<br>4K | $0.92 (≤ $1.10), 3 min<br>$1.67 (≤ $1.93), 6 min<br>$5.96 (≤ $6.88), 12 min | $2.40 (≤ $2.75), 5 min<br>$4.64 (≤ $5.05), 10 min<br>$18 (≤ $20), 16 min | $4.32 (≤ $5.05), 9 min<br>$9.11 (≤ $10), 12 min<br>$34 (≤ $39), 31 min |
| **Fog, moving lights**<br>Cycles, `high` | 720p<br>1080p<br>4K | $3.36 (≤ $4.04), 9 min<br>$7.19 (≤ $8.21), 11 min<br>$26 (≤ $31), 24 min | $9.69 (≤ $11), 13 min<br>$20 (≤ $23), 18 min<br>$75 (≤ $87), 68 min | $19 (≤ $22), 17 min<br>$39 (≤ $43), 35 min<br>$147 (≤ $172), 2.2 h |
<!-- /cost-table -->

- **Measured**: seconds per frame at 1080p, on scenes of ours. **Extrapolated**: 720p, 4K, fleets, prices and times. Thirteen real runs [check it](docs/costs.md#checked-against-real-runs).
  Your scene will differ by a lot: `hf blender estimate` measures it for a cent or two when it is light.
- "At most" holds in 9 runs out of 10. `--max-usd` is the real limit: it refuses to start above it, and stops the run when it is reached.
- **Iterations cost more than the final render.** The ad above: $1.47 for its last Cycles render, **$10.89** for the whole project. The film below: $0.18, **$1.70** in all.
  Count 2 to 10 times the final. [Details, and how to spend less](docs/costs.md).

## Hardware in five lines

1. Light frames (under 1 s): `t4-small`, $0.40/h, several at once.
2. Heavy frames (over 5 s): `rtx-pro-6000`, $2.75/h, 3 to 5 times faster than an L4 and the only fast GPU that comes in tens.
3. Never `a100-large` or `h200`: no ray tracing cores, slower and dearer.
4. Each started clock minute of each job is billed. More GPUs save time, and cost about one minute each.
5. The GPUs that are free at that moment are the main uncertainty in the time. You do not choose any of this: [`estimate`](docs/hardware.md) does.

## How it works

[![A paper boat sails through six places of a paper world: write, price, fleet, film, bill, change](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-highlight-v1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-v1.mp4)

*[The same in 39 seconds](examples/films/how-it-works), with voice and captions, made with hf-blender: 2m52s, $0.18 on one GPU.*

```mermaid
flowchart LR
  A["Your machine<br>film.toml + Python<br>or a .blend"] -->|"hf blender"| B[("Your private bucket")]
  B --> C["Coordinator<br>small CPU job"]
  C -->|"next frame?"| D["GPU jobs<br>Blender 5.2"]
  D -->|"frames"| C
  C -->|"transitions, text,<br>grade, sound, MP4"| B
```

A few frames are measured first, on the real scene, to choose the GPUs. Workers then pull frames one by one, so a late or dead one costs little. Encoding runs while frames arrive.
You can close your laptop (`--detach`). Every job has a timeout, and receives no token.

Everything lives in one private bucket, `<you>/blender-projects`:

```text
my-film/
  PROJECT.md                what it is, its last run, how to go on
  shots/hero-1a2b3c4d/      source, assets and frames of one version of a shot
  runs/20261224-0140-film/  one iteration: source, settings, real time and price, video, contact sheet, logs
```

A shot is found again by the hash of its content: **a new version only pays for the shots that changed**, and new text, grade or music renders nothing in 3D.

## Take only the part you want

| You have | You take |
|---|---|
| A `.blend` | `hf blender render scene.blend`: a video, nothing else to learn |
| One Python scene | the same, with a [`build(ctx)`](docs/scenes.md) |
| A simulation | [`hf blender bake`](docs/simulation.md), once on a CPU |
| Your own scripts | the Docker image [`hf.co/spaces/Wauplin/hf-blender-runtime`](runtime): Blender, ffmpeg, warm caches |
| Rendered frames | the [post-production](docs/film.md#use-only-one-part) alone |
| A silent video | the [soundtrack maker](docs/audio.md) alone |

## Limits, and when to use something else

- **Blender is code here.** Objects, products, places, data, abstract worlds: yes. Convincing people and animals: no, take a generative video model.
- **Titles, charts or interface demos in 2D**: Remotion or HyperFrames are lighter. **A machine with a GPU at home**: Blender alone, or Flamenco.
- **No human has listened to the music yet.** It was measured (loudness, tempo, key), not judged. Listen before you publish.
- Prices and times come from one account, on two days of December 2026. GPUs may be scarce when you try.
- Young project: read [how others compare](docs/comparison.md), with prices, before you choose.

## Read more

[All docs](docs/README.md) · [Films](docs/film.md) · [Costs](docs/costs.md) · [Which GPU](docs/hardware.md) · [Best picture per second](docs/optimization.md) · [The skill](skills/hf-blender/SKILL.md) · [Contribute](CONTRIBUTING.md)

Apache-2.0. Blender is a trademark of the Blender Foundation, which has no part in this project.
