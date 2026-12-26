# Films

A film is a folder: `film.toml` says what happens when, one Python file per shot builds the 3D scene. Transitions, text,
grade and sound are added after the render, so changing them never renders a shot again.

```bash
hf blender film init my-film        # a small film that works as it is
hf blender film check my-film       # free: validates, prints the timeline
hf blender film draft my-film       # the whole film in about a minute, raw, for a few cents: show this first
hf blender film still my-film --at 0.5,detail:1.2   # finished pictures at full quality, to judge the look. A text that is entering looks broken in a still: take a moment 1 s later
hf blender film estimate my-film    # price and duration of every fleet; heavy shots: --probe rtx-pro-6000
hf blender film render my-film      # only renders what changed
hf blender film render my-film --resolution 720p             # the same film, smaller, in out/720p/, then the price in 1080p and 4K
hf blender film render my-film --shot detail --format 9:16   # one shot in one format, with its sound, in out/detail/
hf blender film narrate my-film     # speaks audio/narration.txt, see Narration
hf blender film push my-film        # keeps film.toml, the shots and assets in the bucket, in <project>/source/
```

The film of `init`, rendered: [16:9](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/balance.mp4), [9:16](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/balance-9x16.mp4). Work in that order, and look at `out/draft/contact.jpg` before paying for the render. Judge materials and light on `film still`, which uses the
real engine and has the frames of one call rendered by several GPUs. Nearly black frames and cameras inside of an object are reported.

**The draft** has the true timing, cameras, transitions, text and sound, in 480p with every picture of the film (24 per second at most; `--resolution`, `--fps`). Light and materials are raw:
`cycles` with 4 samples and direct light, or `eevee` for a film made for it and for shots with so much geometry that Cycles would spend seconds
preparing each frame ([draft.md](draft.md) has the measures). When no GPU comes within a minute, CPUs draw it (not with `--detach` or `--flavor`): for light scenes
`--flavor cpu-upgrade` is as fast and several times cheaper, interiors need a GPU. `--max-usd` is $1 by default. A smaller one, for timing and framing only: `--resolution 360p --fps 6`.
Next to the video, `contact.jpg` has one picture per moment, and `motion-01.jpg`, `motion-02.jpg`... follow each shot closely: read them to check a movement without playing the video.

**What you can share**: each `draft`, `still` and `render` prints a link that opens in a browser for whoever may read the bucket. `<project>/latest/draft.mp4`, `latest/film.mp4` and
`latest/stills/` keep the same address and always hold the last version. Each finished shot appears alone in `runs/<run>/out/shots/<shot>.mp4` while the others are still rendered.

`estimate` shares the shots between up to 12 inexpensive GPUs, one job per 3 minutes of work (6 on dear GPUs), and keeps the frames it renders.
Shots that resemble each other cost little: the same script with other `params`, or the same shot in another format, is measured with
2 or 3 frames and compared with the shot that was measured in full. The 20 shots of `examples/films/social-ad`, against the times of its real renders:

| | `estimate` took | cost | error on all frames | worst shot |
|---|---|---|---|---|
| EEVEE, 3 x t4-small | 4m56s | $0.09 | +3% | 13% |
| Cycles, 3 x rtx-pro-6000 (`--probe`) | 3m55s | $0.41 | -1% | 11% |
| Cycles, one rtx-pro-6000, as it was before | 16 min | $0.73 | | |

The measurements are written from the job, shot by shot: closing the laptop does not lose them. A finished render leaves its times too.

## film.toml

