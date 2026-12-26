# Documentation

**Start here**

| I want to | Read |
|---|---|
| see a room, a shop, a street before I build it | [the questions to ask, and a first scene](../skills/hf-scene/references/decide.md), [three examples](../examples/README.md#to-decide-something) |
| make a picture whose numbers can be checked: dimensions, sun, shade, what is seen | [measure.md](measure.md) |
| make a picture, or a series: versions, angles, sizes, posters, cut-outs | [images.md](images.md) |
| understand what runs where, and what stays in my bucket | [how-it-works.md](how-it-works.md) |
| know what it will cost, and spend less | [costs.md](costs.md) |
| render a `.blend` or one Python scene | [scenes.md](scenes.md) |
| see my projects, their price, and free space | [the studio](https://wauplin-hf-scene-studio.static.hf.space), [how it works](../studio/README.md) |
| know if another tool is better for me | [comparison.md](comparison.md#when-to-use-something-else) |
| give all this to an agent | [the skill](../skills/hf-scene/SKILL.md) |

**When time or the viewpoint is part of the question: a video**

| I want to | Read |
|---|---|
| see a raw version of the whole film early | [draft.md](draft.md) |
| make a film with several shots, text and sound | [film.md](film.md) |
| add music, effects, a voice | [audio.md](audio.md) |
| use physics: cloth, rigid bodies | [simulation.md](simulation.md) |

**The machines**

| I want to | Read |
|---|---|
| choose the GPU and how many | [hardware.md](hardware.md) |
| choose the engine, the samples, the codec | [optimization.md](optimization.md) |
| know how Jobs, billing and buckets really behave | [platform.md](platform.md) |
| use the Docker image alone | [../runtime](../runtime/README.md) |

**Extras, made by models**

| I want to | Read |
|---|---|
| fill a scene with an object made from a sentence or a photo, and make it move | [assets.md](assets.md) |
| have a song sung on my words, or music made by a model | [songs.md](songs.md) |

[Examples](../examples/README.md): decisions first, then pictures, films and loops.

## Take only the part you want

| You have | You take |
|---|---|
| A `.blend` | `hf scene render scene.blend`: a video, nothing else to learn; or `hf scene image scene.blend`: [pictures](images.md) |
| One Python scene | the same, with a [`build(ctx)`](scenes.md) |
| A `.blend` and one script per shot | a film: [`script` and `blend`](film.md) in the same shot |
| A simulation | [`hf scene bake`](simulation.md), once on a CPU |
| Your own command | `hf scene run my-film --flavor t4-small --timeout 10m -- <command>`: labelled, limited, seen by `status`, `stop` and `costs` |
| Your own scripts | the Docker image [`cr.hf.co/wauplin/hf-scene-runtime:5.2.6-1`](../runtime): Blender, ffmpeg, warm caches |
| Rendered frames | `hf scene assemble frames/ --fps 24 --audio music.wav`, one CPU job; or the [post-production](film.md#use-only-one-part) alone |
| A photo of an object | `hf scene assets make photo.jpg`: a [GLB](assets.md) for any 3D program |
| Lyrics, or a song that you have | `hf scene assets song`: the [song, its beats, the time of each word](songs.md) |
| A silent video | the [soundtrack maker](audio.md) alone |

## Which page to believe

Every number says when and how it was measured. When two pages disagree: [optimization.md](optimization.md) decides on engine and samples of videos, [images.md](images.md) on those of pictures,
[hardware.md](hardware.md) on GPUs and fleets, [platform.md](platform.md) on billing. For your own scene, `hf scene estimate` beats them all.
For people who change the code: [design contract](internal/DESIGN.md), [CONTRIBUTING.md](../CONTRIBUTING.md).
