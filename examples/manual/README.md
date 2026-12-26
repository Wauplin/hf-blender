# A manual without words, from the CAD file

**The question: in which order do the parts go together, and can each one get in?** Eleven pictures: seven steps, everything apart, everything together, and one part before and after a release.
They cost **$0.14 and 1m19s** to render. When the CAD file changes, run it again.

![Seven steps and the finished part, with arrows and without a word](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/uses/manual-v1.png)

The thing is real: the front idler of the [Voron 2.4r2](https://github.com/VoronDesign/Voron-2), a 3D printer that people build from public plans, at commit `7b32e405`. Its files are under **GPL-3.0**, so they are not in this repository: the scripts download them.
Pictures that you make from them derive from that design. Name it, and follow its licence.

## Make it

```bash
export BUCKET=<you>/scene-projects V=7b32e405              # a private bucket of yours. V: the commit
./cad.sh tree.py /b/manual $V                              # CPU job: the 1,428 parts of the file, with their places
./cad.sh parts.py /b/manual '"Front Idler B:1"' $V         # CPU job: 15 meshes in place, and which ways out are free
hf buckets sync hf://buckets/$BUCKET/manual/idler idler
python order.py idler/parts.json idler/order.json          # takes it apart by itself, as far as it can
python sequence.py idler/parts.json idler/sequence.json    # checks the steps written in the file
hf scene image idler.py --assets idler --vary page=1,2,3,4,5,6,7,apart,together --draft
```

For your own thing, change the address of the file in `tree.py` and `parts.py`, the steps in `sequence.py`, and the colours and distances in `idler.py`.
`changed.py` compares the printed parts of two releases (`before-<part>.stl` and `published-<part>.stl` in one folder) and writes what was taken away and added; `--vary page=before,after` shows it.

## What was checked

| | |
|---|---|
| Meshes against the exact solids of the CAD file | sizes within 0.001 mm, volumes within 0.5% |
| Three printed parts against the files people print | volumes within 0.02% |
| Can each part come in on a straight line? | 66 pairs of parts, 15 positions each, no collision. Control: the long bolt placed before the arm is reported as blocked |
| The order against the [official manual](https://github.com/VoronDesign/Voron-2) | the same for the parts that both show. We had seen it before we wrote the steps: a comparison, not a blind test |
| The hole that moved between 2.4r1 and 2.4r2 | 5.0 mm, now in line with the pulley, as the release note says |

![The same arm before and after the release](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/uses/manual-changed-v1.png)

## What it does not show

- **Nobody has built from these pages.** Give them to one person before you publish yours.
- The bearings do not stay up alone: the official manual holds them with a bolt for a moment. The CAD file does not know that, and our pages miss it.
- The steps, the distances and the view were written by hand. `order.py` finds part of the order and then stops: it does not know that a threaded insert stays in its arm.
- 15 checked positions are not a continuous path, and nothing here knows about force, glue, or fingers.
- Voron's own drawings are already good. This is for a project without an illustrator, or whose parts change often.
