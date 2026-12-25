# Only one part

| Part | How |
|---|---|
| **Scenes and scripts that exist** | one `[[shot]]` per script, with `script = "shots/a.py"` and `blend = "assets/scene.blend"`: the scene is opened, then `build(ctx)` changes it |
| **Your own command** | `hf blender run <project> --flavor t4-small --timeout 10m --files my.py -- python3 my.py`. `--workers N`: N jobs, each with its `WORKER` number. It has the labels, the image, and the project folder at `/project`; what it writes in `$OUT` is kept. `status`, `stop`, `costs` and the studio see it |
| **Frames made elsewhere** | `hf blender assemble frames/ --fps 24 --audio music.wav --project <project>`: one CPU job gives the video. The folder may be in a bucket |
| **The image** alone, when nothing above fits | `hf jobs run --flavor t4-small --timeout 10m -l hf-blender=1 -l group=<project> -v hf://buckets/<user>/<bucket>:/data cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1 blender -b --factory-startup --gpu-backend vulkan -P /data/scene.py`. Cycles must be told to use the GPU. [runtime](https://github.com/Wauplin/hf-blender/blob/main/runtime/README.md) |
| **The fleet**, with your own `.blend` | `hf blender render scene.blend` |
| **The fleet, without a video** | `--finish none`: frames only. `--finish my_step.py:function`: your own last step |
| **EXR for a compositor** | `--format exr --finish none` |
| **Pictures**, no video | `hf blender image` ([images.md](https://github.com/Wauplin/hf-blender/blob/main/docs/images.md)); in Python `from hf_blender.images import render_images` |
| **The price** alone | `hf blender estimate`; `--quick` without any job, can be 3 times wrong |
| **The kit** | copy one file of `src/hf_blender/kit/` next to your script: each works alone |
| **Transitions, text, grade** on pictures that you have | `Finisher` in [film.md](https://github.com/Wauplin/hf-blender/blob/main/docs/film.md#use-only-one-part) |
| **A 3D asset**, for Blender or anything else | `hf blender asset make photo.jpg`: a GLB ([assets.md](assets.md)) |
| **A song**, its beats, the times of its words | `hf blender song`; for a song that exists `--audio` ([songs.md](songs.md)) |
| **Music, effects, voice, beats** | [audio.md](audio.md) |
| **Python instead of the shell** | `from hf_blender import RenderJob, Shot, render`, `from hf_blender.estimate import estimate` |

Do not rebuild what exists around the image: distribution of frames, retries, billing and cleaning are the hard part, and `hf blender render` does them.