```toml
[film]
title = "Balance"
fps = 30
resolution = "1080p"            # short side: 360p 480p 540p 720p 1080p 1440p 4k
formats = ["16:9", "9:16"]      # the first is the main one
quality = "social"              # draft, social, standard, high
engine = "cycles"               # or "eevee": several times cheaper on small GPUs, wrong for metal, glass, interiors. `--engine` overrides it
outputs = ["youtube"]           # youtube, social, web; a small preview, poster, contact sheet, GIF and WebP always come along
fade_in = 0.4                   # seconds, also fade_out, fade_color
thumbnail = 6.9                 # moment of the poster
seed = 0

[palette]                       # or: palette = "midnight"   (above [film])
base = "clay"                   # paper midnight forest clay neon mono
accent = "#D4532F"              # roles: bg ink muted accent accent2, plus names of your own

[fonts]                         # display, text, mono: a family below, or a .ttf of the film folder
display = "Bricolage Grotesque" # Inter, Space Grotesk, Bricolage Grotesque, Instrument Serif (Italic), Anton, JetBrains Mono

[grade]
contrast = 1.05                 # exposure (stops), saturation, temperature (-1..1), vignette, grain, bloom (0..1)

[audio]                         # compose original music, with sounds on the transitions...
mood = "playful"                # ambient upbeat cinematic lofi playful corporate
bpm = 112
# file = "audio/mix.wav"        # ...or bring yours
# beats = "audio/beats.json"    # {"beats": [seconds, ...]}, or bpm = 120 and offset = 0.1
# fit = "bars"                  # when it is not as long as the film, see Sound

[[sound]]                       # as many as you want, over the music
type = "impact"                 # whoosh impact riser click shimmer sub_drop; or file = "audio/crack.wav"
shot = "stack"                  # `at` counts from the start of the shot (without it: of the film)
at = "4b"
gain = -3                       # dB

[[shot]]
id = "stack"                    # shots/stack.py; or script = "shots/other.py"; or blend = "assets/x.blend", camera = "Cam", blend_start = 1
duration = "8b"
transition = "whip"             # to the next shot
focus = [0.5, 0.5]              # what a crop to another aspect ratio keeps
params = { speed = 2 }          # ctx.params
grade = { exposure = 0.3 }      # exposure, contrast, saturation, temperature of this shot
quality = "high"
energy = 0.8                    # 0..1, how full the composed music is

[[text]]
style = "title"
text = "Everything finds its balance"
shot = "stack"                  # `at` counts from the start of the shot (without it: of the film)
at = 1.0
```

**Times** are seconds (`2.5`), beats (`"8b"`) or frames (`"12f"`). A whole number of beats always ends on a beat, and rounding
never adds up along the film.

**Mistakes** are all reported at once with their place and a hint (`did you mean "crossfade"?`).

## Transitions

| name | default | extra frames | options |
|---|---|---|---|
| `cut` | | no | |
| `crossfade` | 0.6 s | yes | |
| `dip` | 0.7 s | no | `color` |
| `whip` | 0.5 s | no | `direction` left right up down |
| `zoom` | 0.6 s | no | `strength`: how far it flies through the outgoing picture |
| `push`, `slide` | 0.7, 0.8 s | yes | `direction` |
| `wipe` | 0.8 s | yes | `shape` circle linear diamond clock blinds luma, `angle`, `softness`, `center` or `anchor` (an object of either shot, see below), `color` (rim) |
| `leak` | 0.9 s | yes | `color` |
| `flash`, `glitch` | 0.4 s | no | `color`, `strength` |
| `match` | 0.5 s | yes | `anchor`: an object that both shots export; the pictures are lined up on it |

Write `transition = "whip"` or `transition = { type = "whip", duration = 0.4, direction = "up" }`. A transition is centred on
the cut and does not shorten the film. "Extra frames": both shots are visible at once, so each renders *handle* frames
outside of its visible part. A longer transition later adds only those frames.

Use one or two kinds in a film, and plain cuts for the rest. `examples/transitions` shows them all ([video](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/transitions.mp4)).

## Text

`title` (`kicker`, `detail`), `subtitle`, `lower_third` (`detail`), `caption` (`words = [["Hello", 0.0], ["there", 0.4]]`,
`max_words`, `highlight`), `counter` (`from`, `to`, `decimals`, `prefix`, `suffix`, `count` seconds), `callout` (`anchor` or
`point = [x, y]`, `detail`, `side`, `reach`), `end_card` (`detail`; it darkens the
whole picture behind it: `shade = 0` leaves the picture as it is, 0.88 is the default). `examples/text-styles` shows them all
([16:9](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/text-styles.mp4), [9:16](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/text-styles-9x16.mp4), [1:1](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/film/v2/text-styles-1x1.mp4)).

