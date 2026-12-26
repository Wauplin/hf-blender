"""The last step of finished pictures, in the CPU job: the file that was asked, a preview for the web, a contact sheet, and
images.json, which says how each one was made."""

import json
import shutil
import struct
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import sheet
from .finish import FinishContext, dark

PREVIEW = 1280  # longest side, for a page
SHEET = 640  # longest side of a picture on the contact sheet
QUALITY = {"jpg": 95, "webp": 92}
OPAQUE = 250  # of 255: a cut-out whose corners are above that has kept its background
EMPTY = 6  # of 255: a shadow that nobody sees is no shadow, and an editor can trim the picture
CUT = 14  # of 255: a shadow that one sees end at the border


def scene_only(context: FinishContext) -> dict:
    """For a scene that was only opened: what Blender said is kept in shot.json."""
    return {"scenes": {shot: context.info(shot) for shot in context.shots}}


def finish(context: FinishContext) -> dict:
    """`params`: pictures (images/pictures.py), format, draft, and text: a poster.toml as a dict."""
    asked = {picture["name"]: picture for picture in context.params["pictures"]}
    (context.out / "previews").mkdir(exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda shot: one(context, shot, asked[shot]), context.shots))
    if context.params["format"] == "exr":
        develop(context, rows)
    warnings = [text for row in rows for text in warnings_of(context, row)]
    sizes = len({row.get("size") for row in rows})  # one row for each variant or camera
    shown = [(row["name"], context.out / row["preview"]) for row in rows]
    records = {shot: record for shot in context.shots if (record := context.info(shot).get("made_of"))}
    if not sheet.of_pictures(rows, records, context.out, context.out / "contact.jpg"):
        contact_sheet(shown, context.out / "contact.jpg", sizes if 1 < sizes < 6 else None)
    warnings += dark({row["name"]: context.out / row["preview"] for row in rows})
    (context.out / "images.json").write_text(json.dumps({"run": context.job["run"], "images": rows}, indent=1))
    return {"images": rows, "contact": "contact.jpg", "warnings": warnings}


def one(context: FinishContext, shot: str, picture: dict) -> dict:
    [number] = context.frame_numbers(shot)
    master = context.frame(shot, number)
    kind, name = context.params["format"], picture["name"]
    asked = next(s for s in context.job["shots"] if s["name"] == shot)
    target = context.out / f"{name}.{kind}"
    preview = f"previews/{name}.webp"
    if kind == "exr":
        shutil.copyfile(master, target)
    else:
        if (asked["picture"] or {}).get("transparent"):
            master = without_dust(master, context.frames_folder / f"{name}-clean.png")
        make_file(master, target, context.params.get("text"), picture, context.run_folder / "source" / "text")
        make_preview(target, context.out / preview)
    info = context.info(shot)
    said = info["picture"]
    row = {
        **picture,
        "file": target.name,
        "preview": preview,
        "width": info["width"],
        "height": info["height"],
        "bytes": target.stat().st_size,
        "format": kind,
        "color_depth": 16 if kind == "exr" else asked["settings"].get("color_depth", 8) if kind == "png" else 8,
        "transparent": bool((asked["picture"] or {}).get("transparent")),
        "engine": info["engine"],
        "samples": info["samples"],
        "noise": said["noise"],
        "seed": said["seed"],
        "blender": info["blender"],
        "shot": asked["key"],
        "own": said["own"],
        "cutout": said.get("cutout"),
        "view": said["view"],
        "rescaled": said.get("rescaled"),
        "subject": context.params["subjects"][shot],
    }
    row["camera"] = info["camera"]
    return row | times(context, shot, number, context.project_folder / "shots" / asked["key"] / "image.json")


def times(context: FinishContext, shot: str, number: int, path: Path) -> dict:
    """Seconds, GPU...: of this run, or of the one that rendered the picture."""
    if not (timing := context.timings(shot).get(number)):
        try:
            return json.loads(path.read_text()) | {"reused": True}
        except (OSError, ValueError):
            return {"reused": True}
    place = context.place(shot)
    found = {key: timing[key] for key in ("seconds", "sampling_seconds", "vram_mb") if key in timing}
    found |= {"load": place["load"], "flavor": place["flavor"], "device": place["device"], "run": context.job["run"]}
    try:
        path.write_text(json.dumps(found))
    except OSError as error:  # the picture is there anyway
        context.log(f"cannot write {path}: {error}")
    return found | {"reused": False}


