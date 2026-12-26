# /// script
# dependencies = ["torch", "torchvision", "transformers>=5", "pillow", "numpy", "scipy", "pycocotools", "albumentations"]
# ///
"""Does it help? The same detector, the same number of steps, only the training pictures change. Tested on real photos of other scenes.

python train.py NAME REAL SYNTH SEED: numbers of real and of rendered training pictures."""

import contextlib
import io
import json
import os
import random
import sys
import time

import albumentations as A
import numpy as np
import torch
from PIL import Image
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval
from transformers import AutoImageProcessor, AutoModelForObjectDetection

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
name, REAL, SYNTH, SEED = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
STEPS, BATCH, SIZE = int(os.environ.get("STEPS", 2000)), 16, 640
MODEL = os.environ.get("MODEL", "ustc-community/dfine-small-coco")
R, OUT = os.environ["DATA"], os.environ["OUT"]
PARTS = [5, 8, 9, 10, 11, 12]
TRAIN = [3, 5, 6]
CLOTH, BENCH = [2, 4], [11, 12, 16, 17, 18]
SAME = "bench" in name  # the 20 real photos also come from the bench of the test: scene 11 leaves the test
if SAME:
    TRAIN, BENCH = TRAIN + [11], [12, 16, 17, 18]
random.seed(SEED)
np.random.seed(SEED)
torch.manual_seed(SEED)
gt = json.load(open(f"{R}/tless/gt.json"))


def real(scenes):
    out = []
    for s in scenes:
        g, info = (gt[f"test_primesense/{s:06d}/{k}.json"] for k in ("scene_gt", "scene_gt_info"))
        for i in g:
            b = [
                (PARTS.index(o["obj_id"]), *q["bbox_visib"], q["visib_fract"])
                for o, q in zip(g[i], info[i])
                if o["obj_id"] in PARTS
            ]
            out.append(
                (
                    f"{R}/tless/test/{s:06d}_{int(i):06d}.jpg",
                    [x[:5] for x in b if x[5] >= 0.1],
                    [x[:5] for x in b if x[5] < 0.1],
                    s,
                )
            )
    return out


train = real(TRAIN)
random.shuffle(train)
train = train[:REAL]
synth = json.load(open(f"{R}/synth/boxes.json"))
keys = sorted(synth)[:SYNTH]
rendered = [(f"{R}/synth/{k}.jpg", synth[k], [], 0) for k in keys]
test = real(CLOTH + BENCH)
print(
    name,
    "real",
    len(train),
    "rendered",
    len(rendered),
    "test",
    len(test),
    "boxes",
    sum(len(t[1]) for t in test),
    flush=True,
)
cache = {}


def load(p):
    if p not in cache:
        cache[p] = np.array(Image.open(p).convert("RGB"))
    return cache[p]


aug = A.Compose(
    [
        A.RandomResizedCrop((SIZE, SIZE), scale=(0.35, 1), ratio=(0.8, 1.7), p=1),
        A.ColorJitter(0.35, 0.35, 0.35, 0.04, p=0.8),
        A.ToGray(p=0.1),
        A.OneOf([A.GaussianBlur((3, 5)), A.MotionBlur(5), A.Sharpen()], p=0.4),
        A.GaussNoise(std_range=(0.01, 0.06), p=0.6),
        A.ImageCompression(quality_range=(50, 95), p=0.3),
    ],
    bbox_params=A.BboxParams(format="coco", label_fields=["c"], min_visibility=0.2, min_area=60),
)
MEANS = AutoImageProcessor.from_pretrained(MODEL)


def tensor(a):
    x = torch.from_numpy(np.ascontiguousarray(a)).permute(2, 0, 1).float() / 255
    if MEANS.do_normalize:
        x = (x - torch.tensor(MEANS.image_mean)[:, None, None]) / torch.tensor(MEANS.image_std)[:, None, None]
    return x


class Data(torch.utils.data.Dataset):
    def __len__(self):
        return STEPS * BATCH

    def __getitem__(self, k):
        r = random.Random(SEED * 10**7 + k)
        np.random.seed(r.randrange(2**31))
        pool = train if not rendered or (train and r.random() < 0.5) else rendered  # both: half and half
        p, b, _, _ = r.choice(pool)
        q = aug(image=load(p), bboxes=[x[1:] for x in b], c=[x[0] for x in b])
        box = np.array(q["bboxes"], "f4").reshape(-1, 4) / SIZE
        box[:, :2] += box[:, 2:] / 2
        return tensor(q["image"]), dict(
            class_labels=torch.tensor(np.array(q["c"]), dtype=torch.long).reshape(-1), boxes=torch.tensor(box)
        )


