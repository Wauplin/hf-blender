# When something is wrong

Read the message first: errors of `hf blender` say what to do. Then `hf blender status <project> <run id>`, then the logs in the bucket (`runs/<run>/logs/`) or `hf jobs logs <job id>`.

| What you see | Why, and what to do |
|---|---|
| `Bucket ... does not exist` | `hf blender init`, once per account |
| an option of these pages is unknown | old version: `hf extensions update blender` |
| `The scene has no active camera` | set `ctx.scene.camera`; the kit's `Rig` does it |
| `external file(s) are missing` | `--assets <file or folder>`, also for relative paths, or pack them in the `.blend` |
| `No module named` a file of yours | scene: send it with `--assets`; film: keep it in `shots/` |
| error in `build` | it comes with the Python traceback. Find it on one still, not on a render |
| `Not launched: ... above --max-usd` | intended. Ask the user, or make it cheaper; do not just raise the cap |
| `... is in the id of 2 active runs` | `stop` cancels one run at a time: give the whole id. Nothing was stopped |
| `NOT REACHED` | no fleet meets `--budget` or `--deadline`; `render` refuses a budget that cannot hold. Give more, or make it cheaper |
| `Stopped at $...: one more minute could cross the cap` | its frames are saved. The same command renders the rest, with a new full cap: add what was already spent before you tell the user the price |
| `Not launched` after an update of hf-blender | finished frames are of the old version. `--keep-frames` goes on with them, `--new-frames` pays for new ones |
| `waiting for a machine` for minutes | no GPU of that type is free. Another one: `--flavor l4x1`, or a mix `l4x1:4,t4-small:6`. The queue is free |
| slower than the estimate, right price | some GPUs came late or never. Normal; it goes on with the others |
| black or empty frame | camera inside something, light behind a wall, subject not yet revealed at that frame, or wrong frame numbers (a film shot starts at 101) |
| things differ from one frame to the next | unseeded `random`, set order, or physics without a bake: `ctx.rng`, `sorted()`, `hf blender bake` |
| spikes or veils on some frames | motion blur on a mesh that is rebuilt in each frame: `obj.cycles.use_deform_motion = False` |
| preview is right, final is not | EEVEE against Cycles: judge with `film still` |
| boiling noise | [optimisation.md](optimisation.md) |
| GPU out of memory | larger card (`rtx-pro-6000`), textures of 2K, `--procs 1` |
| the terminal closed | the jobs go on. `hf blender status <project> <run id> --wait` |
| `status` shows another run | without a run id it takes the last one by name, which may be a still of the same minute. Give the id |

**Never** loop on a failing render. Two failures of the same kind: stop, reproduce on one small still (`--scale 50`, or `--resolution 480p` for a film), then go on.
