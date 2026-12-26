"""The pages as sheets: sheet.py PICTURES OUT FONT"""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

src, out, font_file = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]


def font(size, weight):
    f = ImageFont.truetype(font_file, size)
    f.set_variation_by_axes([min(32, max(14, size)), weight])
    return f


def picture(name, size):
    im = Image.open(src / f"idler-{name}-clean-1200x1200.png").convert("RGBA").resize((size, size), Image.LANCZOS)
    page = Image.new("RGBA", im.size, "white")
    page.alpha_composite(im)
    return page.convert("RGB")


S = 620
sheet = Image.new("RGB", (4 * S + 40, 2 * S + 40), "white")
d = ImageDraw.Draw(sheet)
count = {1: "", 2: "", 3: "", 4: "", 5: "", 6: "", 7: ""}
for i, name in enumerate(["page-1", "page-2", "page-3", "page-4", "page-5", "page-6", "page-7", "together"]):
    x, y = 20 + (i % 4) * S, 20 + (i // 4) * S
    sheet.paste(picture(name, S - 50), (x + 25, y + 30))
    if name != "together":
        d.text((x + 16, y + 6), str(i + 1), "#1d2329", font(64, 700))
    d.rectangle((x, y, x + S, y + S), outline="#d5d8db", width=2)
sheet.save(out / "idler-manual-without-words.png")
picture("apart", 1200).save(out / "idler-apart.png")
two = Image.new("RGB", (2000, 1130), "white")
d = ImageDraw.Draw(two)
for i, (name, title, text) in enumerate(
    (
        ("before", "2.4r1", "the screw is 5.0 mm above the middle of the pulley"),
        ("after", "2.4r2", "the screw is in line with it: 0.0 mm"),
    )
):
    two.paste(picture(name, 960), (20 + i * 1000, 10))
    d.text((40 + i * 1000, 950), title, "#1d2329", font(54, 700))
    d.text((40 + i * 1000, 1024), text, "#3a444d", font(36, 500))
two.save(out / "idler-what-changed.png")
