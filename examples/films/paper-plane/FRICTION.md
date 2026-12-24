# Friction met while making this film

Ranked by the time or money each one cost. "Fixed" means a tested commit in this repository.

## Bugs

1. **The estimate measured frames that the film never shows.** A film shot has a range with room for the longest handles (frames 1 to
   431 for a shot of 128 frames), and the probe spread its samples over all of it. Here the plane was then far outside of its world: up to 5 of 9
   probe frames did not exist in the film, the probe took over 15 minutes and its averages were wrong. *Fixed* (`remote/probe.py`, with a test).

## Missing

2. **The probe always starts on a T4.** Fine for light scenes. For volumetric clouds at 1080p one frame takes minutes there, while the project
   already holds dozens of stills measured on the GPU that will do the work. Wish: `film estimate --flavor`, and use the timings of earlier runs.
3. **A shot does not know its place in the film.** This film is one function of film time, so each shot needs its start in beats.
   `ctx` gives neither the start nor the id, so the shot list is repeated in `flight.py` and passed again as `params = { world = "..." }`.
   Moving a shot in `film.toml` alone breaks every match cut without a word. Wish: `ctx.shot`, `ctx.film_beat(frame)`.
4. **No way to work on some shots only.** `film preview` and `film render` take the whole film. Wish: `--shot reef`, above all for motion tests.
5. **One changed character in a shared helper renders everything again.** Correct, since hashes are per file, but a helper of seven shots
   is touched often. Splitting helpers by world is the only remedy; `film check` could say "7 shots changed because of flight.py".
6. **The kit stops at product scenes.** Written here for want of it: distance haze without noise, light linking for a hero object, thousands of
   objects as one mesh (`from_pydata` is too slow), baked paths, volumes, a short way to write shader nodes. All of it is in `shots/craft.py`.
7. **`kit.camera` cannot bake a camera from given matrices**: only rigs with targets. Needed by anyone with their own flight or motion data.
8. **The circle wipe has a fixed `center`.** It should accept an `anchor`, as `match` and `callout` do.

## Unclear

9. `film still` did not exist when this film started, although it is the step that everything else depends on. Two agents wrote it at the same time.
   It is there now and is the best command of the CLI.
10. `docs/audio.md` was linked before it existed. Now it is complete, and the composer followed the cuts at the first try.
11. Several runs started together meet HTTP 429 from the bucket. The CLI retries by itself, so nothing breaks, but 5 to 12 seconds go by.
12. A script error (here: numpy, in `build`) is found on a GPU, after the queue. A CPU job that only builds each scene would find it for $0.001.
13. `subtitle` puts a box behind the words when the picture is busy. For a film the `title` style with a small `size` is right; the docs do not say
    which styles have a plate.
14. Nothing tells you how the picture looks at 24 frames per second except a full render. `film preview --engine cycles --fps 12` came closest and
    should be in the docs as "motion test".
