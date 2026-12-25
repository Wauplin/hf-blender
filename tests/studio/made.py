"""The assets and songs of the sample data: small copies of real results of our recipes, made on 25 Dec 2026.

    uv run --no-project --managed-python --with pillow,numpy,soundfile,meshoptimizer python tests/studio/made.py DIR   # writes made/ and made.json

DIR holds `<asset>.preview.jpg`, `.input.png`, `.result.json`, `.motion.jpg`, `.motion.json`, `boy.model.glb` and `toaster.*` of a song.
Measured: faces, sizes, seconds of GPU, words, beats, moves. Invented: prices, times of day, which take was chosen, and the song
`march`, a few notes written here.
"""

import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).parent
FILES, RECORDS = HERE / "made", HERE / "made.json"
ASSETS = ("boy", "boy-1", "boy-3", "fox", "train", "robot")
MARCH = {1: 118, 2: 112}  # take: beats per minute


def main(source: Path):
    FILES.mkdir(exist_ok=True)
    records = {}
    for name in ASSETS:
        small(source / f"{name}.preview.jpg", f"{name}-sides", 960, 72)
        small(source / f"{name}.input.png", f"{name}-input", 512, 72)
        small(source / f"{name}.motion.jpg", f"{name}-motion", 1512, 60)
        for kind in ("result", "motion"):
            if (path := source / f"{name}.{kind}.json").exists():
                records[f"{name}.{kind}"] = json.loads(path.read_text())
    (FILES / "boy.glb").write_bytes(light(source / "boy.model.glb"))
    records["toaster.result"] = json.loads((source / "toaster.result.json").read_text())
    for take in (1, 2):
        sound(source / f"toaster.take-{take}.song.flac", f"toaster-{take}")
        for kind in ("beats", "captions"):
            records[f"toaster.{take}.{kind}"] = short(json.loads((source / f"toaster.take-{take}.{kind}.json").read_text()))
        records[f"march.{take}.beats"] = march(take)
    RECORDS.write_text(json.dumps(records, separators=(",", ":"), ensure_ascii=False) + "\n")
    print(sum(path.stat().st_size for path in FILES.iterdir()) // 1000, "KB")


def short(record: dict) -> dict:
    return {key: value for key, value in record.items() if key not in ("groups", "beat_s", "downbeat_times")}


def small(path: Path, name: str, width: int, quality: int):
    from PIL import Image

    if path.exists():
        image = Image.open(path)
        image = image if image.mode == "RGBA" else image.convert("RGB")
        image.resize((width, round(image.height * width / image.width)), Image.LANCZOS).save(FILES / f"{name}.webp", quality=quality, method=6)


def sound(path: Path, name: str):
    import soundfile

    audio, rate = soundfile.read(path)
    keep(audio.mean(1), rate, name)


def keep(audio, rate: int, name: str):
    import numpy as np
    import soundfile

    audio = audio[: len(audio) // 2 * 2].reshape(-1, 2).mean(1) if rate == 48000 else audio
    audio = np.asarray(audio, "float32")
    with soundfile.SoundFile(FILES / f"{name}.ogg", "w", 24000, 1, format="OGG", subtype="VORBIS", compression_level=0.9) as file:
        for start in range(0, len(audio), 24000):  # the encoder of libsndfile crashes on a long block
            file.write(audio[start : start + 24000])


def march(take: int) -> dict:
    """Drums and a tune of eight bars, with an intro and an end. Returns its beats.json."""
    import numpy as np

    beat, rate = 60 / MARCH[take], 24000
    beats, rng = 48, np.random.default_rng(take)
    audio = np.zeros(int((beats * beat + 0.5) * rate))

    def add(at, wave):
        start = int(at * rate)
        audio[start : start + len(wave)] += wave[: len(audio) - start]

    t = np.arange(int(0.3 * rate)) / rate
    kick, snare = np.sin(2 * np.pi * (50 + 60 * np.exp(-t * 30)) * t) * np.exp(-t * 14), rng.normal(size=len(t)) * np.exp(-t * 30) * 0.25
    tune = [67, 72, 72, 74, 76, 72, 76, 79, 77, 74, 71, 74, 72, 67, 64, 60]
    for i in range(beats):
        add(i * beat, kick if i % 2 == 0 else snare)
        if 8 <= i < 40:
            pitch, note = 440 * 2 ** ((tune[(i * (1 if take == 1 else 3)) % 16] - 69) / 12), np.arange(int(beat * 0.9 * rate)) / rate
            add(i * beat, sum(np.sin(2 * np.pi * pitch * k * note) / k**2 for k in (1, 2, 3)) * np.exp(-note * 4) * 0.4)
    keep(audio / np.abs(audio).max() * 0.7, rate, f"march-{take}")
    sections = [{"name": name, "start": round(at * beat, 3), "start_beat": at} for name, at in (("intro", 0), ("march", 8), ("end", 40))]
    return {"bpm": MARCH[take], "duration": round(len(audio) / rate, 3), "beats": [round(i * beat, 3) for i in range(beats)], "downbeats": list(range(0, beats, 4)), "sections": sections}  # fmt: skip


def light(path: Path, faces: int = 7000, side: int = 512) -> bytes:
    """The same GLB with few faces and one small texture: what the viewer needs to be tried."""
    import io

    import meshoptimizer
    import numpy as np
    from PIL import Image

    data = path.read_bytes()
    size = struct.unpack("<I", data[12:16])[0]
    gltf, body = json.loads(data[20 : 20 + size]), data[28 + size :]

    def view(index):
        one = gltf["bufferViews"][index]
        return body[one.get("byteOffset", 0) :][: one["byteLength"]]

    def read(index):
        one = gltf["accessors"][index]
        columns = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[one["type"]]
        return np.frombuffer(view(one["bufferView"]), {5126: "<f4", 5125: "<u4"}[one["componentType"]], one["count"] * columns).reshape(-1, columns)

    part = gltf["meshes"][0]["primitives"][0]
    points, normals, uv = (read(part["attributes"][name]) for name in ("POSITION", "NORMAL", "TEXCOORD_0"))
    index, found = read(part["indices"]).ravel(), None
    found = np.zeros(len(index), "uint32")
    count = meshoptimizer.simplify(found, index, points.astype("float32"), target_index_count=faces * 3, target_error=0.05)
    used, index = np.unique(found[:count], return_inverse=True)
    colours = io.BytesIO()
    look = gltf["materials"][0]["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    image = Image.open(io.BytesIO(view(gltf["images"][gltf["textures"][look]["source"]]["bufferView"])))
    image.resize((side, side), Image.LANCZOS).save(colours, "JPEG", quality=80)
    normals = np.pad(np.round(normals[used] * 127), ((0, 0), (0, 1))).astype("i1")
    texture = np.round(np.clip(uv[used], 0, 1) * 65535).astype("<u2")
    parts = [points[used].astype("<f4").tobytes(), normals.tobytes(), texture.tobytes(), index.astype("<u2").tobytes(), colours.getvalue()]
    parts = [one + b"\0" * (-len(one) % 4) for one in parts]
    starts = np.cumsum([0, *map(len, parts)]).tolist()
    corners = {"min": points[used].min(0).tolist(), "max": points[used].max(0).tolist()}
    kinds = [{"componentType": 5126, "type": "VEC3", **corners}, {"componentType": 5120, "type": "VEC3", "normalized": True}, {"componentType": 5123, "type": "VEC2", "normalized": True}, {"componentType": 5123, "type": "SCALAR"}]  # fmt: skip
    gltf = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "buffers": [{"byteLength": starts[-1]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2}, "indices": 3, "material": 0}]}],
        "accessors": [{"bufferView": i, "count": len(index) if i == 3 else len(used), **kind} for i, kind in enumerate(kinds)],
        "bufferViews": [{"buffer": 0, "byteOffset": start, "byteLength": len(one), **({"byteStride": 4} if i == 1 else {})} for i, (start, one) in enumerate(zip(starts, parts))],
        "images": [{"bufferView": 4, "mimeType": "image/jpeg"}], "textures": [{"source": 0}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "metallicFactor": 0}}],
    }  # fmt: skip
    text = json.dumps(gltf, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    print(f"boy.glb: {count // 3} faces")
    return struct.pack("<4sII", b"glTF", 2, 28 + len(text) + starts[-1]) + struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", starts[-1], b"BIN\0") + b"".join(parts)  # fmt: skip


if __name__ == "__main__":
    main(Path(sys.argv[1]))
