"""Side-by-side crops with labels, from frames of the experiments bucket.

python benchmarks/optimize/sheet.py out.jpg <frame> <x,y,w,h | full> <zoom> <columns> scene/variant[=label] ...
"""

import pathlib
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = "hf://buckets/Wauplin/blender-projects/_bench/optimize/frames"
FONT = pathlib.Path(__file__).resolve().parents[2] / "src/hf_blender/film/fonts/Inter.ttf"


def frame(scene, variant, n):
    path = pathlib.Path(f"/tmp/opt_cache/frames/{scene}/{variant}/{n:04d}.png")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["hf", "buckets", "cp", f"{ROOT}/{scene}/{variant}/{n:04d}.png", str(path)], check=True, capture_output=True)
    im = Image.open(path).convert("RGB")
    size = (3840, 2160) if scene.endswith("_4k") else (1920, 1080)
    return im if im.size == size else im.resize(size, Image.LANCZOS)


def main():
    out, n, box, zoom, cols, *items = sys.argv[1:]
    cells = []
    for it in items:
        path, _, label = it.partition("=")
        scene, variant = path.split("/")
        im = frame(scene, variant, int(n))
        if box != "full":
            x, y, w, h = map(int, box.split(","))
            im = im.crop((x, y, x + w, y + h))
        im = im.resize((round(im.width * float(zoom)), round(im.height * float(zoom))), Image.NEAREST if float(zoom) >= 2 else Image.LANCZOS)
        d = ImageDraw.Draw(im)
        font = ImageFont.truetype(str(FONT), max(15, im.width // 26))
        text = label or variant
        b = d.textbbox((8, 6), text, font=font)
        d.rectangle((0, 0, b[2] + 8, b[3] + 6), fill=(0, 0, 0))
        d.text((8, 6), text, font=font, fill="white")
        cells.append(im)
    w, h, cols = cells[0].width, cells[0].height, int(cols)
    sheet = Image.new("RGB", (cols * w + 4 * (cols - 1), -(-len(cells) // cols) * (h + 4) - 4), "white")
    for i, c in enumerate(cells):
        sheet.paste(c, ((i % cols) * (w + 4), (i // cols) * (h + 4)))
    sheet.save(out, quality=86)


main()
