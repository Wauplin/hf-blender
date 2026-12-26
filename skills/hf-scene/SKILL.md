---
name: hf-scene
description: "See a room, kitchen, bathroom, shop, garden, street or hall in 3D before building it: turn dimensions, a plan or a CAD file into Blender pictures of each option, with what was given, built and assumed, rendered on Hugging Face Jobs at a price known first. Use when the user hesitates between layouts, asks \"will it fit\", \"what will it look like\", \"what can be seen from here\" or \"where will the sun and shade be\"; wants to renovate, move walls or furniture, or compare versions; wants assembly pictures from CAD or labelled training pictures; wants a 3D picture or video made with Blender (product shot, poster, cut-out, animation, loop, explainer, ad), a .blend or bpy script rendered faster or without a GPU, or its price; asks for a 3D model (GLB) from a photo or sentence, or a song for a film; or mentions hf-scene or film.toml. Not for filmed footage, AI image or video models, an open Blender window, or professional advice on structure or rules."
---

# See it before you build it

You write a scene in Python, or bring a `.blend`; `hf scene` renders it with Blender on rented GPUs. Nothing to install but the CLI: no Blender, no GPU, no ffmpeg.

```bash
hf extensions install Wauplin/hf-scene && hf scene doctor         # already installed: hf extensions update scene
```

The references below are files next to this one. Reading it from the web? They are at `https://raw.githubusercontent.com/Wauplin/hf-scene/main/skills/hf-scene/references/`.
`doctor` must say `ok` on every line. Not logged in: ask the user to run `hf auth login`. Jobs refused for lack of credits: the user adds some, you cannot.

## Start with the decision

