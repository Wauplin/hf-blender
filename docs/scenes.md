# One scene, without a film

`hf blender still`, `estimate`, `render` and `bake` take a `.blend`, or a `.py` like this one. No project file. For pictures instead of a video: [`hf blender image`](images.md), with the same scenes.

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
| `width`, `height` | from `--size` (1920x1080; 3840x2160 for `image`) |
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
A `.blend` that names a texture by a relative path (`//textures/wood.png`) still needs it: only the `.blend` is sent. Give `--assets textures`, or pack it in the file.
A scene that imports a file next to it needs it in `--assets` too (the command says so). Physics: [simulation.md](simulation.md). `examples/loops` has five complete scenes.
(Inside a film, `ctx` has more: [film.md](film.md).)

## A new `.blend`

It is opened on a CPU first, before any GPU starts: missing files and a missing camera cost a fraction of a cent. The command then says what it renders (frames, size, engine, samples, camera).

## Size of the picture

A `.blend` renders at its own size, **`resolution_percentage` included**: 1920x1080 at 50% gives a video of 960x540. `--size 1920x1080` sets the size and puts the percentage back to 100.
For stills, `--scale 50` replaces the percentage. The command says what it renders, and warns when the percentage is not 100.

## Get the frames

`render` gives a video. The frames stay in your bucket, one folder per version of the scene, also after a stop:

```bash
hf blender frames <project> [run id] --out frames     # without --out: only says where they are
hf blender render scene.blend --frames-out frames     # or at once, next to the video
```

The files are `0001.png`, `0002.png`..., in one folder per shot when there are several. Only the frames, no video: `--finish none`. For a compositor: `--format exr --finish none`, or `--color-depth 16` for PNG. In a film, frames are those of each shot, before transitions, text and grade.