model = AutoModelForObjectDetection.from_pretrained(
    MODEL,
    num_labels=6,
    id2label={i: f"part {p}" for i, p in enumerate(PARTS)},
    label2id={f"part {p}": i for i, p in enumerate(PARTS)},
    ignore_mismatched_sizes=True,
).cuda()
slow = [p for n, p in model.named_parameters() if "backbone" in n and p.requires_grad]
fast = [p for n, p in model.named_parameters() if "backbone" not in n and p.requires_grad]
opt = torch.optim.AdamW([dict(params=slow, lr=2e-5), dict(params=fast, lr=2e-4)], weight_decay=1e-4)
sched = torch.optim.lr_scheduler.LambdaLR(
    opt, lambda s: min(1, (s + 1) / 200) * (0.5 + 0.5 * np.cos(np.pi * min(1, s / STEPS))) + 0.01
)


@torch.no_grad()
def predict():
    model.eval()
    out = []
    for k in range(0, len(test), 16):
        part = test[k : k + 16]
        a = [np.array(Image.fromarray(load(t[0])).resize((SIZE, SIZE), Image.BILINEAR)) for t in part]
        with torch.autocast("cuda", torch.bfloat16):
            r = model(pixel_values=torch.stack([tensor(x) for x in a]).cuda())
        s, c = r.logits.float().sigmoid().flatten(1).topk(100)
        q = c // 6
        c = c % 6
        b = r.pred_boxes.float().gather(1, q[..., None].expand(-1, -1, 4))
        for i in range(len(part)):
            h, w = load(part[i][0]).shape[:2]
            x = b[i].cpu().numpy() * [w, h, w, h]
            x[:, :2] -= x[:, 2:] / 2
            out += [
                dict(image_id=k + i, category_id=int(c[i, j]), bbox=x[j].tolist(), score=float(s[i, j]))
                for j in range(100)
            ]
    model.train()
    return out


def score(found, scenes):
    ids = [i for i, t in enumerate(test) if t[3] in scenes]
    ann = []
    for i in ids:
        for ig, bs in ((0, test[i][1]), (1, test[i][2])):
            ann += [
                dict(
                    id=len(ann) + j + 1,
                    image_id=i,
                    category_id=b[0],
                    bbox=list(map(float, b[1:])),
                    area=float(b[3] * b[4]),
                    iscrowd=ig,
                    ignore=ig,
                )
                for j, b in enumerate(bs)
            ]
    with contextlib.redirect_stdout(io.StringIO()):
        g = COCO()
        g.dataset = dict(images=[dict(id=i) for i in ids], annotations=ann, categories=[dict(id=k) for k in range(6)])
        g.createIndex()
        e = COCOeval(g, g.loadRes([f for f in found if f["image_id"] in set(ids)]), "bbox")
        e.evaluate()
        e.accumulate()
        e.summarize()
    return dict(mAP=round(float(e.stats[0]), 4), AP50=round(float(e.stats[1]), 4))


log = []
t0 = time.time()
model.train()
loader = torch.utils.data.DataLoader(
    Data(),
    batch_size=BATCH,
    num_workers=int(os.environ.get("CPUS", 4)),
    collate_fn=lambda b: (torch.stack([x[0] for x in b]), [x[1] for x in b]),
    persistent_workers=True,
)
for step, (x, y) in enumerate(loader, 1):
    with torch.autocast("cuda", torch.bfloat16):
        loss = model(
            pixel_values=x.cuda(non_blocking=True), labels=[{k: v.cuda() for k, v in t.items()} for t in y]
        ).loss
    opt.zero_grad()
    loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 0.1)
    opt.step()
    sched.step()
    if step % 100 == 0 and step % 500:
        print(name, step, round(float(loss), 2), round(time.time() - t0), "s", flush=True)
    if step in (STEPS // 4, STEPS // 2, STEPS):
        f = predict()
        log.append(
            dict(
                step=step,
                seconds=round(time.time() - t0),
                all=score(f, CLOTH + BENCH),
                cloth=score(f, CLOTH),
                bench=score(f, BENCH),
                bench4=score(f, [12, 16, 17, 18]),
            )
        )
        print(name, json.dumps(log[-1]), flush=True)
os.makedirs(OUT, exist_ok=True)
json.dump(
    dict(
        name=name,
        real=REAL,
        synth=SYNTH,
        seed=SEED,
        steps=STEPS,
        model=MODEL,
        log=log,
        found=[x for x in f if x["score"] > 0.3],
        files=[os.path.basename(t[0]) for t in test],
    ),
    open(f"{OUT}/{name}.json", "w"),
)
