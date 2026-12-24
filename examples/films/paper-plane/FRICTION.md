# Friction met while making this film

Ranked by the time or money each one cost. "Fixed" means a commit in this repository, by the agent of this film unless said otherwise.

## Bugs

1. **The estimate measured frames that the film never shows.** A film shot has a range with room for the longest handles (frames 1 to 431 for a shot
   of 128 frames), and the probe spread its samples over all of it. Up to 5 of 9 probe frames did not exist in the film: a probe of over 15 minutes,
   and wrong averages. *Fixed* in `remote/probe.py`, with a test.
2. **A probe is lost when its client stops.** The run finishes in the bucket, but its measurements are saved only by the laptop that waited for it.
   Asking again starts a new probe: one was paid twice here ($0.55). The numbers can be recovered from the finished run by hand (`_save_probe`), so the next
   `estimate` could do it. *Open.*
3. **The estimated time is too short**: 14, 42 and 16% over in three renders, while the cost was about 5% off or less. The last frames are the slowest shot
   (29 s each), and with a mixed fleet some of them were on the slower GPU (37 s). *Open.*
4. **Automatic text colour turned black over a night city.** It measures bright windows behind the words. `color = "paper"` settles it. *Open.*
5. `costs` prints 88 to 134 minutes for jobs that were cancelled after a few minutes. The dollars are right. *Open.*

## Missing

6. **The probe always started on a T4**, where one frame of volumetric clouds takes minutes. *Fixed* by another agent: `film estimate --probe rtx-pro-6000`.
7. **A shot does not know its place in the film.** This film is one function of film time, so each shot needs its start in beats. `ctx` gives neither
   the start nor the id, so the shot list is repeated in `flight.py` and passed again as `params = { world = "..." }`. Moving a shot in `film.toml` alone
   breaks every match cut without a word. Wish: `ctx.shot` and `ctx.film_beat(frame)`.
8. **No way to work on some shots only.** `film preview` and `film render` take the whole film. Wish: `--shot reef`, above all for motion tests.
9. **A script error is found on a GPU, after the queue** (here: numpy in `build`). A CPU job that only builds each scene would find it for $0.001.
10. **The kit stops at product scenes.** Written here for want of it: haze without noise, lights that touch one object only, thousands of objects as one
    mesh, baked paths, volumes, a short way to write shader nodes. All of it is in `shots/craft.py`.
11. **`kit.camera` cannot bake a camera from given matrices**, only rigs with targets.
12. **The circle wipe has a fixed `center`.** It should accept an `anchor`, as `match` and `callout` do.
13. One changed character in a helper of seven shots renders all of them again. Correct, but expensive. The CLI now says which file caused it, which helps a lot.

## Unclear

14. How to judge motion before the final: `film preview --engine cycles --fps 12` is the answer ($0.92 for this film), but the docs call preview an
    animatic "for about a cent".
15. `subtitle` puts a box behind the words when the picture is busy. For a film, `title` with a small `size` is right. The docs do not say which styles have a plate.
16. `film still` did not exist when this film started, and two agents wrote it at the same time. It is there now, and is the best command of the CLI.
17. Several runs started together meet HTTP 429 from the bucket. The CLI retries by itself: 5 to 12 seconds lost, nothing broken.
