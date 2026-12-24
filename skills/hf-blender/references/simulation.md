# Simulation

**A simulation must be baked.** Workers jump straight to their frames: physics that is not baked has not happened yet, and Blender says nothing. `hf blender` warns.

```bash
hf blender bake marbles_sim.py --fps 30                            # bake(ctx) on a CPU job, writes bakes/marbles-sim/
hf blender still marbles.py --assets bakes/marbles-sim --frames 1-144 --fps 30 --at 40
```

Ran with the two files of `examples/loops`: 21 s and $0.0005 for the bake.

- **Two files**: one simulates and records (`kit.bake.record_mesh`, `record_objects`), the other plays back (`play_mesh`, `play_objects`), with lights and materials. A change of light then
  never simulates again.
- **In a film**: bake first, put the result in `assets/`, play it with `ctx.asset("cloth.pc2")` and `first=ctx.start`.
- **A `.blend`**: `hf blender bake scene.blend` returns it with its caches inside. Rigid bodies, cloth, soft bodies: tested. Fluids: bake in Blender, send the cache folder with `--assets`.
- Print in `bake(ctx)` the numbers that say whether it is good: largest speed, distance to the floor, objects that left.
- Try values side by side: one `hf blender bake --params '{"stiffness": 5}' --out bakes/a` each, less than a cent.
- **Often you do not need one**: motion written with functions of time is exact, free, loops, and is easier to direct. The marbles above are one simulated marble, copied.
- Bounces get weaker with more substeps, not more exact: tune by looking.

**Seamless loops**: `--finish loop` compares the seam with the steps around it. Ways to close a simulation, traps, file sizes:
[simulation.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/simulation.md).