Common keys: `position` (`top-left` ... `center` ... `bottom-right`), `offset`, `size` (thousandths of the short side), `width`
(widest line, 0..1), `font`, `weight`, `color`, `align`, `shade` (soft halo that keeps words readable), `plate` (0..1, a frosted panel behind them), `only = ["9:16"]`,
`leave` (seconds of the exit, 0.35; 0 keeps the words until a hard cut, for fast films),
`portrait = { position = "top", width = 0.8 }` (other values for vertical formats).
**Captions of a narration**: `[captions]` (`file = "audio/captions.json"` by default, which `film narrate` writes) makes one caption
per spoken line, word by word. Its other keys are the look, as in `[[text]]`: `size`, `color`, `highlight`, `plate`, `max_words`... For a song, each caption is a whole line; `max_words = 4` cuts it into groups of four words. There is never more than one
on screen, all have the same box, and a highlight that cannot be read on it is replaced by one that can. A new recording changes the file, not `film.toml`.
Over a busy picture use `plate = 0.9` and a light `color`: the plate follows the words on screen.
**Words stay readable by themselves.** `color = "auto"` (the default) is `ink`, or `bg` where the picture behind is too close to `ink`.
A `subtitle`, `lower_third` or `callout` also gets a plate over a bright or busy picture. Both are decided once per text, from its first
1.5 seconds; give `color` or `plate = 0` to decide yourself.
Lines are balanced, long titles shrink to fit, and text stays inside the safe area; in vertical films this
leaves the zones where social apps draw their buttons.

A **callout that follows the scene**: in the shot `ctx.anchor("ring", ring_object)`, in film.toml `anchor = "ring"`. The position is
written into each rendered PNG, so it is exact and needs no extra step.

## Sound

**The music must be as long as the film**: `film check`, `estimate` and `render` refuse a difference of more than 0.25 s, before any GPU
works. Make a track of the right length, or choose `fit = "bars"` (whole bars are cut or repeated on the beat, the real ending is kept;
give `bpm` or `beats`, or the tempo is guessed) or `fit = "cut"` (fades out at the end of the film, or leaves silence).
A `mood` is always composed at the right length.

**`[[sound]]`** adds effects at a precise moment: `type` makes one, in the key of the music, which steps back under it; `file` plays
yours as it is. The hit falls on `at`: the loudest moment of a `whoosh`, the end of a `riser`, the start of a file. `seconds` changes the
length of a `type`. Moving a sound renders no frame again. With `mood`, the transitions `whip zoom push slide flash` bring their own.

## Narration

```
# audio/narration.txt: one line per row
stack:0.5: Everything starts with one stone.
detail:0.2: Then the light arrives.
```

