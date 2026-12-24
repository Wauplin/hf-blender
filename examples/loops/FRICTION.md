# Friction log of the loops

Five loops made with the low layer only (`bake`, `still`, `estimate`, `render` on single files) on 2026-12-23. Ranked by what it cost us.

## Fixed on the way

1. **Simulations could not be rendered on a fleet.** A worker jumps to its frame, so physics has not happened yet, and nothing warns: see
   [frame 45 without and with a bake](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/loops/unbaked-baked-1.jpg). Now `hf blender bake`, `kit.bake` and [docs/simulation.md](../../docs/simulation.md).
2. **`estimate` paid for a probe, then said "was never measured".** 4 of 8 estimates. Several runs wrote to the bucket at the same time and its listing was a
   few seconds late; the `render` that followed missed the probe too and took a default fleet of 4 T4. The files are now read directly.
3. **Loops had no finish step.** `--finish loop` adds a WebP under 3 MB that keeps its rhythm at the seam, and compares the seam with the steps around it. The check
   found a real error on its first day (24,000 x 137.5 degrees does not fit in 32-bit nodes: `bloom` moved by a pixel at the seam).
4. **Bakes had no name in `status` and `costs`**, and could not be stopped by id. They have a run id now.
5. **`build(ctx)` of a single file was documented nowhere**: we read `remote/blender_host.py` to learn what `ctx` has. Now [docs/scenes.md](../../docs/scenes.md).

## Open

*Fixed since in the framework: 3, 4 (remembered per scene), 5, 6 and 8. For 1, `estimate` now says how many GPUs it counts on.*

1. **Time estimates assume that the GPUs are there.** `bloom`: 1m55s announced on 24 T4, 4m48s in reality because 11 of them came late or never. The cost was right within 9%.
   `marbles`: 1m30s announced, 4m10s in reality.
   Say "if all 24 start", or learn from recent runs how many usually do.
2. **The cost of a short render on big GPUs is underestimated.** `twirl` on 2 RTX PRO 6000: $0.183 announced, $0.277 paid (+51%), for a wall time that was right within 7%.
   On T4 the three comparisons stay within 9%.
3. **Any edit of a scene file renders everything again**, comments and formatting included, and voids its probe. Hashing the syntax tree without docstrings would fix it.
4. **`--assets` must be repeated in every command** and forgetting it only fails on the job. A scene could declare it: `ASSETS = ["bakes/marbles-sim"]`.
5. **`--finish module:function` accepts your own module, but the CLI has no way to send it.** `RenderJob.files` exists in Python only.
6. **What `build(ctx)` prints is lost**, except in the job log. `hf blender bake` returns it; `still` should as well.
7. **A long bake is silent locally.** `kit.bake.record` prints its pace, visible in `hf jobs logs <id>` only.
8. **Nothing tells that a scene has unbaked physics.** A check at load time (rigid body world, cloth, soft body or simulation zone without a baked cache) would catch item 1 above.
9. **The first frame of the MP4 is coded better than the last one**, so a player shows a faint pulse of sharpness at the seam of very detailed loops (`bloom`). The frames themselves are fine
   (seam ratio 1.00). A two-pass encode of the loop played twice, keeping the second round, would help.
10. **A bake travels through the laptop** (down, then up as an asset). Fine for our 0.02 and 13 MB, not for a fluid.

## What worked well

- `still` at $0.007 and about 20 s changes how one works: 27 looks at real renders for 23 cents.
- Reused frames, `--params` for variants side by side, contact sheets.
- Nothing was left running, even after interrupted commands.
