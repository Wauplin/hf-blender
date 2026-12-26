# 3D assets from a photo or a sentence

```bash
hf scene assets make lamp.jpg                                 # assets/lamp/lamp.glb, and takes.jpg to choose among 4
hf scene assets make "a red tin toy robot, arms stretched out to the sides, legs apart" --name robot
hf scene assets animate robot --motion "walks in and waves"  # prints the lines for the scene, and motion.jpg to look at
```

Type them in the folder of your film (or add `--project my-film`). In a scene:

```python
lamp = kit.asset.load(ctx.asset("lamp"), height=0.4)   # on the floor, 40 cm high. at=(x, y, z), facing=degrees
kit.asset.groove(lamp, ctx.beats)                      # dances to the music of the film
```

![A red toy robot, a fox and a kettle made by hf scene assets make, in one Blender scene](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/generate/toys-v1.webp)

*A sentence, a picture of a fox, a picture of a kettle. A model drew both pictures: we have not tested real phone photos yet. Rendered in Blender with Cycles.*

**These are props.** A model invents the sides that it does not see, and the size is the one you type: never measure a room, or decide if something fits, with one of them. Build that thing as a box with its real dimensions.

**When not to**: a shape that you can say in ten lines of Python (a box, a bottle, a phone, a logo) is better modelled: exact, light, and free. So is everything that light goes through, that must open or turn, or that must have
an exact size or a readable small text. Take `assets make` for what is long to model: toys, animals, plants, tools, furniture, vehicles, characters.

## What you get

`assets/<name>/` in your folder, the same in your bucket:

| File | |
|---|---|
| `<name>.glb` | one textured mesh that stands on the ground, its front to the camera |
| `preview.jpg` | the cut-out input, then the asset: front, side, back, other side, from above |
| `motion.jpg` | after `animate`: twelve moments |
| `takes.jpg` | all the takes, numbered, front and back, to choose one |
| `input.png` | what the model saw: your photo without its background, or the picture drawn from your sentence |
| `asset.json` | models and their revisions, settings, seed, price, warnings, every take |

## Choose a take

The model sees one side and invents the others, and no machine judges what it invented. So each command makes **four takes** in one Job, and puts them on one picture, `takes.jpg`: each one from the front, and from the back below, at the same scale.

- From a photo the fronts are the same: look at the backs. From a sentence each take is another object, made from another picture.
- The command prints what can be measured, and suggests a take with its reason: fewest warnings, fewest loose pieces, the outline closest to the picture. Often the measures do not tell them apart, and it says so.
- All the backs are bad? Keep the camera in front, or make other takes: the same command again adds four.

```bash
hf scene assets pick lamp take-2                      # another choice, free, without a Job
hf scene assets make lamp.jpg --takes 1               # a single one
hf scene assets make lamp.jpg chair.jpg plant.jpg     # a set in one Job, four takes of each
hf scene assets make model.glb --name lamp            # a GLB made elsewhere: same folder, same record
```

`--json` gives the same: the takes with their measures and links, and `suggested`.
A shot is rendered again when its asset changes, and only then. The takes that you did not choose stay in the bucket until `hf scene clean my-film --also takes_unused`; the chosen one is never deleted by `clean`.
The [studio](../studio) shows each asset in 3D, with its takes, moves and price.

## Where it runs, how long, how much

In a GPU Job on your account, always. The command says the price before it starts. The Job gets no token of yours, and all the models are open.

- Ctrl-C does not stop a Job: it prints the `hf scene stop` to type. The takes of a Job that goes on are found later with `hf scene assets pick lamp take-1`; those of `animate` are not.

| Measured on 25 December 2026, from Enter to the files | Time | Price |
|---|---|---|
| One object, **four takes** | 2m45s to 3m20s | $0.14 to $0.18 |
| One object, two takes | 2m20s to 2m50s | $0.09 to $0.14 |
| One object, `--takes 1` | 2m05s to 2m35s | $0.09 to $0.14 |
| `animate`, a lamp that dances | 1m30s | $0.01 |
| `animate`, a robot that walks and waves, a dog that trots | 3m30s to 4m20s | $0.04 to $0.05 |
| `animate`, a dog that sits down (a video drives it) | 4m50s | $0.23 |

