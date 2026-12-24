# One scene, without a film

`hf blender still`, `estimate`, `render` and `bake` take a `.blend`, or a `.py` like this one. No project file.

```python
import bpy
from hf_blender import kit              # optional: cameras, lights, materials...

def build(ctx):                         # called once per worker, in an empty Blender; then frames are rendered in any order
    ball = kit.stage.sphere((0, 0, 1))
    ball.keyframe_insert("location", frame=ctx.frame_start)
    ...
    ctx.scene.camera = ...              # required
```

| `ctx` | |
|---|---|
| `scene` | the empty scene |
| `frame_start`, `frame_end`, `frames`, `fps`, `duration` | from `--frames` (default 1-120) and `--fps` (24) |
| `frame(seconds)` | frame number, for keyframes |
| `width`, `height` | from `--size` (1920x1080) |
| `params` | the JSON of `--params`: variants side by side, without editing the file |
| `root` | folder of the scene file. `--assets bakes/x` from the same folder is at `ctx.root / "bakes/x"` |
| `assets` | files that come from elsewhere on your disk |
| `rng` | seeded `random.Random`: use it instead of `random`, or each worker builds another scene |
| `name`, `out` | name of the scene; where `bake(ctx)` writes |

Quality given on the command line wins over what `build` sets. Everything else is plain `bpy`: motion blur, colour management, bounces.
What `build` prints comes back to your terminal. Comments, docstrings and formatting are not part of the hash: editing them renders nothing again.
After an edit, `render` names what changed and plans from the measurements made before it, with wider margins (also at another size; after a
change of engine or samples, run `estimate` again). When an update of hf-blender is the only change, it stops, says what the new frames would cost, and
asks for `--keep-frames` or `--new-frames`.
`--assets` is remembered per project and scene file: give it once, `--assets none` drops it.
Your own last step: `hf blender render scene.py --finish my_step.py:function` sends that file; `function(context)` gets a `FinishContext`
(`src/hf_blender/remote/finish.py`).
A scene that imports a file next to it needs it in `--assets` too. Physics: [simulation.md](simulation.md). `examples/loops` has five complete scenes.
(Inside a film, `ctx` has more: [film.md](film.md).)
