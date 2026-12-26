---
name: hf-blender
description: "Make videos and finished pictures with Blender on Hugging Face Jobs, from an idea to an MP4 or a print-ready PNG, with the price and duration known before paying. Use when the user asks for a 3D video, animation, motion graphics, social ad, seamless loop, explainer or title sequence, or for a 3D picture: product shot, packshot, hero image, poster, thumbnail, cut-out with a transparent background, colour variants, several angles, made with Blender or rendered in the cloud; wants to render a .blend file or a bpy script faster or without a GPU; asks what a Blender render would cost or how long it would take; wants a 3D model (GLB) from a photo or a sentence, animated or not, or a song on given words for such a film; or mentions hf-blender or film.toml. Not for filmed footage, generated images or videos, or an open Blender window."
---

# Blender videos and pictures on Hugging Face Jobs

You write the scenes in Python, or bring a `.blend`; `hf blender` renders them on rented GPUs. Nothing to install but the CLI: no Blender, no GPU, no ffmpeg.

```bash
hf extensions install Wauplin/hf-blender && hf blender doctor     # already installed: hf extensions update blender
```

`doctor` must say `ok` on every line. Not logged in: ask the user to run `hf auth login`. Jobs refused for lack of credits: the user adds some, you cannot.

## Just a picture, or a few

No storyboard, no `film.toml`, no sound: **skip the film workflow below**. One scene, one command.