`hf blender film narrate` places each line on its shot (`shot:seconds:`, or seconds of the film), speaks them on a CPU job (about a tenth of a cent), and writes
`audio/narration.flac`, `captions.json` and `captions.srt`. It prints when each line is spoken, and which ones run over their shot or the next line.
The voice: `[narration]` with `voice = "am_michael"`, `speed = 1.1`, `file`. Then `[captions]` shows the words, `[[sound]]` with `file = "audio/narration.flac"`
plays them, and `ctx.word("light")` starts an animation on one. Under a music, mix them first with ducking: [audio.md](audio.md#narration-and-word-by-word-captions).

## Shots

```python
def build(ctx):
    kit = ctx.kit
    kit.stage.cyclorama(ctx.palette["bg"])
    kit.light.studio(target=(0, 0, 1))
    ball = kit.stage.sphere((0, 0, 1), radius=0.8)
    kit.material.assign(ball, kit.material.ceramic(ctx.palette["accent"]))
    kit.reveal.grow(ball, start=ctx.frame(0.2), length=20)
    rig = kit.camera.Rig(target=(0, 0, 1), lens=50, frames=(ctx.start, ctx.end))
    rig.orbit(radius=rig.distance_for(3, 3), start=-20, end=10, height=1)
    rig.bake()
```

`ctx`: `scene fps frames duration start end width height aspect portrait palette params rng seed quality engine kit root`,
`frame(seconds)`, `beats` and `beat(n)` (scene frames), `color(name)` (linear RGB), `font(role)`, `asset(name)`,
`anchor(name, point or object, radius)`, `shot` (its id).

**The place in the film**: `film_start` (seconds), `film_time(frame)` and `film_beat(frame)` (with its fraction) give one clock for a motion that goes on
through the cuts. `words` is `[(text, first frame, last frame)]` of the narration during the shot, `word("light")` the frame where a word starts.
Write them as `ctx.film_beat`, `ctx.word`: a shot gets them only when its file says so, and is then rendered again when it moves or when the voice changes.
(`ctx.start` stays a scene frame, always 101.)

**Your own camera path**: `kit.camera.from_matrices(lambda frame: matrix, lens=35)` takes a 4x4 matrix per frame, or a list of them.

- The first visible frame is always 101. Let motion run on before `ctx.start` and after `ctx.end`: transitions show those frames.
- A mesh with new points in each frame (volume to mesh, liquids, remesh) gets streaks from the motion blur of Cycles, on some frames only:
  set `obj.cycles.use_deform_motion = False` on it. Every run names these objects when it first opens the scene.
- Use `ctx.rng`, never unseeded randomness: each worker builds the scene for itself.
- A file of `shots/` may import its neighbours (`import totem`). A shot is rendered again when its file, those files, its assets, the kit modules it uses,
  its duration, or the parts of film.toml it mentions (`palette`, `font`, `beats`) change.

## Several aspect ratios

Text is laid out again for each format, never cropped. Pictures are cut out of another format's frames when no pixel has to be
invented: 1:1 and 4:5 come free with 16:9 at the same resolution, and 9:16 at 1080p comes free with 16:9 in **4k**. Otherwise the
format is rendered: use `ctx.portrait` and `rig.distance_for(width, height)` to frame both. `render_formats = ["1:1"]` forces a render.
When two formats could give the crop, `crop = { "1:1" = "16:9" }` chooses one (by default the first of `formats` that can).
`film check` prints what is cut and what is rendered.

## When something changed

- **You changed a shot.** `render` renders that shot only. `--max-usd` still works at once: the shot takes the times of its last version
  (same engine and samples, corrected for the size, with a larger error), and the cap stops the run if that was wrong. A shot
  with no such version, new or with other samples, is measured first, alone; `--force` skips that. `estimate` measures only what changed.
- **An update of hf-blender changed a shot**, for example a kit module that it uses. Finished frames are never thrown away silently: `render` stops
  and says which shots, which file, and the price of rendering them again. Then choose:
  `--keep-frames` goes on with the finished ones, `--new-frames` renders them again. A shot kept with some frames missing gets
  those from the new version: look at it. When they are few (stills, frames of an estimate), it says so and goes on. `estimate` prints the same message, and takes `--keep-frames` too.

- **You want another size.** `--resolution 720p` (or `4k`) replaces the one of film.toml for one command, and writes to `out/720p/`: the versions stay side by side. Every size renders its own frames. Times measured in one size
  price the others without a new measurement, and the end of a render says what the larger ones would cost. [Proof, then commit](costs.md#proof-then-commit).

## What post costs

Post runs in the coordinator while frames arrive, in chunks of at most a second, one per core, so memory does not grow with the length.
Measured on 2026-12-23 with transitions, three texts, a full grade and two encodes (`benchmarks/data/film_post.json`):

| | CPU per frame | `cpu-upgrade` 8 vCPU, $0.03/h | `cpu-xl` 16 vCPU, $1/h | `cpu-performance` 32 vCPU, $1.90/h |
|---|---|---|---|---|
| 1080p | 0.26 s | 26 frames/s | 30 frames/s | 66 frames/s |
| 4K | 1.11 s | 6 frames/s | 10 frames/s | 17 frames/s |

The estimate counts this work. When it would last longer than the render, it also tries the larger machines and takes one if the time
saved is worth its price (`--time-value`); the fleet then reads `40 x rtx-pro-6000, coordinator on cpu-performance`. When all frames are
cached, `cpu-upgrade` does it for a fraction of a cent, unless `--fast`, `--time-value` or a `--deadline` asks for a larger machine.

Each extra format or output adds its own cost. When only film.toml changed (text, grade, transitions of the same length), `render`
finds every frame in the bucket and runs this step alone, in one CPU job.

## Use only one part

- **The kit without films**: `kit/` is plain `bpy`. Copy one file next to any Blender script; each module works alone.
- **Post without Blender**: put pictures in `<frames>/<shot>/16x9/0101.png` (0101 is the first visible frame), then:
  ```python
  from hf_blender.film.post.compose import Folder
  from hf_blender.film.post.finisher import Finisher

  if __name__ == "__main__":
      print(Finisher("my-film", Folder("frames"), "out").close())
  ```
  It needs numpy, opencv-python-headless, pillow and ffmpeg (all in the runtime image). Shots still need a script or a .blend to exist.
- **Your own scenes**: `blend = "assets/x.blend"` shots mix freely with scripts. With `script` too, the .blend is opened first, then `build(ctx)` changes it:
  `ctx.frame_start` and `ctx.frame_end` are the frames of the shot, `blend_start` the frame of it that is the first visible one, `assets = ["assets/hdri"]` what it needs next to it.
- **Pictures that you rendered yourself**, in the bucket or on this machine: `hf blender assemble FOLDER... --fps 24 --audio mix.wav` makes one video of them, in a CPU job.
- **One picture**: `Compositor(film, film.formats[0], Folder("frames")).picture(42)` is film frame 42, finished, as an array.
