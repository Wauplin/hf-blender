# How it works

What happens between a command and a picture or a video, and where everything is kept.

[![A paper boat sails through six places of a paper world: write, price, fleet, film, bill, change](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/how-it-works/how-it-works-highlight-v1.webp)](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/films/how-it-works/how-it-works-v1.mp4)

*[The same in 39 seconds](../examples/films/how-it-works), with voice and captions, made with hf-scene: 2m52s, $0.18 on one GPU.*

```mermaid
flowchart LR
  A["Your machine<br>film.toml + Python<br>or a .blend"] -->|"hf scene"| B[("Your private bucket")]
  B --> C["Coordinator<br>small CPU job"]
  C -->|"next frame?"| D["GPU jobs<br>Blender 5.2"]
  D -->|"frames"| C
  C -->|"transitions, text,<br>grade, sound, MP4"| B
```

**Pictures** take the same way, without the last step. **Of a film, the draft comes first**: all the shots, their real cuts, text and sound, but small and without light effects ([what it leaves out](draft.md#which-look)). You say what is wrong while the agent works on the details. After that only the shots that change are paid again, and words, music and grade cost about a cent.

For the final, a few frames are measured first, on the real scene, to choose the GPUs. Workers then pull frames one by one, so a late or dead one costs little. Encoding runs while frames arrive.
You can close your laptop (`--detach`). Every job has a timeout, the labels `hf-scene=1` and `group=<project>`, and receives no token.

Everything lives in one private bucket, `<you>/scene-projects`:

```text
my-film/
  PROJECT.md                what it is, its last run, how to go on
  shots/hero-1a2b3c4d/      source, assets and frames of one version of a shot
  runs/20261224-0140-film/  one iteration: source, real price, video, logs
  latest/                   draft.mp4, film.mp4, stills/, images/: the last of each, at a fixed address
  source/                   the film folder, as `hf scene push` sent it
```

A shot is found again by the hash of its content: **a new version only pays for the shots that changed**, and new text, grade or music renders nothing in 3D.

All frames are saved, those of drafts too, and a CPU job makes the video from them: nothing is encoded on your machine. Frames are the heavy part: 2 to 3 MB each in 1080p. When a film is finished, free the space in the [studio](https://wauplin-hf-scene-studio.static.hf.space) or with `hf scene clean my-film --dry-run`:
both list the files, and say what it would cost to render them again. Films, source and prices always stay.

## Hardware in five lines

1. Light frames (under 1 s): `t4-small`, $0.40/h, several at once.
2. Heavy frames (over 5 s): `rtx-pro-6000`, $2.75/h, 2.8 to 4.6 times faster than an L4 and the only fast GPU that comes in tens.
3. Never `a100-large` or `h200`: no ray tracing cores, slower than an `l40sx1` and dearer. Nor CPU jobs, from $0.01/h: the whole render costs about the same as on one GPU, or more ([measured](hardware.md#rendering-on-cpus)).
4. Each started clock minute of each job is billed. More GPUs save time, and cost about one minute each.
5. The GPUs that are free at that moment are the main uncertainty in the time. You do not choose any of this: [`estimate`](hardware.md) does.
