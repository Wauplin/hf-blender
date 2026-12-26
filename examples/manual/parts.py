# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["cadquery-ocp==7.8.1.1.post1", "requests", "trimesh", "numpy", "scipy"]
# ///
"""One sub-assembly of the CAD file: each part as a mesh in place, its exact volume and size, and which ways out are free.

parts.py FOLDER "Front Idler B:1" COMMIT      reads the STEP file of the commit and FOLDER/tree.json, writes FOLDER/idler/
A part may leave along +x, -x... when its solid never cuts another solid by more than it does in place (threads overlap in place).
"""

import io
import itertools
import json
import pathlib
import sys
import time
import urllib.parse
import zipfile
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import requests
import trimesh
from OCP.Bnd import Bnd_Box
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.gp import gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.StlAPI import StlAPI_Writer
from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
from OCP.TDF import TDF_Label, TDF_Tool
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_ShapeTool

folder, wanted, sha = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
out = folder / "idler"
out.mkdir(exist_ok=True)
start = time.time()
z = zipfile.ZipFile(
    io.BytesIO(
        requests.get(
            f"https://raw.githubusercontent.com/VoronDesign/Voron-2/{sha}/CAD/Voron_2.4r2_Assembly_STEP.zip"
        ).content
    )
)
pathlib.Path("/tmp/a.step").write_bytes(z.read(z.namelist()[0]))
doc = TDocStd_Document(TCollection_ExtendedString("doc"))
r = STEPCAFControl_Reader()
r.SetNameMode(True)
r.ReadFile("/tmp/a.step")
r.Transfer(doc)
rows = [x for x in json.load(open(folder / "tree.json")) if wanted in x["path"]]
print(len(rows), "parts", time.time() - start, flush=True)


def volume(shape):
    p = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, p)
    return p.Mass()


def box(shape, tight=False):
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, b, False, False) if tight else BRepBndLib.Add_s(shape, b, False)
    return np.array(b.Get())


shapes, facts = [], []
for i, row in enumerate(rows):
    label = TDF_Label()
    TDF_Tool.Label_s(doc.GetData(), TCollection_AsciiString(row["entry"]), label, False)
    m = row["matrix"]
    t = gp_Trsf()
    t.SetValues(*m[0], *m[1], *m[2])
    shape = XCAFDoc_ShapeTool.GetShape_s(label).Moved(TopLoc_Location(t))
    name = row["path"][-1].split(":")[0] if "=>" not in row["path"][-1] else "Tension arm"
    BRepMesh_IncrementalMesh(shape, 0.02, False, 0.15, True)
    w = StlAPI_Writer()
    w.ASCIIMode = False
    w.Write(shape, str(out / f"{i:02d}.stl"))
    shapes.append(shape)
    facts.append(
        {"i": i, "name": name, "file": f"{i:02d}.stl", "volume": volume(shape), "box": box(shape, True).tolist()}
    )
    print(i, name, round(facts[-1]["volume"], 1), [round(v, 2) for v in facts[-1]["box"]], flush=True)

STEPS = [0.5, 1, 2, 3, 4, 6, 8, 11, 14, 18, 23, 29, 36, 44, 52]
WAYS = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0), "+z": (0, 0, 1), "-z": (0, 0, -1)}


def shared(a, b, way, by):
    ba, bb = box(shapes[a]), box(shapes[b])
    v = np.array(WAYS[way]) * by
    if any(ba[k] + v[k] > bb[k + 3] - 1e-3 or ba[k + 3] + v[k] < bb[k] + 1e-3 for k in range(3)):
        return 0.0
    t = gp_Trsf()
    t.SetTranslation(gp_Vec(*map(float, v)))
    moved = BRepBuilderAPI_Transform(shapes[a], t, True).Shape()
    try:
        return max(0.0, volume(BRepAlgoAPI_Common(moved, shapes[b]).Shape()))
    except Exception:
        return -1.0


def pair(job):
    a, b = job
    rest = shared(a, b, "+x", 0.0)
    result = {"rest": rest}
    for way in WAYS:
        worst, first = 0.0, None
        for by in STEPS:
            extra = shared(a, b, way, by) - max(rest, 0)
            if extra > 1.0:  # mm3
                worst, first = extra, by
                break
        result[way] = [first, worst]
    return a, b, result


free = {}
with ProcessPoolExecutor(8) as pool:
    for a, b, result in pool.map(pair, list(itertools.combinations(range(len(shapes)), 2))):
        free[f"{a},{b}"] = result
        turned = {"+x": "-x", "-x": "+x", "+y": "-y", "-y": "+y", "+z": "-z", "-z": "+z"}
        free[f"{b},{a}"] = {"rest": result["rest"], **{w: result[turned[w]] for w in WAYS}}
print("paths", time.time() - start, flush=True)
json.dump({"parts": facts, "pairs": free, "steps": STEPS}, open(out / "parts.json", "w"))


base = f"https://raw.githubusercontent.com/VoronDesign/Voron-2/{sha}/STLs/Gantry/Front_Idlers/"
drift = []
for f in (
    "[a]_tensioner_left",
    "[a]_tensioner_right",
    "front_idler_left_lower",
    "front_idler_left_upper",
    "front_idler_right_lower",
    "front_idler_right_upper",
):
    d = requests.get(base + urllib.parse.quote(f) + ".stl").content
    open(out / f"published-{f.strip('[a]_')}.stl", "wb").write(d)
    m = trimesh.load(io.BytesIO(d), file_type="stl")
    drift.append(
        {
            "file": f,
            "volume": float(m.volume),
            "size": sorted(map(float, m.extents)),
            "watertight": bool(m.is_watertight),
        }
    )
    print(f, round(m.volume, 1), np.round(sorted(m.extents), 2), m.is_watertight)
before = "https://raw.githubusercontent.com/VoronDesign/Voron-2/8b7b94f7afde67644148f20623d1b2563ce9c6bd/STLs/VORON2.4/Gantry/Front_Idlers/"
for f in (
    "[a]_tensioner_right",
    "front_idler_right_lower",
    "front_idler_right_upper",
    "[a]_tensioner_left",
    "front_idler_left_lower",
    "front_idler_left_upper",
):
    open(out / f"before-{f.strip('[a]_')}.stl", "wb").write(
        requests.get(before + urllib.parse.quote(f) + ".stl").content
    )
json.dump(drift, open(out / "published.json", "w"))
print("done", time.time() - start)
