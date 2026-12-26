"""The CAD files and the real photos of T-LESS (CC BY 4.0), read out of the archives on the Hub without downloading them whole.

python fetch.py FOLDER      writes cad/obj_000001.ply..., test/000002_000003.jpg..., gt.json: 1,000 photos, 210 MB
"""

import io
import json
import sys
import zipfile
from pathlib import Path

from huggingface_hub import HfFileSystem
from PIL import Image

out = Path(sys.argv[1])
(out / "cad").mkdir(parents=True, exist_ok=True)
(out / "test").mkdir(exist_ok=True)
hub = HfFileSystem()


def archive(name):
    return zipfile.ZipFile(hub.open(f"datasets/bop-benchmark/tless/{name}", "rb", block_size=2**24))


models = archive("tless_models.zip")
for name in models.namelist():
    if "models_cad/" in name and name.endswith(".ply"):
        (out / "cad" / Path(name).name).write_bytes(models.read(name))

photos, truth = archive("tless_test_primesense_bop19.zip"), {}
for name in photos.namelist():
    path = Path(name)
    if path.name in ("scene_gt.json", "scene_gt_info.json", "scene_camera.json"):
        truth["/".join(path.parts[-3:])] = json.loads(photos.read(name))
    elif path.parent.name == "rgb" and path.suffix in (".png", ".jpg"):
        picture = Image.open(io.BytesIO(photos.read(name))).convert("RGB")
        picture.save(out / "test" / f"{path.parts[-3]}_{path.stem}.jpg", quality=95)
(out / "gt.json").write_text(json.dumps(truth))
print(len(list((out / "cad").iterdir())), "parts,", len(list((out / "test").iterdir())), "photos")
