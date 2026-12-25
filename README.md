# hf-blender

**Your coding agent makes a Blender video, or a picture, on Hugging Face Jobs, and tells you the price before you pay.**

> **Agents: read [the skill](skills/hf-blender/SKILL.md) before anything else.** Send the user a raw draft of the whole film, with sound and text, before any full-price render, and go on without waiting. Only pictures wanted: [`hf blender image`](docs/images.md), no film.
> Never write your own farm over raw `hf jobs`: the tool shares the work between many GPUs by itself, also for an existing `.blend` with scripts, or for any command.

[![A paper plane crosses a neon city, a canyon, a clockwork, a reef and a sea of clouds](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1-highlight.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/paper-plane/paper-plane-v1.mp4)

*[Paper Plane](examples/films/paper-plane): 40 seconds in 1080p, path traced with Cycles, made only of Python. The whole film was rendered for $6.20 in 13m37s;
then its clouds shot again for $3.58, and that is the version you see. All iterations included: $22.28. No Blender and no GPU on your machine.*

## Start

You need a Hugging Face account with [credits for Jobs](https://huggingface.co/docs/hub/jobs-pricing), and the [`hf` CLI](https://huggingface.co/docs/huggingface_hub/guides/cli) logged in.

**Ask your agent.** Paste this into Claude Code, Codex, Cursor or another agent with a shell:

```text
Read https://raw.githubusercontent.com/Wauplin/hf-blender/main/skills/hf-blender/SKILL.md and follow it.
Make me a 10-second video: <what it shows, for whom, the mood, where it will be posted>.
Send me a rough draft of the whole video early, and go on without waiting. Tell me the price and the time before the final render. Stay under $3 in total.
```

**Only a picture, or a few?** The same first line, then: `Make me a picture: <what it shows, the mood, where it will be used, which sizes>.` Or without an agent, from a `.blend` or a Python scene:

```bash
hf blender image robot.blend --draft          # small, half a minute, about a cent; says the price of the finished one
hf blender image robot.blend                  # out/images/robot.png, in its own size. More: docs/images.md
```

**Install it for good:**

```bash
hf extensions install Wauplin/hf-blender      # the command line: hf blender
npx skills add Wauplin/hf-blender             # the skill, for any agent
```

**See your projects.** [**hf-blender studio**](https://wauplin-hf-blender-studio.static.hf.space) shows your films and pictures, their versions, what each shot cost and what you can delete. Sign in with Hugging Face: it finds your bucket by itself.

**Or do it yourself.** The scenes are Python, usually written by an agent with the skill: this film has some to change. Four commands to a first video:

```bash
hf blender film init my-film                  # a small film, ready to edit
hf blender film draft my-film                 # the whole film, small and raw, with sound: a link to share
hf blender film estimate my-film              # measures 15 frames, prints the prices
hf blender film render my-film --max-usd 1    # my-film/out/film.mp4
```

The draft costs a few cents ([measured](docs/draft.md): 1m19s and $0.04 for 10 s of film, 1m41s and $0.11 for 90 s, on L4 GPUs). We ran the two others: the estimate took 2m44s and $0.02, the render 1m50s and $0.37, for 10 seconds in 1080p with titles, transitions and music.

**Tested on a new agent, given only this README**: first picture after 6 minutes, animatic after 11, finished film after 26m33s: 15 s in 1080p, four shots, titles and music.
$1.10 in all. The final render took 3m12s and $0.92; 2m52s and $0.93 were estimated. It is the space museum below.

## Pictures

<table align="left"><tr><td><a href="examples/images"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/images/radio-tomato-16x9.webp" width="380" alt="A red pocket radio on red steps, with shadows of palm leaves"></a><br><b><a href="examples/images/product/radio.py">Radio</a></b>, three colours in three formats, 4K:<br>9 pictures, 1m08s, $0.46</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/images/book-nook-8k.png"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/images/book-nook.webp" width="380" alt="A lamplit alley in a wooden box between old books"></a><br><b><a href="examples/images/miniature/book_nook.py">Book nook</a></b>, in 8K:<br>2m07s, $0.14</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/images/tide-a3.png"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/images/tide.webp" width="242" alt="A poster of cut paper: a boat, a low sun, a whale"></a><br><b><a href="examples/images/poster">Poster</a></b>, A3 at 300 dpi:<br>1m12s, $0.09</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/images/echeveria-square.png"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/images/echeveria.webp" width="242" alt="A succulent in a stoneware pot, without background"></a><br><b><a href="examples/images/cutout/echeveria.py">Cut-out</a></b>, with its shadow:<br>35 s, $0.05</td></tr></table>

<br clear="all">

All cameras of a file, variants of a colour, a poster with its words, a transparent background, sizes by name (`--size 16:9,square,story,a3`), 16 bits or EXR for retouching: **[pictures](docs/images.md)**.
One 4K picture takes 40 to 80 seconds and costs 5 to 9 cents; fifty product shots took 2m53s and $0.92 ([measured](docs/images.md#what-to-expect)).

## Films

Every picture links to the full video. Times and prices are those of the final render, read back from the Jobs API.

<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/space-museum/space-museum-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/space-museum/space-museum-v1.webp" width="380" alt="A museum of space: a ringed planet hangs in a hall, a helmet reflects the Earth"></a><br><b>Space museum</b>, by the new agent, 15 s:<br>3m12s, $0.92</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-highlight-v1.webp" width="380" alt="A paper boat sails through a paper world"></a><br><b><a href="examples/films/how-it-works">How it works</a></b>, 39 s with a voice, EEVEE:<br>2m52s, $0.18</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-9x16-v2.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-highlight-v2.webp" width="380" alt="A can of citrus drink slams into a pool of juice"></a><br><b><a href="examples/films/social-ad">Social ad</a></b>, 14 s in 9:16, 1:1 and 16:9<br><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-eevee-9x16-v2.mp4">EEVEE</a>: 6m44s, $0.30 for the three<br><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/social-ad/solzu-cycles-9x16-v2.mp4">Cycles</a>: 5m27s, $1.47 for the three</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/readme/first-film-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/readme/first-film-1.webp" width="380" alt="A small totem builds itself, then a garden of them"></a><br><b><a href="src/hf_blender/film/templates/totem">The film of <code>film init</code></a></b>, 10 s: 1m50s, $0.37</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/transitions.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/transitions-preview.webp" width="380" alt="Twelve transitions"></a><br><b><a href="examples/transitions">Every transition</a></b>, 25 s: 4m41s, $0.92<br>New post-production only: 64 s, $0.001</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/daylight-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/daylight-1.webp" width="380" alt="Glass tubes of light: hours of daylight in nine cities"></a><br><b><a href="examples/loops/daylight.py">Daylight</a></b>, a chart in glass, 5 s: 9m11s, $0.27</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/marbles-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/marbles-1.webp" width="380" alt="Marbles bounce on the beat"></a><br><b><a href="examples/loops/marbles.py">Marbles</a></b>, rigid bodies: 2m59s, $0.08</td></tr></table>
<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/twirl-1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/twirl-1.webp" width="380" alt="A silk skirt turns"></a><br><b><a href="examples/loops/twirl.py">Twirl</a></b>, cloth: 1m42s, $0.28</td></tr></table>

<br clear="all">

Heavier scenes, a [benchmark](benchmarks/scenes) each. The price is that of a 5 s shot in 1080p; the stills have more samples than the shots.

<table align="left"><tr><td><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/interior.webp" width="242" alt="Indoor pool under a vault"><br><b>Interior</b>: 4m44s, $1.84</td></tr></table>
<table align="left"><tr><td><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/glass_caustics.webp" width="242" alt="Coloured glass and its caustics"><br><b>Glass</b>: 3m36s, $0.92</td></tr></table>
<table align="left"><tr><td><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/scenes/product.webp" width="242" alt="A red radio"><br><b>Product</b>: 2m04s, $0.21</td></tr></table>

<br clear="all">

## Objects and songs for a scene

A photo or a sentence becomes a 3D object; a sentence makes it move; your words become a song, with its beats and the time of each word. A picture to look at after each step:

```bash
hf blender asset make "a brass desk lamp" --name lamp                  # or a photo: lamp.jpg. Makes assets/lamp/lamp.glb
hf blender asset animate lamp --motion "dances and sings"              # prints the lines for the scene
hf blender song --lyrics monday.txt --style "bouncy indie pop, ukulele"   # prints the lines for film.toml
```

<table align="left"><tr><td><a href="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/generate/monday-lamp-v1.mp4"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/generate/monday-lamp-v1.webp" width="380" alt="A brass lamp on a desk dances and sings about Mondays"></a><br><b>A lamp sings about Monday</b>, 43 s in 1080p, 27 lines of Python:<br>1m47s, $1.65 for the film, about $0.20 for the lamp and the song</td></tr></table>
<table align="left"><tr><td><a href="docs/assets.md"><img src="https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/generate/toys-v1.webp" width="380" alt="A red toy robot, a fox and a kettle"></a><br><b><a href="docs/assets.md">From a sentence or a photo</a></b>:<br>1m30s to 4 min, free quota or about $0.09</td></tr></table>

<br clear="all">

Free [ZeroGPU quota](https://huggingface.co/docs/hub/spaces-zerogpu#usage-tiers) while you have some, else a GPU Job; the command says which one and the price before it starts. The model invents the side that the photo does not show: look at it. The objects shown here were made from sentences, or from pictures that a model drew: we have not tested real phone photos yet.
[What works, what does not](docs/assets.md) · [songs](docs/songs.md)

## What will it cost?

One final render of a 10, 30 or 60 s video at 30 fps, with the default balance between price and waiting: **about (≤ usually under) time from launch to video**.

<!-- cost-table -->
| | | **720p** | **1080p** | **4K** |
|---|---|---|---|---|
| **Motion graphics**<br>flat shapes, EEVEE | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $0.07&nbsp;(≤&nbsp;$0.10)&nbsp;1&nbsp;min<br>$0.18&nbsp;(≤&nbsp;$0.19)&nbsp;1&nbsp;min<br>$0.45&nbsp;(≤&nbsp;$0.64)&nbsp;1&nbsp;min | $0.07&nbsp;(≤&nbsp;$0.10)&nbsp;1&nbsp;min<br>$0.32&nbsp;(≤&nbsp;$0.45)&nbsp;1&nbsp;min<br>$0.35&nbsp;(≤&nbsp;$0.39)&nbsp;1&nbsp;min | $0.25&nbsp;(≤&nbsp;$0.26)&nbsp;1&nbsp;min<br>$0.47&nbsp;(≤&nbsp;$0.58)&nbsp;2&nbsp;min<br>$0.68&nbsp;(≤&nbsp;$0.85)&nbsp;3&nbsp;min |
| **Social ad**<br>[SOLZU](examples/films/social-ad), 10 shots, EEVEE | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $0.15&nbsp;(≤&nbsp;$0.20)&nbsp;1&nbsp;min<br>$0.46&nbsp;(≤&nbsp;$0.53)&nbsp;1&nbsp;min<br>$0.78&nbsp;(≤&nbsp;$1.11)&nbsp;2&nbsp;min | $0.19&nbsp;(≤&nbsp;$0.28)&nbsp;2&nbsp;min<br>$0.57&nbsp;(≤&nbsp;$0.72)&nbsp;2&nbsp;min<br>$0.95&nbsp;(≤&nbsp;$1.21)&nbsp;2&nbsp;min | $0.60&nbsp;(≤&nbsp;$0.68)&nbsp;2&nbsp;min<br>$1.20&nbsp;(≤&nbsp;$1.58)&nbsp;2&nbsp;min<br>$2.18&nbsp;(≤&nbsp;$2.83)&nbsp;3&nbsp;min |
| **Product shot**<br>Cycles, `standard` | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $0.49&nbsp;(≤&nbsp;$0.61)&nbsp;1&nbsp;min<br>$1.17&nbsp;(≤&nbsp;$1.64)&nbsp;2&nbsp;min<br>$1.75&nbsp;(≤&nbsp;$2.26)&nbsp;3&nbsp;min | $0.80&nbsp;(≤&nbsp;$1.11)&nbsp;2&nbsp;min<br>$1.93&nbsp;(≤&nbsp;$2.31)&nbsp;2&nbsp;min<br>$3.62&nbsp;(≤&nbsp;$4.57)&nbsp;3&nbsp;min | $2.75&nbsp;(≤&nbsp;$3.27)&nbsp;2&nbsp;min<br>$6.35&nbsp;(≤&nbsp;$7.31)&nbsp;5&nbsp;min<br>$12&nbsp;(≤&nbsp;$14)&nbsp;7&nbsp;min |
| **Photoreal interior**<br>Cycles, `standard` | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $1.41&nbsp;(≤&nbsp;$1.97)&nbsp;2&nbsp;min<br>$3.34&nbsp;(≤&nbsp;$4.09)&nbsp;3&nbsp;min<br>$5.66&nbsp;(≤&nbsp;$6.90)&nbsp;4&nbsp;min | $2.31&nbsp;(≤&nbsp;$2.99)&nbsp;3&nbsp;min<br>$5.78&nbsp;(≤&nbsp;$7.01)&nbsp;4&nbsp;min<br>$11&nbsp;(≤&nbsp;$13)&nbsp;6&nbsp;min | $7.03&nbsp;(≤&nbsp;$8.09)&nbsp;6&nbsp;min<br>$19&nbsp;(≤&nbsp;$22)&nbsp;12&nbsp;min<br>$35&nbsp;(≤&nbsp;$41)&nbsp;23&nbsp;min |
| **Fog, moving lights**<br>Cycles, `high` | 10&nbsp;s<br>30&nbsp;s<br>60&nbsp;s | $4.06&nbsp;(≤&nbsp;$4.82)&nbsp;4&nbsp;min<br>$10&nbsp;(≤&nbsp;$12)&nbsp;7&nbsp;min<br>$19&nbsp;(≤&nbsp;$23)&nbsp;10&nbsp;min | $7.70&nbsp;(≤&nbsp;$9.24)&nbsp;7&nbsp;min<br>$21&nbsp;(≤&nbsp;$24)&nbsp;11&nbsp;min<br>$39&nbsp;(≤&nbsp;$47)&nbsp;21&nbsp;min | $27&nbsp;(≤&nbsp;$34)&nbsp;18&nbsp;min<br>$75&nbsp;(≤&nbsp;$93)&nbsp;41&nbsp;min<br>$146&nbsp;(≤&nbsp;$184)&nbsp;80&nbsp;min |
<!-- /cost-table -->

- **Not sure? Render it in 720p first**, `--resolution 720p`: the finished film, enough for a feed or a phone. It ends with the price of the same film in 1080p and 4K, measured on it. On the space museum:
  proof $0.55 (and $0.14 to measure it), 4K announced at $2.80, billed $2.94. [When 720p saves money, and when it does not](docs/costs.md#720p-1080p-or-4k).
- 480p costs 20 to 50% less than 720p *(extrapolated, 30 s)*, and saved nothing on a real light film: for quick tests of heavy scenes.
- **Measured**: seconds per frame, at every size for motion graphics, product and interior, at 1080p for the two others. **Extrapolated**: their other sizes, and all fleets, prices and times. Eighteen real runs [check it](docs/costs.md#checked-against-real-runs).
  Your scene will differ by a lot: `hf blender estimate` measures it for a cent or two when it is light.
- "Usually under" is meant to hold in 9 runs out of 10; **`--max-usd` is the only hard limit**. On our 36 checked runs all stayed under it, in price and in time, but some of them served to tune the planner.
  On nine later films in 480p, 720p and 4K, 8 stayed under the figure of that time in price and 6 in time: it is higher since. `--max-usd` refuses to start above a price,
  and stops the run before the minute that would cross it. It counts [one render](docs/costs.md#what---max-usd-does), not the whole project.
- **Iterations cost more than the final render.** The ad above: $1.47 for its last Cycles render, **$10.89** for the whole project. The film below: $0.18, **$1.70** in all.
  Count 2 to 10 times the final. [Details, and how to spend less](docs/costs.md).

## Hardware in five lines

1. Light frames (under 1 s): `t4-small`, $0.40/h, several at once.
2. Heavy frames (over 5 s): `rtx-pro-6000`, $2.75/h, 2.8 to 4.6 times faster than an L4 and the only fast GPU that comes in tens.
3. Never `a100-large` or `h200`: no ray tracing cores, slower than an `l40sx1` and dearer. Nor CPU jobs, from $0.01/h: the whole render costs about the same as on one GPU, or more ([measured](docs/hardware.md#rendering-on-cpus)).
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

**The draft comes first**: all the shots, their real cuts, text and sound, but small and without light effects ([what it leaves out](docs/draft.md#which-look)). You say what is wrong while the agent works on the details. After that only the shots that change are paid again, and words, music and grade cost about a cent.

For the final, a few frames are measured first, on the real scene, to choose the GPUs. Workers then pull frames one by one, so a late or dead one costs little. Encoding runs while frames arrive.
You can close your laptop (`--detach`). Every job has a timeout, the labels `hf-blender=1` and `group=<project>`, and receives no token.

Everything lives in one private bucket, `<you>/blender-projects`:

```text
my-film/
  PROJECT.md                what it is, its last run, how to go on
  shots/hero-1a2b3c4d/      source, assets and frames of one version of a shot
  runs/20261224-0140-film/  one iteration: source, real price, video, logs
  latest/                   draft.mp4, film.mp4, stills/, images/: the last of each, at a fixed address
  source/                   the film folder, as `hf blender film push` sent it
```

A shot is found again by the hash of its content: **a new version only pays for the shots that changed**, and new text, grade or music renders nothing in 3D.

All frames are saved, those of drafts too, and a CPU job makes the video from them: nothing is encoded on your machine. Frames are the heavy part: 2 to 3 MB each in 1080p. When a film is finished, free the space in the [studio](https://wauplin-hf-blender-studio.static.hf.space) or with `hf blender clean my-film --dry-run`:
both list the files, and say what it would cost to render them again. Films, source and prices always stay.

## Take only the part you want

| You have | You take |
|---|---|
| A `.blend` | `hf blender render scene.blend`: a video, nothing else to learn; or `hf blender image scene.blend`: [pictures](docs/images.md) |
| One Python scene | the same, with a [`build(ctx)`](docs/scenes.md) |
| A `.blend` and one script per shot | a film: [`script` and `blend`](docs/film.md) in the same shot |
| A simulation | [`hf blender bake`](docs/simulation.md), once on a CPU |
| Your own command | `hf blender run my-film --flavor t4-small --timeout 10m -- <command>`: labelled, limited, seen by `status`, `stop` and `costs` |
| Your own scripts | the Docker image [`cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1`](runtime): Blender, ffmpeg, warm caches |
| Rendered frames | `hf blender assemble frames/ --fps 24 --audio music.wav`, one CPU job; or the [post-production](docs/film.md#use-only-one-part) alone |
| A photo of an object | `hf blender asset make photo.jpg`: a [GLB](docs/assets.md) for any 3D program |
| Lyrics, or a song that you have | `hf blender song`: the [song, its beats, the time of each word](docs/songs.md) |
| A silent video | the [soundtrack maker](docs/audio.md) alone |

## Limits, and when to use something else

- **Blender is code here.** Objects, products, places, data, abstract worlds: yes. Toys, soft and stylised animals: [from a photo](docs/assets.md). Convincing people, fur and faces that talk: no, take a generative video model.
- **Titles, charts or interface demos in 2D**: Remotion or HyperFrames are lighter. **A machine with a GPU at home**: Blender alone, or Flamenco.
- **No human has listened to the music yet.** It was measured (loudness, tempo, key), not judged. Listen before you publish.
- Prices and times come from one account, on two days of December 2026. GPUs may be scarce when you try.
- Young project: read [how others compare](docs/comparison.md), with prices, before you choose.

## Read more

[All docs](docs/README.md) · [Films](docs/film.md) · [Pictures](docs/images.md) · [3D assets](docs/assets.md) · [Songs](docs/songs.md) · [Costs](docs/costs.md) · [Studio](studio) · [Which GPU](docs/hardware.md) · [Best picture per second](docs/optimization.md) · [The skill](skills/hf-blender/SKILL.md) · [Contribute](CONTRIBUTING.md)

Apache-2.0. Blender is a trademark of the Blender Foundation, which has no part in this project.