def warnings_of(context: FinishContext, row: dict) -> list[str]:
    if row.get("rescaled"):
        before, after = row["rescaled"]
        told = f"{row['name']}: the camera {row['camera']} is orthographic, and this shape of picture changed its scale from {before:g} to {after:g} across, to show the same in the middle"
        return [f"{told}. For a map or a plan, set ortho_scale in a .py, which is then left alone", *warnings_of(context, {**row, "rescaled": None})]
    if not row["transparent"] or row["format"] == "exr":
        return []
    corners = corner_opacity(context.out / row["preview"])
    if full := [name for name, value in corners.items() if value > OPAQUE]:
        return [
            f"{row['name']}: the background is still there in the {', '.join(full)}. What fills it is taken for the object: "
            "in Blender, give it Object Properties > Visibility > Shadow Catcher, or keep it out of the corners"
        ]
    if (row["cutout"] or {}).get("mode") == "shadow" and (sides := cut_sides(context.out / row["preview"])):
        return [
            f"{row['name']}: something, maybe the shadow, is cut by the {' and '.join(sides)} border: one sees it on a page. Look at it; move "
            "the camera back, raise the light, or use --transparent clean"
        ]
    return []


# ---- files


def make_file(master: Path, target: Path, text: dict | None, picture: dict, fonts: Path) -> None:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    dpi = picture.get("dpi")
    if text:
        from ..images.poster import draw

        image = draw(master, text, picture, fonts)
    elif target.suffix == ".png":
        target.write_bytes(with_dpi(master.read_bytes(), dpi))  # exactly what Blender wrote
        return
    else:
        image = Image.open(master)
        image = image if target.suffix == ".webp" and image.mode == "RGBA" else image.convert("RGB")
    options = {"dpi": (dpi, dpi)} if dpi else {}
    if target.suffix == ".jpg":
        options |= {"quality": QUALITY["jpg"], "subsampling": 0, "progressive": True}
    elif target.suffix == ".webp":
        options = {"quality": QUALITY["webp"], "method": 4}
    image.save(target, **options)


def without_dust(master: Path, target: Path) -> Path:
    """The background of a cut-out is really empty: the samples leave one or two percent of shadow far from the object."""
    import cv2
    import numpy as np

    pixels = cv2.imread(str(master), cv2.IMREAD_UNCHANGED)
    most = np.iinfo(pixels.dtype).max
    dust, alpha = EMPTY / 255 * most, pixels[:, :, 3].astype(np.float32)
    pixels[:, :, 3] = np.clip((alpha - dust) * (most / (most - dust)), 0, most).round().astype(pixels.dtype)
    cv2.imwrite(str(target), pixels, [cv2.IMWRITE_PNG_COMPRESSION, 4])
    return target


def with_dpi(png: bytes, dpi: int | None) -> bytes:
    """The same PNG, which says how large it prints."""
    if not dpi or not png.startswith(b"\x89PNG"):
        return png
    per_meter = round(dpi / 0.0254)
    data = struct.pack(">IIB", per_meter, per_meter, 1)
    chunk = struct.pack(">I", len(data)) + b"pHYs" + data + struct.pack(">I", zlib.crc32(b"pHYs" + data))
    parts, position = [png[:33], chunk], 33  # after the header
    while position < len(png):
        length, kind = struct.unpack(">I4s", png[position : position + 8])
        end = position + 12 + length
        if kind == b"IDAT":
            parts.append(png[position:])
            break
        if kind != b"pHYs":
            parts.append(png[position:end])
        position = end
    return b"".join(parts)


def make_preview(source: Path, target: Path) -> None:
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    with Image.open(source) as image:
        image = image.convert("RGBA" if "A" in image.mode else "RGB")
        image.thumbnail((PREVIEW, PREVIEW), Image.LANCZOS)
        image.save(target, quality=84, method=4)


