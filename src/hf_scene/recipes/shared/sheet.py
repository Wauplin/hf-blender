"""One picture to choose among the takes of an asset: numbered, each from the front and from the back, all at the same scale."""

from pathlib import Path

ACROSS, MOST = 4, 12  # takes in a row, and in all: the last ones
BAR = 34  # pixels of the line with the number


def write(folder: Path) -> None:
    """`folder`/2/front-back.jpg and the others -> takes.jpg, next to the folder of the takes. Nothing for a single take, nor for
    recipes that do not draw them."""
    found = sorted((int(path.parent.name), path) for path in folder.glob("*/front-back.jpg") if path.parent.name.isdigit())[-MOST:]
    if len(found) < 2:
        return
    from PIL import Image, ImageDraw, ImageFont

    views = [Image.open(path) for _, path in found]
    wide, high = max(view.width for view in views), max(view.height for view in views) + BAR
    rows = -(-len(found) // ACROSS)
    sheet = Image.new("RGB", (wide * min(ACROSS, len(found)), high * rows), (30, 30, 30))
    draw, font = ImageDraw.Draw(sheet), ImageFont.load_default(24)
    for i, ((number, _), view) in enumerate(zip(found, views)):
        x, y = wide * (i % ACROSS), high * (i // ACROSS)
        draw.text((x + 10, y + BAR / 2), f"take-{number}", "white", font, anchor="lm")
        sheet.paste(view, (x, y + BAR))
        draw.line((x, y, x, y + high), (30, 30, 30), 2)
    sheet.save(folder.parent / "takes.jpg", quality=88)
