# Simulations on a fleet

**Bake once on a CPU job, then render the result.** A worker opens the scene and jumps straight to frame 87: it never
played frames 1 to 86, so a rigid body, a cloth or a soft body has not moved yet. Blender does not complain: you get a cube still
hanging in the air (`tests/test_bake.py` shows it). `still`, `estimate` and `render` warn when they open such a scene. Simulating again on each GPU would work, and cost a simulation per worker.

```bash
hf blender bake   cloth_sim.py                                   # bake(ctx) on a CPU job, result in bakes/cloth-sim/
hf blender render cloth.py --assets bakes/cloth-sim              # build(ctx) plays it back, on any number of workers
```

## Two files

```python
# cloth_sim.py
def bake(ctx):                                   # ctx as in build(ctx), plus ctx.out: a folder for the result
    from hf_blender.kit import bake
    cloth = ...                                  # a mesh with a cloth or soft body modifier
    points = bake.record_mesh(cloth, 1, 480)     # plays the scene once
    bake.save_mesh(ctx.out / "cloth.pc2", points)

# cloth.py
def build(ctx):
    from hf_blender.kit import bake
    cloth = ...                                  # the same mesh, without the simulation; add Subdivision after it
    bake.play_mesh(cloth, ctx.root / "bakes/cloth-sim/cloth.pc2", first=ctx.frame_start)
```

Rigid bodies: `record_objects`, `save_objects`, `play_objects` (one keyframe per frame). Anything else: write the files you like in `ctx.out`.
What `bake(ctx)` prints comes back to your terminal: print the numbers that tell whether the simulation is good.

Why two files: a bake is stored under the hash of its file, assets, `--params`, `--frames` and `--fps`. Changing a light in `cloth.py` never
simulates again. Changing `cloth_sim.py` bakes again, and the new result, an asset, changes the hash of the shot: old frames are never mixed
with new physics. If `cloth.py` imports `cloth_sim.py` (to share a mesh), send it too: `--assets bakes/cloth-sim cloth_sim.py`.

Options: `--flavor` (default `cpu-upgrade`, 8 vCPU; physics hardly uses more than one), `--params`, `--timeout`, `--force`, `--out`, `--json`.
Try several values at once: each `hf blender bake --params ... --out ...` is its own job, for less than a cent.

## A .blend

```bash
hf blender bake  scene.blend                     # bakes every physics cache and simulation zone, saves them inside the file
hf blender still bakes/scene/scene.blend --at 80
```

Tested with a rigid body, a cloth and a soft body ([frame 45 without and with a bake](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/unbaked-baked-1.jpg)).
Fluids (Mantaflow) write a cache folder instead: bake them in Blender, then send that folder with `--assets`.

## Where it lives

`<project>/bakes/<name>-<hash8>/`: `src/`, `out/`, `bake.json` (time, cost, log). The local copy is what `--assets` sends, so each shot keeps
its own copy in `shots/<shot>-<hash8>/src/` and stays complete. The result travels through your machine: fine for tens of MB, slow for GBs.

| file | size |
|---|---|
| points of a mesh (PC2) | 12 bytes per point and frame: 9,000 points x 150 frames = 16 MB |
| rigid bodies (npz) | under 28 bytes per object and frame |

## Loops

`hf blender render --finish loop` adds `preview.webp` and compares the step from the last frame to the first with its neighbours. It caught a one-pixel
error of 32-bit geometry nodes in `examples/loops`. The last frame must not repeat the first: 150 frames, frame 151 = frame 1.

Physics never repeats by itself. Ways to close it, best first:

1. **The same object, shifted in time** (`examples/loops/marbles_sim.py`): bake one marble, show it N times, one beat apart. Exact. Then
   drop them all together once, collisions on, to check that they do not meet.
2. **Driven, closed where it is most alike** (`examples/loops/twirl_sim.py`): move the cloth with a periodic motion and record several periods.
   `loop, gap = kit.bake.close_loop(points, period, blend)` finds the moment where the recording is closest to itself one period later, and melts
   the two there. Damping alone was not enough: the folds of our skirt still differed by 10 cm on average (hem radius: 1.5 m) after nine periods.
3. **Out of sight**: start and end with the object hidden or at rest.

A `gap` that is large against the size of the folds means a visible morph: record more periods, or choose a calmer motion.
`save_mesh(..., loop=True)` adds a sample on each side, so that motion blur is right on the first and on the last frame.

## Traps

- Play from the first frame of the cache, one frame at a time. `record_*` does it.
- Rigid bodies: more substeps are not better for bounces. The same ball, hitting the same bar at 3.1 m/s, came back at 2.1 m/s with 10 substeps
  per frame, 1.0 m/s with 40, and not at all with 100 (Blender 5.2.6, 30 fps, bounciness 0.6).
- A body switched from animated to dynamic starts to fall one frame earlier than its keyframe says.
- Hide an object for the frames where it travels back to its start, or motion blur draws the trip.
