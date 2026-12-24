# hf-blender: design contract (v0)

For the agents that build this repo. Change it when a measurement proves it wrong; say so in the commit message.

## Goal
Any coding agent, given one prompt or one install command, can make a good-looking Blender video on HF Jobs, know the
price and duration BEFORE paying, and never leave a job running. Opinionated defaults, every layer usable alone.
Real measured numbers only: each number states measured / extrapolated, with date, scene, flavor and settings. Never hype beyond data.

## Layers (each usable without the ones above)
1. **runtime**: public Docker image `hf.co/spaces/Wauplin/hf-blender-runtime`: Blender LTS + ffmpeg + python libs (numpy, pillow, opencv-headless) + warm kernels if useful.
2. **render**: any `.blend` or Python scene -> frames, on a fleet (`hf blender render`).
3. **plan**: `hf blender estimate` renders sampled frames as a probe job, fits a cost/time model, prints a table of flavor x jobs with Pareto front, recommends one (`--deadline`, `--budget`, default balanced).
4. **film**: `film.toml` + one Python file per shot + post (transitions, text overlays, audio, encode) (`hf blender film ...`).
5. **skills**: `skills/hf-blender/SKILL.md` + reference files read on demand.

## CLI (Python >=3.10 package, repo is an `hf` CLI extension: `hf extensions install Wauplin/hf-blender` -> `hf blender ...`)
`init, doctor, still, estimate, render, bake, film, status, stop, costs, hardware, projects`. `--json` on all reading commands. Only dependency: huggingface_hub (local side). Local machine needs neither Blender nor ffmpeg.

## Film format
```
myfilm/
  film.toml          title, fps, size, engine/quality preset, palette/fonts, ordered [[shot]] (id, duration, transition to next), [[text]] overlays, [audio]
  shots/<id>.py      def build(ctx): builds + animates a scene. ctx: fps, frames, duration, t()/beat helpers, palette, rng, assets, kit
  assets/  audio/
```
A shot may be a `.blend` instead (`blend = "assets/x.blend"`, `camera = "Cam"`). `kit` (pure bpy, single importable package that also works outside films) = cameras, easing, lights, materials, text, particles, etc.
Text, captions, transitions, grade happen in POST: changing them never re-renders 3D. Shots with transitions render extra handle frames.

## Storage: one PRIVATE bucket per user, `<user>/blender-projects`
```
<project>/                         kebab-case
  PROJECT.md                       what it is, current best run, how to resume (generated, agent may add notes)
  shots/<shot>-<hash8>/            content-addressed: shot source + assets + render settings -> scene.blend, frames/0001.png, shot.json
  runs/<YYYYMMDD-HHMM>-<slug>/     one iteration: run.json (settings, estimate, ACTUAL time/cost, job ids, shot hashes), source/ (exact copy), out/ (film.mp4, poster.jpg, preview.gif, contact.jpg, thumbs), logs/
  audio/  assets/                  shared inputs
```
Unchanged shots are reused from their hash, so a new iteration only pays for what changed. Public media of this repo: `Wauplin/hf-blender-media` (public bucket).

## Orchestration
Coordinator job (cheap CPU) + GPU workers in one network group (max 100 jobs per group: 99 workers). Workers pull frames, late or failed workers cost only their own time, stragglers are re-issued, frames are streamed back, encode runs while rendering. The laptop can disconnect. Every job has a timeout, labels `hf-blender=1, project, run, role`. Worker exit when no frames are left. Real cost read back from the Jobs API.

## Rules for contributors (agents)
- Brand-new, original content only. Do not read or reuse anything from the owner's other projects or buckets; nothing personal in the repo, media or commits.
- EVERY job: `--timeout`, labels `hf-blender=1` and `agent=<you>`. Cancel your own leftovers before finishing. NEVER touch jobs without your label (the account runs others, e.g. `launchpad daemon`).
- Render on Jobs, not on the local machine (shared, 8 cores). Parallelise with several jobs rather than waiting for one.
- Raw data as JSON/CSV in `benchmarks/data/`, committed. Experiments bucket: `hf://buckets/Wauplin/blender-projects/_bench/<agent>/`.
- Own clone per agent, commit only your paths, `git pull --rebase` then push to `main`, small commits. No secrets.
- LOOK at your images (Read tool on downloaded JPGs) before calling a visual good.