def develop(context: FinishContext, rows: list[dict]) -> None:
    """An EXR holds light, not colours: Blender itself makes its preview, with the view settings of the scene."""
    todo = [
        {
            "source": str(context.out / row["file"]),
            "target": str(context.out / row["preview"]),
            "view": row["view"],
            "size": PREVIEW,
        }
        for row in rows
    ]
    script = Path(__file__).with_name("develop.py")
    command = ["blender", "-b", "--factory-startup", "-noaudio", "--python-exit-code", "3", "-P", str(script), "--"]
    done = subprocess.run([*command, json.dumps(todo)], capture_output=True, text=True, timeout=600)
    if done.returncode:
        raise RuntimeError(f"No preview of the EXR files: {(done.stdout + done.stderr)[-1500:]}")


def contact_sheet(pictures: list[tuple[str, Path]], target: Path, columns: int | None = None) -> None:
    """All of them, with their names. Transparent ones on a checkerboard. One alone: just that one."""
    from PIL import Image, ImageDraw, ImageFont

    if len(pictures) == 1:
        with Image.open(pictures[0][1]) as image:
            on_checks(image).save(target, quality=90)
        return
    small = []
    for name, path in pictures:
        with Image.open(path) as image:
            image.thumbnail((SHEET, SHEET), Image.LANCZOS)
            small.append((name, on_checks(image)))
    gap, line, font = 16, 34, ImageFont.load_default(20)
    columns = columns or min(len(small), 4 if len(small) > 6 else 3 if len(small) != 4 else 2)
    rows = [small[start : start + columns] for start in range(0, len(small), columns)]
    widths = [max((row[c][1].width for row in rows if c < len(row)), default=0) for c in range(columns)]
    heights = [max(image.height for _, image in row) for row in rows]
    sheet = Image.new(
        "RGB", (sum(widths) + gap * (columns + 1), sum(h + line for h in heights) + gap * (len(rows) + 1)), "#1c1c1e"
    )
    pen, y = ImageDraw.Draw(sheet), gap
    for row, height in zip(rows, heights):
        x = gap
        for (name, image), width in zip(row, widths):
            sheet.paste(image, (x + (width - image.width) // 2, y + (height - image.height) // 2))
            pen.text((x + width / 2, y + height + 5), name, font=font, fill="#e8e8ea", anchor="ma")
            x += width + gap
        y += height + line + gap
    sheet.save(target, quality=90)


def on_checks(image):
    """A picture without holes."""
    from PIL import Image

    if image.mode != "RGBA":
        return image.convert("RGB")
    tile = Image.new("RGB", (32, 32), "#ffffff")
    for corner in ((0, 0), (16, 16)):
        tile.paste("#d9d9dc", (*corner, corner[0] + 16, corner[1] + 16))
    board = Image.new("RGB", image.size)
    for x in range(0, image.width, 32):
        for y in range(0, image.height, 32):
            board.paste(tile, (x, y))
    board.paste(image, mask=image.getchannel("A"))
    return board


def cut_sides(path: Path) -> list[str]:
    """The borders of a cut-out where something goes on beyond the picture."""
    from PIL import Image

    with Image.open(path) as image:
        alpha, (width, height) = image.convert("RGBA").getchannel("A"), image.size
        sides = {
            "top": (0, 0, width, 1),
            "bottom": (0, height - 1, width, height),
            "left": (0, 0, 1, height),
            "right": (width - 1, 0, width, height),
        }
        return [name for name, box in sides.items() if alpha.crop(box).getextrema()[1] > CUT]


def corner_opacity(path: Path) -> dict[str, float]:
    from PIL import Image, ImageStat

    with Image.open(path) as image:
        if image.mode != "RGBA":
            return {"whole picture": 255.0}
        alpha, (width, height) = image.getchannel("A"), image.size
        side = max(2, min(width, height) // 40)
        boxes = {
            "top left": (0, 0),
            "top right": (width - side, 0),
            "bottom left": (0, height - side),
            "bottom right": (width - side, height - side),
        }
        return {name: ImageStat.Stat(alpha.crop((x, y, x + side, y + side))).mean[0] for name, (x, y) in boxes.items()}
