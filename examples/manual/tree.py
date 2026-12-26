# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["cadquery-ocp==7.8.1.1.post1", "requests"]
# ///
"""STEP assembly -> tree.json (every instance: path, name, 4x4 placement, bounding box) and the shapes, pickled as BREP later.
Runs in a job: the file is 41 MB zipped."""

import io
import json
import pathlib
import sys
import time
import zipfile

import requests
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool

out = pathlib.Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
sha = sys.argv[2]
t = time.time()
data = requests.get(
    f"https://raw.githubusercontent.com/VoronDesign/Voron-2/{sha}/CAD/Voron_2.4r2_Assembly_STEP.zip"
).content
z = zipfile.ZipFile(io.BytesIO(data))
print([(i.filename, i.file_size) for i in z.infolist()])
step = pathlib.Path("/tmp/a.step")
name = next(n for n in z.namelist() if n.lower().endswith((".step", ".stp")))
step.write_bytes(z.read(name))
print("download", time.time() - t, flush=True)
doc = TDocStd_Document(TCollection_ExtendedString("doc"))
r = STEPCAFControl_Reader()
r.SetNameMode(True)
r.SetColorMode(True)
print("read", r.ReadFile(str(step)), time.time() - t, flush=True)
r.Transfer(doc)
print("transfer", time.time() - t, flush=True)
tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
rows = []


def name_of(label):
    n = TDataStd_Name()
    return n.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), n) else ""


def entry_of(label):
    from OCP.TCollection import TCollection_AsciiString
    from OCP.TDF import TDF_Tool

    a = TCollection_AsciiString()
    TDF_Tool.Entry_s(label, a)
    return a.ToCString()


def mat(loc):
    tr = loc.Transformation()
    return [[tr.Value(i, j) for j in range(1, 5)] for i in range(1, 4)]


def walk(label, loc, path):
    ref = TDF_Label()
    target = label
    if XCAFDoc_ShapeTool.IsReference_s(label):
        XCAFDoc_ShapeTool.GetReferredShape_s(label, ref)
        target = ref
        loc = loc.Multiplied(XCAFDoc_ShapeTool.GetLocation_s(label))
    here = path + [name_of(label) or name_of(target)]
    if XCAFDoc_ShapeTool.IsAssembly_s(target):
        seq = TDF_LabelSequence()
        XCAFDoc_ShapeTool.GetComponents_s(target, seq, False)
        for i in range(1, seq.Length() + 1):
            walk(seq.Value(i), loc, here)
    else:
        shape = XCAFDoc_ShapeTool.GetShape_s(target).Moved(loc)
        b = Bnd_Box()
        BRepBndLib.Add_s(shape, b, True)
        rows.append(
            {
                "path": here,
                "part": name_of(target),
                "entry": entry_of(target),
                "matrix": mat(loc),
                "box": [] if b.IsVoid() else list(b.Get()),
            }
        )


free = TDF_LabelSequence()
tool.GetFreeShapes(free)
for i in range(1, free.Length() + 1):
    walk(free.Value(i), TopLoc_Location(), [])
json.dump(rows, open(out / "tree.json", "w"))
print(len(rows), "instances", time.time() - t)
