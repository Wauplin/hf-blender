"""Contact sheets: `python3 sheet.py <pictures folder> <out.jpg> <size> <frame> <scene,...> <look,...>`, one row per scene, the final last."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def sheet(folder, out, size, frame, scenes, looks, width=480):
    font = ImageFont.load_default(18)
    height = width * 9 // 16
    page = Image.new("RGB", (width * len(looks), (height + 24) * len(scenes)), "#111")
    draw = ImageDraw.Draw(page)
    for y, scene in enumerate(scenes):
        for x, look in enumerate(looks):
            at = (x * width, y * (height + 24))
            draw.text((at[0] + 6, at[1] + 2), f"{scene} · {look}", fill="white", font=font)
            path = Path(folder) / f"{scene}-{look}-{size}-{int(frame):03d}.png"
            if path.exists():
                page.paste(Image.open(path).convert("RGB").resize((width, height), Image.LANCZOS), (at[0], at[1] + 24))
    page.save(out, quality=88)


if __name__ == "__main__":
    a = sys.argv
    sheet(a[1], a[2], a[3], a[4], a[5].split(","), a[6].split(","))