A photo and a sentence take the same time. A Job spends most of it on loading the models: each further take adds 15 s, each further picture 15 to 20 s. So three more takes cost 45 s and about $0.05, and it is better to give all your pictures at once.
A bill counts the minutes of the clock that the Job touches: the same command costs $0.05 more or less by chance. `--draft` gives 30,000 faces and 2 MB instead of 100,000 and 6 to 8 MB,
for sets, crowds and small things; it is not cheaper for one asset. `--max-usd` (1 by default) refuses a dearer Job, and stops it before it costs more.
Raw data: [take_runs.json](../benchmarks/data/take_runs.json), [asset_runs.json](../benchmarks/data/asset_runs.json), [motion_runs.json](../benchmarks/data/motion_runs.json).

## A good photo

1. Three quarters, a little from above. From straight in front the depth is a guess.
2. The whole object, one object, at least 300 pixels large. A messy background is fine.
3. Soft light: reflections stay in the colours as pale patches.
4. **A character that must move: arms away from the body, legs apart, nothing in the hands.** With the arms along the body, a raised arm pulls the skin of the belly with it.
5. JPG, PNG, WebP, AVIF or TIFF. Not the HEIC of a phone: save it as JPG first.
6. The cut-out is wrong? Give a picture with a transparent background: it is used as it is.

A sentence: the object, its material, its colours, its pose. Nothing about light or camera. When you ask for arms out to the sides and they hang down in the picture, it is drawn again by itself, up to
twice, before the 3D step; a warning says when that did not help. The picture made from it is `input.png`: when that one is wrong, change the words.

| Works | Weak | Does not work |
|---|---|---|
| Toys, tools, furniture, vehicles, plants, shoes, characters, animals | Backs. A grey or plain patch where the photo stops, on fur and on smooth objects | Glass and liquids: grey and solid |
| Thin bars, wire, spokes | Glossy black, dark fur: blotches on the back | Small text, an exact size |
| Large text on the side of the photo | | Parts that open or turn: it is one mesh |

It has no real size: `height` gives it one. Things often look 20 to 40 degrees to the side, as in their photo: turn them with `facing`. The same seed does not give exactly the same asset again: keep the GLB.
A warning is printed for a cut object, a small one, thin parts that got lost, a shaky base. **None is given for a bad back, two objects in one picture, or a photo from the front.** We tried to measure smeared backs: good and bad ones gave the same numbers. Seen on about 50 objects, from generated pictures: no real phone photo was tried.

## Make it move

`animate` chooses the way from what the asset is and what you ask, says why, and prints the lines to paste.

| What | Ask | How | Expect |
|---|---|---|---|
| Two arms and two legs | walk, run, sneak, jump, wave, dance, cheer, bow, point, clap, talk, sing | a skeleton and 17 ready clips | good, the feet stay where they step |
| the same | another sentence, "bows deeply" | a model makes the clip | simple, large movements only: "kicks a ball" hardly moved |
| Animals on legs | walk, trot, run, sneak | a skeleton, then steps computed by the kit | very good |
| Animals, soft toys | sit down, shake itself, stretch | a video drives the mesh | very good, one clip on the spot, $0.23 |
| Lamps, boxes, kettles, any thing | dance, hop, nod, spin, sing | the kit, without a skeleton | always works |
| Fish, birds, cars | swim, fly, drive | the kit, with bones made for the shape | good; wheels need a look in close-up |

- It looks at the mesh: two legs or four decide, not the word "bear". It says what it takes the thing for; when that is wrong, `--subject "a toy robot standing on two legs"` wins over everything else.
- A video costs about $0.27, a skeleton with clips about $0.05: when it chooses the video, it says the difference and the cheaper command.
- Interrupted (Ctrl-C, a closed laptop)? The Job goes on. The same command later waits for it if needed and takes what it made, without paying again.
- `--route clips|code|video|any` to choose the way yourself. `--takes N`: more tries of the skeleton or of the video.
- **Robots, toys of tin or wood, statues** keep a stiff body: only the joints bend. The words of the sentence or of the name decide ("robot", "tin", "wooden"); for another one, `--subject "a wooden puppet"`; for a soft one, `--subject "a plush robot"`.
  A take that has its skeleton keeps it: make another take to change that.
