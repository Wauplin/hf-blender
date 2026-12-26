# hf-scene: design contract (v0)

For the agents that build this repo. Change it when a measurement proves it wrong; say so in the commit message.

## Goal
Any coding agent, given one prompt or one install command, can show somebody a place or a thing before it is built: pictures of each version, with the dimensions
that were given, built and assumed. Films when time or the viewpoint matters. It knows the price and duration BEFORE paying, and never leaves a job running. Opinionated defaults, every layer usable alone.
Real measured numbers only: each number states measured / extrapolated, with date, scene, flavor and settings. Never hype beyond data.

## Layers (each usable without the ones above)
1. **runtime**: public Docker image `cr.hf.co/wauplin/hf-scene-runtime:5.2.6-1`: Blender LTS + ffmpeg + python libs (numpy, pillow, opencv-headless) + warm kernels if useful.
2. **render**: any `.blend` or Python scene -> frames, on a fleet (`hf scene render`).
3. **plan**: `hf scene estimate` renders sampled frames as a probe job, fits a cost/time model, prints a table of flavor x jobs with Pareto front, recommends one (`--deadline`, `--budget`, default balanced).
4. **film**: `film.toml` + one Python file per shot + post (transitions, text overlays, audio, encode) (`hf scene init --film`; `draft`, `still`, `estimate`, `render` take a scene or the folder of a film).
5. **draft**: the same film, whole, small and raw, with its real cuts, text and sound (`hf scene draft`, `hf scene draft`). It is what the user judges before any full-price render. `remote/raw.py` strips what is expensive.
6. **generate**: a photo or a sentence -> a GLB, a sentence -> its motion, lyrics -> a song with beats and word times (`hf scene assets make|animate`, `hf scene assets song`). One recipe per kind (`load, prepare, generate, finish`), run in one GPU Job. Four takes by default, since they cost little more than one and nobody but the user can judge them. The user never chooses a model or a GPU; results are plain files in the film folder and the bucket, so a film does not depend on any of it.
7. **skills**: `skills/hf-scene/SKILL.md` + reference files read on demand.

## CLI (Python >=3.10 package, repo is an `hf` CLI extension: `hf extensions install Wauplin/hf-scene` -> `hf scene ...`)
`init, doctor, still, draft, estimate, render, assemble, run, bake, film, asset, song, status, stop, costs, hardware, projects`. `--json` on all reading commands. Only dependency: huggingface_hub (local side). Local machine needs neither Blender nor ffmpeg.

## Film format
```
myfilm/
  film.toml          title, fps, size, engine/quality preset, palette/fonts, ordered [[shot]] (id, duration, transition to next), [[text]] overlays, [audio]
  shots/<id>.py      def build(ctx): builds + animates a scene. ctx: fps, frames, duration, t()/beat helpers, palette, rng, assets, kit
  assets/  audio/
```
A shot may be a `.blend` instead (`blend = "assets/x.blend"`, `camera = "Cam"`), or a `.blend` that a `script` changes. `kit` (pure bpy, single importable package that also works outside films) = cameras, easing, lights, materials, text, particles, etc.
Text, captions, transitions, grade happen in POST: changing them never re-renders 3D. Shots with transitions render extra handle frames.

## Storage: one PRIVATE bucket per user, `<user>/scene-projects`
```
<project>/                         kebab-case
  PROJECT.md                       what it is, current best run, how to resume (generated, agent may add notes)
  shots/<shot>-<hash8>/            content-addressed: shot source + assets + render settings -> scene.blend, frames/0001.png, shot.json
  runs/<YYYYMMDD-HHMM>-<slug>/     one iteration: run.json (settings, estimate, ACTUAL time/cost, job ids, shot hashes), source/ (exact copy), out/ (film.mp4, poster.jpg, preview.gif, contact.jpg, shots/<shot>.mp4 as they finish), logs/. kind: render, draft, still, estimate, assemble, run
  latest/                          draft.mp4 (draft.jpg for pictures), film.mp4, stills/: replaced at each run; images/: each picture until another one of its name, images.json says how each was made
  source/                          the film folder, sent by `push`
  audio/  assets/                  shared inputs, and what `song` and `asset` made: one folder each, its takes/, asset.json or song.json
```
Unchanged shots are reused from their hash, so a new iteration only pays for what changed. Public media of this repo: `Wauplin/hf-scene-media` (public bucket).

## Orchestration
Coordinator job (cheap CPU) + GPU workers in one network group (max 100 jobs per group: 99 workers). Workers pull frames, late or failed workers cost only their own time, stragglers are re-issued, frames are streamed back, encode runs while rendering. The laptop can disconnect. Assembling (frames + text + sound -> MP4) is always a CPU job, never the GPU job nor the user's machine, and all frames are saved, drafts included. Every job has a timeout, labels `hf-scene=1, group, project, run, role`: `group` is the project, or `hf-scene` without one, and nothing can remove these two. Worker exit when no frames are left. Real cost read back from the Jobs API.

## Rules for contributors (agents)
- Brand-new, original content only. Nothing personal in the repo, media or commits.
- EVERY job: `--timeout`, labels `hf-scene=1`, `group=<what it is for>` and `agent=<you>`. Cancel your own leftovers before finishing. NEVER touch jobs without your label.
- Render on Jobs, not on the local machine (shared, 8 cores). Parallelise with several jobs rather than waiting for one.
- Raw data as JSON/CSV in `benchmarks/data/`, committed. Experiments bucket: `hf://buckets/Wauplin/scene-projects/_bench/<agent>/`.
- Own clone per agent, commit only your paths, `git pull --rebase` then push to `main`, small commits. No secrets.
- LOOK at your images (Read tool on downloaded JPGs) before calling a visual good.
