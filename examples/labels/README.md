# Training pictures with exact labels

**The question: I have CAD files of my parts and few photos. Do rendered pictures help my detector?** Here, yes, if a few real photos go with them.
2,000 pictures with 6,720 boxes that nobody drew: **$0.74** for the pictures and **$0.46** for their labels (we had announced $0.43 and $0.27).

![Rendered pictures of white electrical parts, with their boxes](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/blog/labels-rendered-v1.jpg)

## The result

The parts, the CAD files and the photos are from [T-LESS](https://huggingface.co/datasets/bop-benchmark/tless) (CC BY 4.0). The same small detector ([D-FINE](https://huggingface.co/ustc-community/dfine-small-coco)), 1,500 steps each time,
scored on **350 real photos of 7 scenes that no training saw**. Higher is better, 1 is perfect. In brackets: a second run with another random seed.

| Trained on | mAP |
|---|---|
| 5 real photos | 0.11 |
| 20 real photos | 0.14 (0.18) |
| 150 real photos | 0.34 |
| 500 renders | 0.37 |
| 2,000 renders | **0.47** (0.46) |
| 2,000 renders and 20 real photos | **0.54** (0.48) |
| 2,000 renders and 150 real photos | 0.57 |

![Real photos with what each detector found](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/blog/labels-tested-v1.jpg)

**The score hides the false finds.** On the photos of this picture (every 25th, not chosen), renders alone find all 6 parts, and 17 things that are not there. With 20 real photos added: 6 parts, 4 false. Do not deliver a detector that saw only renders.

All runs are in [scores.csv](scores.csv).

## Are the labels right?

- 3,306 boxes of the pictures against the CAD file projected without Blender: half are within 0.43 pixel, 93% within 1. The others are smaller, because something in front hides a part of them.
- That projection against 1,094 boxes published with T-LESS: all within 1.8 pixels.

## Make it

```bash
pip install huggingface_hub pillow numpy scipy trimesh
python fetch.py data                                   # CAD, 1,000 real photos and their boxes: 210 MB, 22 s in a job
python layouts.py data/cad layouts.npz 2000            # where each part lies in each picture
ln -s data/cad cad
hf scene render parts.py --assets cad layouts.npz --frames 1-2000 --size 720x540 --samples 32 --finish none
hf scene render parts.py --assets cad layouts.npz --frames 1-2000 --size 720x540 --samples 1 --denoiser none --finish none --params '{"labels": true}'
```

Try `--frames 1-20` first. Then `labels.py` checks the boxes, `pack.py` turns the two renders into JPG files and `boxes.json`, and `train.py` trains and scores; `go.sh` shows how we ran all the trainings on one GPU, with the paths of our job.
`train.py` reads `$DATA/tless/gt.json`, `$DATA/tless/test/`, `$DATA/synth/*.jpg` and `$DATA/synth/boxes.json`, and writes in `$OUT`.
Put the pictures in a few archives before a training job reads them: 2,000 loose files on a bucket cost us a cancelled job.

## Limits

- One set of six parts, excellent CAD files, one recipe, one or two runs that differ by up to 0.06.
- The real training photos come from three arrangements and repeat themselves, which favours the renders. We had also seen photos of the test bench before we drew the backgrounds.
- Not compared with cutting parts out of photos and pasting them, which is cheaper.
- [BlenderProc](https://github.com/DLR-RM/BlenderProc) does this job already, with more kinds of labels. What this adds: nothing to install, a price before, and 2,000 pictures in minutes.
