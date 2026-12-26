# hf-scene

**See it before you build it.** You give your coding agent the dimensions, and it makes Blender pictures of each option, on rented GPUs, with the price known before you pay.
Next to the pictures it writes what you gave, what it really built, and what it had to assume.

> **Agents:** follow [the skill](skills/hf-scene/SKILL.md). It replaces this page.

[![From the film: a crossing in five layouts as the driver sees it, with the distance from which the child is seen](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.jpg)](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.mp4)

[The film](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/film/three-questions-v1.mp4): 70 seconds, no words spoken.

## Will the wheelchair turn?

[![Three versions of a small bathroom from the door, from above with the circle to turn in, and in the mirror, with the measured numbers](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/places/bathroom-sheet-v3.jpg)](examples/places/README.md#a-bathroom-and-a-wheelchair)

A bathroom of 2.20 x 2.40 m. Replacing the bath by a shower and a cabinet looks like the answer, but the circle to turn in only grows from 1.1 to 1.3 m (1.5 is wanted). The cabinet is in the way: with the shower alone, the circle just reaches 1.5 m.
The space beside the toilet **shrinks from 87 to 67 cm** (80 are wanted) with or without the cabinet, because the shower is wider than the bath.
With no bath, no cabinet, no step and a wider sliding door, both fit, and a seated person can see their face in the mirror.

*[Invented room](examples/places/README.md#a-bathroom-and-a-wheelchair). Wanted sizes: French rule for new homes. No therapist or builder has reviewed it.*

## Does the driver see the child in time?

[![The same crossing seen by a driver, in five versions, with the distance from which the child is seen](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/places/crossing-sheet-v2.jpg)](examples/places/README.md#a-crossing-and-a-child-behind-a-van)

At 30 km/h, a driver must see the child from 15.3 m away to stop in time. Behind a parked van, half of the child is seen from 1.4 m. With 5 m kept free before the crossing, which is French law, from 8.9 m. With 10 m free, from 17.2 m.
Widening the pavement as well as keeping the 5 m does more: 20.0 m. A second program, which shares only the sizes, finds the same within 25 cm behind a van. [Watch the car arrive](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/blog/crossing-v1.mp4).

*[Invented street](examples/places/README.md#a-crossing-and-a-child-behind-a-van), dry road. If the child stands 1 m from the kerb instead of 0.5, the wider pavement is no longer enough. Not a road safety study.*

## How much shade will the trees give, and when?

[![Five versions of a square in July: today, young trees, the same trees ten years later and as large as the old ones, sails, with the share in the shade](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/places/square-sheet-v1.jpg)](examples/places/README.md#a-square-in-july)

Place de la République, Paris, on 21 July at 15:00. 24 new trees raise the shade of the bare middle from 4.5% to 6.2%. After about ten years they give 21%, eight sails 26%.
Compared with an aerial photo of another day, sun and shade agree on 92% of the open ground, without the trees and their shadows; 84% with them and the monument. A map without any shade would score 59% on that open ground.

*[Open data](examples/places/README.md#a-square-in-july) of IGN and Ville de Paris; the plans are invented. The hour of the photo and the width of the crowns were fitted to it, so trust the order more than the figures. Shade is not temperature.*

## Ask for yours

You need a Hugging Face account with [credits for Jobs](https://huggingface.co/docs/hub/jobs-pricing), the [`hf` CLI](https://huggingface.co/docs/huggingface_hub/guides/cli) logged in, and a tape measure. No Blender and no GPU. Paste this into Claude Code, Codex, Cursor or another agent with a shell:

```text
Read https://raw.githubusercontent.com/Wauplin/hf-scene/main/skills/hf-scene/SKILL.md and follow it.
I have to decide: <the island in the kitchen, or a table?>
I measured: <the room, doors, windows, heights, what stays where it is>.
Show me each version from <the door>, and from above. Tell me what you had to assume.
```

To install it for good:

```bash
hf extensions install Wauplin/hf-scene        # the command: hf scene
npx skills add Wauplin/hf-scene               # the skill, for any agent
```

**Pictures first.** They answer most questions, and a change costs 1 to 4 cents to look at. A video is worth it when time or the viewpoint is part of the question: a day of sun, a walk, a car that arrives.

## What it costs

| | Wait | Price |
|---|---|---|
| A draft of all versions, to look at and correct | a minute, or several when GPUs are busy | 1 to 4 cents |
| A finished picture in 4K | 40 to 80 s | 5 to 9 cents |
| [75 small maps](docs/images.md#many-small-pictures) of the shade on the square | 2m29s | 33 cents |
| 10 s of video of an interior, 1080p *(extrapolated)* | 3 min | $2.31 |

You hear the price before each finished render, and nothing goes above `--max-usd`. The guess before a first draft can be wrong by three times: the maps cost twice what was announced.
The drafts and corrections of a project often cost more than its last render. [Prices, and where we were wrong](docs/costs.md).

## The record

The bathroom prints this, saves it as `made-of.json`, and writes it inside each picture (extract):

```text
A shower and a cabinet instead of the bath: free circle to turn 1.31 m (wanted 1.50 m or more: NO; check: 1.31 m);
                                            beside the toilet 0.67 m (wanted 0.80 m or more: NO; check: 0.67 m)
          given                             built                             source
  shower  0.00 0.90 1.50 2.40 0.00 0.15 m   0.00 0.90 1.50 2.40 0.00 0.15 m   plans.json
  assumed  eyes of the person: 1.15 m (usual for somebody seated: measure yours)
```

"Built" is [measured](docs/measure.md) on the finished 3D objects. "Check" is the same answer found in another way, here from the plan alone. If they differ by more than the tolerance, nothing is rendered.

## What it does not do

- **It has no professional validity**: not for structure, permits, safety or medical advice. Take the pictures to the person who knows.
- **Wrong measurements give convincing wrong pictures.** The record shows what you gave, not whether you measured well.
- It covers only what the scene contains. Pipes, a door that opens the other way, a wet road: ask what was left out.
- If a plan is enough, [Sweet Home 3D](https://www.sweethome3d.com/) is free. More in [when to use something else](docs/comparison.md#when-to-use-something-else).
- The code of a scene is written by an agent, and it makes mistakes. Look at the pictures, and at the list of what was assumed.

## Also useful for

- **[A manual without words](examples/manual)**, from the CAD file of a real part, with a check that each piece can get in. No reader has built from it yet.
- **[Training pictures with exact labels](examples/labels)**: on 350 real photos, a detector trained on 2,000 renders scored 0.47 and 0.46 in two runs. With 20 real photos added: 0.54 and 0.48, so the gain is not sure. On the four photos that we looked at, they brought the false finds from 17 to 4.
- **[Water at the door](examples/flood)**: what a river level means in one street. For a very large flood, it is within about 0.3 m at the four street marks, and wrong by up to 2.3 m on the wall of the quay. For a middling flood it is wrong. It is not a hazard map.

## What else it can make

The tool began with the renovation of a cellar. It renders any [`.blend` or Python scene](docs/README.md#take-only-the-part-you-want), as pictures or as a film: see the [gallery](examples/README.md).

[All docs](docs/README.md) · [How it works](docs/how-it-works.md) · [Your projects and their price, in the studio](https://wauplin-hf-scene-studio.static.hf.space) · [Contribute](CONTRIBUTING.md)

Apache-2.0. Blender is a trademark of the Blender Foundation, which has no part in this project.