- A hand that waves is kept out of the face. With very short arms and a very large head it may still touch it: look at `motion.jpg`.
- A second `animate` on the same asset replaces the lines of the first. The ready clips are all in the GLB: `kit.asset.play(robot, "dance")` needs no other Job. After a video, the file holds that clip only: for another motion, first copy it,
  `hf scene assets make assets/dog/dog.glb --name dog-sits`.
- "Sings" means nods, bobs and gestures on the words, not a mouth: these meshes have none inside. `kit.asset.mouth` draws a simple one, on request.

`kit.asset` in one table; more in the head of [kit/asset.py](../src/hf_scene/kit/asset.py):

| Any model | `load`, `hop`, `groove`, `sing`, `spin`, `look`, `sway`, `squash`, `breathe`, `glide`, `walk`, `crowd` |
|---|---|
| With legs | `walk` (`gait="walk"`, `"trot"`, `"bound"`, `"tiptoe"`), `stand` |
| With clips | `play`, `walk` |
| With bones of its shape, `rig(fish, "long")` | `swim` (`"long"`), `flap` (`"wings"`), `roll` (`"wheels"`), `springs`, `turn_joint` |

## The models

Check the licence of each one for your use.

- Shape and colours: [Pixal3D](https://huggingface.co/Comfy-Org/Pixal3D). Materials without the light of the photo: [Qwen-Image 2.1 with SUPRA-Tex](https://huggingface.co/Comfy-Org/SDForcer). Cut-out: [BiRefNet](https://huggingface.co/Comfy-Org/BiRefNet).
  Camera and depth: [MoGe](https://huggingface.co/Comfy-Org/MoGe). Picture of a sentence: [Z-Image-Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo).
- Skeleton: [SkinTokens](https://huggingface.co/VAST-AI/SkinTokens). Clips from a sentence: [Kimodo](https://huggingface.co/nvidia/Kimodo-SOMA-RP-v1.2) with a [small text reader](https://huggingface.co/ubaada/kimodo-qwen3-0.6b-adapter)
  on [Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B). `--route any`: [UniMate](https://huggingface.co/emojiiii98/UniMate-UniML3D-F60-v3-ONNX).
- Video that drives a mesh: [MiniMax-H3](https://huggingface.co/multimodalart/MiniMax-H3-Pruned) with a [LoRA](https://huggingface.co/InstantX/MiniMax-H3-Turbo-Lora-Diffusers) makes the video,
  [ActionMesh V2](https://huggingface.co/facebook/ActionMeshV2) the motion, with [DINOv2](https://huggingface.co/facebook/dinov2-large), [TripoSG](https://huggingface.co/VAST-AI/TripoSG) and [RMBG-1.4](https://huggingface.co/briaai/RMBG-1.4).

Which one is behind `best` and `fast` is written in one table, [presets.toml](../src/hf_scene/recipes/presets.toml). `asset.json` says which ones made yours.

## Another model

**A recipe of yours**, one Python file that runs on a Job: `hf scene assets make lamp.jpg --preset mine.py --set height=2`. It gives the same files, so everything after works the same.

```python
# /// script
# dependencies = ["torch", "trimesh", "pillow"]
# ///
# flavor = l4x1
from host import Refused
from PIL import Image

CARD = {"name": "mine", "makes": "a photo -> a mesh", "models": [{"id": "owner/model", "revision": "abc123"}],
        "settings": {"seed": (0, 0, 1000), "height": (1.0, 0.1, 10.0)}}     # name: (default, lowest, highest)

def load(): ...                                       # the model, on "cuda"
def prepare(inputs, settings):                        # inputs["image"] is a path, inputs["text"] a sentence
    if not inputs.get("image"):
        raise Refused("Give a picture.")
    return Image.open(inputs["image"])
def generate(work, settings):                         # the GPU part. Each yield is a line of progress
    yield 0.1, "making the mesh"
    return MODEL(work)
def finish(result, settings, folder):                 # writes model.glb, preview.jpg and front-back.jpg (for takes.jpg) if you can
    result.export(folder / "model.glb")
    return {"model.glb": folder / "model.glb"}, {"faces": len(result.faces), "warnings": []}
```

**Any other tool**: bring its GLB, `hf scene assets make model.glb --name lamp`.