**Which decision must the picture help with, and which dimensions are known?** If the request does not say it, ask both in one short message, with your guesses. If it says enough, start, and list what you assumed.
A picture for its own sake (a product shot, a poster) has no such question: go to [Pictures](#pictures).

1. **Read [references/decide.md](references/decide.md)**: what to ask, a scene to copy, how to write down what is given and what is assumed. Then [references/bpy.md](references/bpy.md).
2. **Two or three versions** of what the user hesitates about, same camera, same light. A plain grey box with the right size is better than a pretty thing with a wrong one. Look for the best place of each thing first, with the free script of decide.md: a version must not lose because of where you put the table.
3. **Draft all versions in one command**, from where the user will stand, and from above:

   ```bash
   hf scene image room.py --assets plan.json --vary version=a,b --camera Door,Above --size 1600x1200 --draft --max-usd 0.2 --project kitchen
   ```
4. Read the record that it prints: given, built, assumed, and the answer with its check. `NO` means that a wish is not reached: tell the user. Refused because the scene is not what was given: correct the scene.
5. Open the pictures, compare them with what the user said, correct, again. **Then send all versions, the answer with its number, what you assumed, what you left out, and the price of the finished pictures.**
6. Finished pictures: the command that the draft printed. A video only when time or the viewpoint is part of the question: `hf scene draft` and `render` take `--vary` too, and show all versions at the same moment.

Never promise more than the scene knows: no word about structure, permits, safety or health, except who should check.

## Golden rules

1. **Never invent a dimension silently.** Given by the user or a file: `kit.record.given`, which measures it again in the scene ([measure.md](https://raw.githubusercontent.com/Wauplin/hf-scene/main/docs/measure.md)). Chosen by you: `kit.record.assumed`, and say it in your message.
2. **Never call a picture good that you did not open.** Same for motion and consecutive frames. Say what you see, not what you coded. You cannot see pictures? Ask a model that can, or send them to the user and say that nobody has looked.
3. **Say the price before, the bill after.** Jobs cost the user real money: `--max-usd` on every image, draft and render (`still` has no such option: about a cent each), nothing left running.
   Quote the **upper** figure ("usually under $0.20"), never the "about" alone: a small run said about $0.11 and cost $0.184.
4. **Draft first.** A small raw version goes to the user before any full-price render: of a picture, all versions side by side; of a film, the WHOLE film with its sound and text. Then go on without waiting.
5. **Parallel by default.** One command for all versions, sizes and cameras, never a loop: the tool sizes the fleet.
6. **Never write your own farm** over raw `hf jobs`. An existing `.blend` with one script per shot is a film: `script` and `blend` in the same `[[shot]]`. Any other command: `hf scene run`.
   If a raw job is unavoidable: `--timeout`, `-l hf-scene=1 -l group=<project>`.
7. **Everything goes to the bucket**, and you give its link. `hf scene push my-film` saves the source of a film. Never assemble or encode a video on the local machine: a CPU job does it. Never delete the frames of a film that is not finished.
8. **Do not propose a song, a character or a generated object.** They are there for a user who asks.

## Pictures

One scene, one command: no storyboard, no `film.toml`, no sound.

1. A `.blend`: use it as it is. Nothing yet: `hf scene init my-picture` writes a scene to change, `def build(ctx)`; read [references/bpy.md](references/bpy.md) before you write bpy.
   Product, poster, miniature and cut-out to copy: [examples/images](https://github.com/Wauplin/hf-scene/tree/main/examples/images).
2. **Draft**: 1 to 4 cents for all versions; a minute, or several when GPUs are busy; with the real light and materials. Open the file, criticise it with [references/art-direction.md](references/art-direction.md), change the scene, again:
   3 to 10 rounds. Send the user the best one with its `Link:`.
3. **Say the price that it printed, then make it.** One 4K picture costs 5 to 10 cents, so go on without waiting for a yes, unless the user set a budget below it or the total is above $1
   (`--max-usd`, 1 by default). Open the result: the draft did not show fine grain and small text.

```bash
hf scene image can.py --draft                                  # out/images/draft/can.jpg, then the price of the finished one
hf scene image can.py                                          # out/images/can.png, 4K for a .py, its own size for a .blend
```

| Wanted | Add |
|---|---|
| angles, moments | `--camera all` (or `Front,Side`), `--at 1,60` |
| variants | `--vary version=a,b`: the scene reads `ctx.params["version"]` |
| formats | `--size 16:9,square,story,a3` (300 dpi for paper): the middle of the picture stays framed by itself |
| no background | `--transparent` keeps the shadow, `--transparent clean` does not |
| a poster, a thumbnail | `--text "Title\|A line under it"`, or `--text poster.toml`. Words go there, not in 3D |
| retouching | `--color-depth 16`, or `--format exr` |

They multiply, and share GPUs by themselves: one command for all, never a loop. A finished picture is not paid twice; new words cost nothing in 3D. Light through glass: `--samples 2048`.
Deliver the files, their `Link:`, the real price, and every `WARNING:` that you did not fix. All of it: [images.md](https://raw.githubusercontent.com/Wauplin/hf-scene/main/docs/images.md).

## A film

Only when time or the viewpoint is part of the question, or when the user asks for a video. One scene that moves (a day of sun, a walk): `hf scene draft` and `render` on that scene, see [below](#one-scene-or-a-blend), are enough.
Several shots, words and sound: this workflow.

**1. Brief.** Subject, message, length, format (16:9, 9:16, 1:1), where it will be seen, mood, budget. At most one round of questions, only for what changes the film.
Otherwise assume, and say so: 10 s, 1080p, 30 fps, 16:9 (9:16 for a social feed), under $3 for the whole project, no song.

**2. Storyboard**, before any code: one line per shot with its length, what is seen, what moves, the camera, the light, the words. 2 to 5 s per shot, **one idea and one main movement per shot**.
One palette, one or two fonts, one or two kinds of transition. Send it to the user, go on.

**3. Build.** Start from the film that works, then replace its shots one at a time:

```bash
hf scene init my-film --film && hf scene check my-film            # check is free: errors, timeline, frames to render
```

`film.toml` holds timing, words, colours, sound; `shots/<id>.py` builds one scene with `def build(ctx)`. Read both, then [film.md](https://raw.githubusercontent.com/Wauplin/hf-scene/main/docs/film.md) for all keys.
Before writing bpy: [references/bpy.md](references/bpy.md), your memory of older Blender versions is wrong in places. Give the film its [sound](references/audio.md) now: the draft needs it.

**4. Stills**, one per shot to begin with, enough to see that each scene stands. Full size and quality, about $0.01 on a T4, under a minute.

```bash
hf scene still my-film --at stack:2,garden:1.5                    # shot:seconds -> my-film/out/stills/*.jpg
```

**5. Draft of the whole film**, as soon as every shot has something to show, however rough. Simple stand-ins are fine, a missing shot is not.

```bash
hf scene draft my-film                                            # prints the link to send
```

10 to 90 s of film: 4 to 11 cents, under 2 minutes ([measured](https://github.com/Wauplin/hf-scene/blob/main/docs/draft.md)). Open `out/draft/contact.jpg` and `motion-01.jpg`: no empty shot, no black frame, words long enough to be read twice. Then **send the link at once**, with:

- what is missing on purpose: fog, smoke, beams and bounces of light, caustics, reflections, liquids, blur, sharpness. If one of them is the subject, add a still;
- questions that can be answered by number: 1. Is the order of the shots right? 2. Too fast or too slow, where? 3. Are the words right? 4. Does the music fit? (you could not listen to it) 5. Is each subject well framed?
- what a change costs: **only the shots that change are paid again; words, music and grade cost about a cent.** So small remarks are welcome, now and after the final.

**6. Details, without waiting for the answer.** More stills, in parallel. **Open every picture and criticise it** with [references/art-direction.md](references/art-direction.md): expect 3 to 10 rounds, until each
shot has one still that you would publish. Judge light and materials here, never in the draft; EEVEE and Cycles do not give the same light ([which one](references/choices.md)).
When a remark arrives, change that shot. After big changes (order, timing, a new shot), send a second draft.

**7. Motion.** You cannot watch a video: look at `motion-01.jpg` of the draft, then at stills a few hundredths of a second apart where something moves fast.
Look for jumps, things that pop or pass through each other, a camera that starts or stops dead, a subject that leaves the frame.

```bash
hf scene still my-film --at detail:1.00,detail:1.04,detail:1.08
```

**8. Price.** Always before the final.

```bash
hf scene estimate my-film                                         # heavy scenes: --probe rtx-pro-6000
```

A few minutes: it renders a few frames of each shot, on several GPUs, and keeps them. **Repeat its last sentence to the user** ("about $0.31, usually under $0.41, in about 1m40s"), with what was spent so far (`hf scene costs my-film`).
No answer to the draft yet: say what the final will cost, continue the details and the stills. Start it when the user agrees, or if they told you to finish alone within a budget.
Above the budget: stop and ask, with a [cheaper option](references/optimisation.md). A final in 4K: a [720p proof](references/choices.md) first.

**9. Final**, with a cap a little above the "usually under", which holds in 9 runs out of 10: the cap is the only hard limit:

```bash
hf scene render my-film --max-usd 0.5                             # my-film/out/film.mp4, poster.jpg, contact.jpg, preview.webp
```

The cap is for this command alone: a second launch gets a new one. A long one: `--detach`, then the `Follow:` command that it prints, with `--wait`. Finished shots can be watched in the [studio](https://wauplin-hf-scene-studio.static.hf.space) while the others render.
`--shot detail` and `--format 9:16` do one part, with its sound, on `estimate` and `render`.

**10. Look again, deliver, stop.** Read `Delivery check`, open `out/contact.jpg` and `out/poster.jpg`. Something wrong: fix that shot only.

```bash
hf scene status                                                   # must not list a run of yours, else: hf scene stop <run id>
hf scene costs my-film                                            # the real bill
```

Tell the user: the link to the film and to the studio, the real price and time, what you assumed, known flaws, that you could not listen to the music, and that small changes are cheap.

## Also

- **Same code, same scene.** Every worker builds the scene alone: only `ctx.rng` for chance, no clock, no download, no simulation that is not [baked](references/simulation.md).
- **Text goes in `film.toml`**, not in 3D, unless it is an object of the scene. **One change at a time** once the look is good: a helper used by all shots renders them all again.
- **Less.** Fewer objects, colours, movements and effects, each one better.
- **Do not touch other jobs.** `hf scene stop --all` also stops the runs of other agents: use the run id.
- `--json` on every command that reads gives the same data for programs.

## One scene, or a .blend

```bash
hf scene still      scene.blend --at 1,60,120                      # test JPGs of the video, in hf-scene-out/
hf scene estimate scene.blend --frames 1-240
hf scene draft      scene.blend                                   # the whole scene, small and raw: send it first
hf scene render     scene.blend --frames 1-240 --max-usd 1 --out out
```

The same with `scene.py` that has a `build(ctx)` ([scenes.md](https://raw.githubusercontent.com/Wauplin/hf-scene/main/docs/scenes.md)); `hf scene init my-scene` writes one. Files that it needs: `--assets`.
Pack the textures of a `.blend`, or send them with `--assets`: a relative path is not enough. It renders at its own size, `resolution_percentage` included; `--size` replaces both.
The frames: [references/storage.md](references/storage.md). A `.blend` runs the code inside it: open only files that the user trusts. Seamless loop: `--finish loop`.

## Objects, songs: only when asked

`hf scene assets make "a brass desk lamp"` (or a photo) makes a 3D object in 4 takes, `assets animate` moves it, `assets song` sings given words. Read [references/assets.md](references/assets.md) or [references/songs.md](references/songs.md) first: the back of an object is invented and it has no real size, so it answers no question about space;
you cannot hear a song, so the user chooses the take.

## Read when you need it

| File | When |
|---|---|
| [references/decide.md](references/decide.md) | a room, a street, a thing that must fit: dimensions, versions, the record |
| [references/bpy.md](references/bpy.md) | before writing bpy: what changed up to Blender 5.2, traps, the kit |
| [references/art-direction.md](references/art-direction.md) | each time you look at a picture |
| [references/choices.md](references/choices.md) | engine, samples, GPU, size, a price before anything exists |
| [references/optimisation.md](references/optimisation.md) | too slow, too dear, or noisy |
| [references/simulation.md](references/simulation.md) | cloth, rigid bodies, fluids, loops |
| [references/assets.md](references/assets.md) | a 3D object from a photo or a sentence, and its motion |
| [references/songs.md](references/songs.md) | a sung song, or music made by a model |
| [references/audio.md](references/audio.md) | music, effects, a voice (`hf scene narrate`), captions |
| [references/storage.md](references/storage.md) | come back to a project, find files, free space |
| [references/troubleshooting.md](references/troubleshooting.md) | an error, a black frame, a run that does not move |
| [references/parts.md](references/parts.md) | your own scenes, scripts, frames or image, without the rest |