1. A `.blend`: use it as it is. Nothing yet: `hf blender init my-picture` writes a scene to change, `def build(ctx)`; read [references/bpy.md](references/bpy.md) before you write bpy.
   Complete scenes to copy: [examples/images](https://github.com/Wauplin/hf-blender/tree/main/examples/images).
2. **Draft**: half a minute, about a cent, with the real light and materials. Open the file, criticise it with [references/art-direction.md](references/art-direction.md), change the scene, again:
   3 to 10 rounds. Send the user the best one with its `Link:`.

   ```bash
   hf blender image can.py --draft                                # out/images/draft/can.jpg, then the price of the finished one
   ```
3. **Say that price, then make it**: the command that the draft printed. One 4K picture costs 5 to 10 cents, so go on without waiting for a yes, unless the user set a budget below it or the total is above $1
   (`--max-usd`, 1 by default). Open the result: the draft did not show fine grain and small text.

   ```bash
   hf blender image can.py                                        # out/images/can.png, 4K for a .py, its own size for a .blend
   ```

| Wanted | Add |
|---|---|
| angles, moments | `--camera all` (or `Front,Side`), `--at 1,60` |
| variants | `--vary flavour=lemon,lime`: the scene reads `ctx.params["flavour"]` |
| formats | `--size 16:9,square,story,a3` (300 dpi for paper): the middle of the picture stays framed by itself |
| no background | `--transparent` keeps the shadow, `--transparent clean` does not |
| a poster, a thumbnail | `--text "Title\|A line under it"`, or `--text poster.toml`. Words go there, not in 3D |
| retouching | `--color-depth 16`, or `--format exr` |

They multiply, and share GPUs by themselves: one command for all, never a loop. A finished picture is not paid twice; new words cost nothing in 3D. Light through glass: `--samples 2048`.
Deliver the files, their `Link:`, the real price, and every `WARNING:` that you did not fix. All of it: [images.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/images.md).

## The user's own object, a character, a song

"Make my lamp dance to a song about Mondays" is three commands, typed in the film's folder. Each says its price first, then prints the lines to paste:

```bash
hf blender asset make lamp.jpg                                    # or "a red tin robot, arms stretched out to the sides". 4 takes, 3 minutes
hf blender asset animate lamp --motion "dances and sings"         # legs, no legs, an animal: it chooses the way
hf blender song --lyrics monday.txt --style "bouncy indie pop, warm female voice"
```

**Open `takes.jpg`: 4 takes, front and back. The backs are invented: look at them, choose (`assets pick NAME take-3`, free), say why, and show the user the picture.** Then open `motion.jpg`. Give the user the links of the 4 takes of the song: you cannot hear. Make the song first, then cut the film to it. Simple shapes, glass, exact sizes: model them in Python instead.
Before the first use: [references/assets.md](references/assets.md), [references/songs.md](references/songs.md).

## Golden rules

For films; 2 to 6 hold for pictures too.

1. **Draft first.** As early as you can, send the user a link to a small, raw video of the WHOLE film, with its sound and text. Then go on without waiting.
   **The full-price final starts only after a draft was delivered.**
2. **Parallel by default.** The tool sizes the fleet: never wait for the user to ask for more GPUs. Do independent work at the same time: music, stills, shots.
3. **Never write your own farm** over raw `hf jobs`. An existing `.blend` with one script per shot is a film: `script` and `blend` in the same `[[shot]]`. Any other command: `hf blender run`.
   If a raw job is unavoidable: `--timeout`, `-l hf-blender=1 -l group=<project>`.
4. **Everything goes to the bucket**, and you give its link: stills, drafts, shots, films. `hf blender film push my-film` saves the source. Never assemble or encode a video on the local machine:
   a CPU job does it. Never delete the frames of a film that is not finished.
5. **Say the price before, the bill after.** Jobs cost the user real money: `--max-usd` on every draft and render (stills have no such option: about a cent each), nothing left running.
6. **Never call a picture good that you did not open.** Same for motion and consecutive frames. You cannot see pictures? Ask a model that can, or send them to the user and say that nobody has looked.

## Workflow

**1. Brief.** Subject, message, length, format (16:9, 9:16, 1:1), where it will be seen, mood, budget. At most one round of questions, only for what changes the film.
Otherwise assume, and say so: 10 s, 1080p, 30 fps, 16:9 (9:16 for a social feed), under $3 for the whole project.

**2. Storyboard**, before any code: one line per shot with its length, what is seen, what moves, the camera, the light, the words. 2 to 5 s per shot, **one idea and one main movement per shot**.
One palette, one or two fonts, one or two kinds of transition. Send it to the user, go on.

**3. Build.** Start from the film that works, then replace its shots one at a time:

```bash
hf blender film init my-film && hf blender film check my-film     # check is free: errors, timeline, frames to render
```

`film.toml` holds timing, words, colours, sound; `shots/<id>.py` builds one scene with `def build(ctx)`. Read both, then [film.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/film.md) for all keys.
Before writing bpy: [references/bpy.md](references/bpy.md), your memory of older Blender versions is wrong in places. Give the film its [sound](references/audio.md) now: the draft needs it.

**4. Stills**, one per shot to begin with, enough to see that each scene stands. Full size and quality, about $0.01 on a T4, under a minute.

```bash
hf blender film still my-film --at stack:2,garden:1.5             # shot:seconds -> my-film/out/stills/*.jpg
```

**5. Draft of the whole film**, as soon as every shot has something to show, however rough. Simple stand-ins are fine, a missing shot is not.

```bash
hf blender film draft my-film                                     # prints the link to send
```

10 to 90 s of film: 4 to 11 cents, under 2 minutes ([measured](https://github.com/Wauplin/hf-blender/blob/main/docs/draft.md)). Open `out/draft/contact.jpg` and `motion-01.jpg`: no empty shot, no black frame, words long enough to be read twice. Then **send the link at once**, with:

- what is missing on purpose: fog, smoke, beams and bounces of light, caustics, reflections, liquids, blur, sharpness. If one of them is the subject, add a still;
- questions that can be answered by number: 1. Is the order of the shots right? 2. Too fast or too slow, where? 3. Are the words right? 4. Does the music fit? (you could not listen to it) 5. Is each subject well framed?
- what a change costs: **only the shots that change are paid again; words, music and grade cost about a cent.** So small remarks are welcome, now and after the final.

**6. Details, without waiting for the answer.** More stills, in parallel. **Open every picture and criticise it** with [references/art-direction.md](references/art-direction.md): expect 3 to 10 rounds, until each
shot has one still that you would publish. Judge light and materials here, never in the draft; EEVEE and Cycles do not give the same light ([which one](references/choices.md)).
When a remark arrives, change that shot. After big changes (order, timing, a new shot), send a second draft.

**7. Motion.** You cannot watch a video: look at `motion-01.jpg` of the draft, then at stills a few hundredths of a second apart where something moves fast.
Look for jumps, things that pop or pass through each other, a camera that starts or stops dead, a subject that leaves the frame.

```bash
hf blender film still my-film --at detail:1.00,detail:1.04,detail:1.08
```

**8. Price.** Always before the final.

```bash
hf blender film estimate my-film                                  # heavy scenes: --probe rtx-pro-6000
```

A few minutes: it renders a few frames of each shot, on several GPUs, and keeps them. **Repeat its last sentence to the user** ("about $0.31, usually under $0.41, in about 1m40s"), with what was spent so far (`hf blender costs my-film`).
No answer to the draft yet: say what the final will cost, continue the details and the stills. Start it when the user agrees, or if they told you to finish alone within a budget.
Above the budget: stop and ask, with a [cheaper option](references/optimisation.md). A final in 4K: a [720p proof](references/choices.md) first.

**9. Final**, with a cap a little above the "usually under", which holds in 9 runs out of 10: the cap is the only hard limit:

```bash
hf blender film render my-film --max-usd 0.5                      # my-film/out/film.mp4, poster.jpg, contact.jpg, preview.webp
```

The cap is for this command alone: a second launch gets a new one. A long one: `--detach`, then the `Follow:` command that it prints, with `--wait`. Finished shots can be watched in the [studio](https://wauplin-hf-blender-studio.static.hf.space) while the others render.
`--shot detail` and `--format 9:16` do one part, with its sound, on `estimate` and `render`.

**10. Look again, deliver, stop.** Read `Delivery check`, open `out/contact.jpg` and `out/poster.jpg`. Something wrong: fix that shot only.

```bash
hf blender status                                                 # must not list a run of yours, else: hf blender stop <run id>
hf blender costs my-film                                          # the real bill
```

Tell the user: the link to the film and to the studio, the real price and time, what you assumed, known flaws, that you could not listen to the music, and that small changes are cheap.

## Also

- **Same code, same scene.** Every worker builds the scene alone: only `ctx.rng` for chance, no clock, no download, no simulation that is not [baked](references/simulation.md).
- **Text goes in `film.toml`**, not in 3D, unless it is an object of the scene. **One change at a time** once the look is good: a helper used by all shots renders them all again.
- **Less.** Fewer objects, colours, movements and effects, each one better.
- **Do not touch other jobs.** `hf blender stop --all` also stops the runs of other agents: use the run id.
- `--json` on every command that reads gives the same data for programs.

## One scene, or a .blend

```bash
hf blender still    scene.blend --at 1,60,120                      # test JPGs of the video, in hf-blender-out/
hf blender estimate scene.blend --frames 1-240
hf blender draft    scene.blend                                   # the whole scene, small and raw: send it first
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
| [references/choices.md](references/choices.md) | engine, samples, GPU, size, a price before anything exists |
| [references/optimisation.md](references/optimisation.md) | too slow, too dear, or noisy |
| [references/simulation.md](references/simulation.md) | cloth, rigid bodies, fluids, loops |
| [references/assets.md](references/assets.md) | a 3D object from a photo or a sentence, and its motion |
| [references/songs.md](references/songs.md) | a sung song, or music made by a model |
| [references/audio.md](references/audio.md) | music, effects, a voice (`hf blender film narrate`), captions |
| [references/storage.md](references/storage.md) | come back to a project, find files, free space |
| [references/troubleshooting.md](references/troubleshooting.md) | an error, a black frame, a run that does not move |
| [references/parts.md](references/parts.md) | your own scenes, scripts, frames or image, without the rest |
