"""Draws the label masks and the citrus slice: original artwork, made with numpy and Pillow. Writes assets/*.png.

    uv run --with numpy --with pillow --with scipy python tools/make_textures.py

Label masks (one per flavour, only the small words differ): red = cream ink, green = accent ink, blue = bare metal.
Slice: red = height of the pulp, green = tone (dark between the juice sacs), blue = rind and pith (0 pulp, .5 pith, 1 peel).
"""

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent.parent
FONTS = HERE.parents[2] / "src/hf_blender/film/fonts"
ANTON, MONO = FONTS / "Anton.ttf", FONTS / "JetBrainsMono.ttf"
W, H = 6144, 4320  # the wall of the can, unrolled: 2.51 x 1.77 units
UNIT = W / (2 * math.pi * 0.40)
FLAVOURS = {"yuzu": "YUZU", "lime": "LIME", "mandarin": "MANDARIN", "pomelo": "POMELO"}


def font(path, size):
    return ImageFont.truetype(str(path), size)


def wheel(size, slices=9, gap=0.05, rim=0.09):
    """The mark of the brand, a slice of citrus that stands for the O: ring, then rounded wedges."""
    s = size * 2
    image = Image.new("L", (s, s), 0)
    draw = ImageDraw.Draw(image)
    c, r = s / 2, s / 2 - 2
    draw.ellipse([c - r, c - r, c + r, c + r], fill=255)
    inner = r * (1 - rim)
    draw.ellipse([c - inner, c - inner, c + inner, c + inner], fill=0)
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    dx, dy = (xx - c) / r, (yy - c) / r
    radius, angle = np.hypot(dx, dy), np.arctan2(dy, dx)
    step = 2 * math.pi / slices
    local = np.abs((angle % step) - step / 2)
    away = np.minimum(radius * np.sin(np.clip(step / 2 - local, 0, math.pi / 2)), (1 - rim * 1.9) - radius)
    wedge = np.clip((away - gap / 2) * r / 1.5 + 0.5, 0, 1) * (radius > 0.13)
    image = Image.fromarray(np.maximum(np.asarray(image), (wedge * 255).astype(np.uint8)))
    return image.resize((size, size), Image.LANCZOS)


def wordmark(height):
    """SOLZU with the wheel as its O, cap height `height`, lying down (it is turned on the can)."""
    face = font(ANTON, 1000)
    top, bottom = face.getbbox("S")[1], face.getbbox("S")[3]
    face = font(ANTON, round(1000 * height / (bottom - top)))
    gap = round(height * 0.045)
    parts = []
    for letter in "SOLZU":
        if letter == "O":
            parts.append(wheel(height))
            continue
        box = face.getbbox(letter)
        glyph = Image.new("L", (box[2] - box[0], height), 0)
        ImageDraw.Draw(glyph).text((-box[0], -face.getbbox("Z")[1]), letter, font=face, fill=255)
        parts.append(glyph)
    out = Image.new("L", (sum(p.width for p in parts) + gap * 4, height), 0)
    x = 0
    for part in parts:
        out.paste(part, (x, 0))
        x += part.width + gap
    return out


def tracked(text, size, spacing, path=MONO, weight=700):
    face = font(path, size)
    if path == MONO:
        face.set_variation_by_axes([weight])
    widths = [face.getlength(c) + spacing for c in text]
    out = Image.new("L", (round(sum(widths)), round(size * 1.3)), 0)
    draw, x = ImageDraw.Draw(out), 0
    for char, width in zip(text, widths):
        draw.text((x, 0), char, font=face, fill=255)
        x += width
    return out


def stamp(layer, image, cx, cy):
    """Centred, wrapping around the can."""
    for shift in (-W, 0, W):
        x, y = round(cx + shift - image.width / 2), round(cy - image.height / 2)
        patch = Image.new("L", layer.size, 0)
        patch.paste(image, (x, y))
        layer = ImageChops.lighter(layer, patch)
    return layer


def label(name):
    cream, accent, metal = (Image.new("L", (W, H), 0) for _ in range(3))
    word = wordmark(round(0.50 * UNIT))
    word = word.resize((round(1.36 * UNIT), round(1.36 * UNIT * word.height / word.width)), Image.LANCZOS)
    big = wheel(round(0.70 * UNIT), slices=10, gap=0.07, rim=0.07)
    for turn in (0.5, 0.0):  # the word faces the camera on both sides, a big metallic slice between them
        cream = stamp(cream, word.rotate(90, expand=True), W * turn, H * 0.475)
        metal = stamp(metal, big, W * (turn + 0.25), H * 0.50)
        flavour = tracked(name, 190, 26, ANTON)
        accent = stamp(accent, flavour, W * turn - 0.0 * UNIT, H * 0.905)
        cream = stamp(cream, tracked("SPARKLING", 74, 34), W * turn, H * 0.862)
        accent = stamp(accent, tracked("330 ML", 60, 14), W * (turn + 0.25), H * 0.885)
        cream = stamp(cream, tracked("NO SUGAR ADDED / SERVE LOUD AND ICE COLD", 44, 9), W * (turn + 0.25), H * 0.915)
    draw = ImageDraw.Draw(metal)
    for y, thick in ((0.045, 26), (0.058, 9), (0.955, 26), (0.942, 9)):
        draw.rectangle([0, H * y - thick / 2, W, H * y + thick / 2], fill=255)
    metal = ImageChops.subtract(metal, ImageChops.lighter(cream, accent))
    return Image.merge("RGB", (cream, accent, metal))


def citrus(size=2048, slices=10, seed=4):
    """Juice sacs are cells of a Voronoi diagram, stretched along the radius of each segment."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    x, y = (xx - size / 2) / (size / 2), (yy - size / 2) / (size / 2)
    r, a = np.hypot(x, y), np.arctan2(y, x) + math.pi
    edges = (np.arange(slices) + rng.uniform(-0.09, 0.09, slices)) * 2 * math.pi / slices
    index = (np.searchsorted(edges, a.ravel()) - 1).reshape(a.shape) % slices
    begin = edges[index]
    following = np.append(edges[1:], edges[0] + 2 * math.pi)[index]
    local = (a - begin) % (2 * math.pi)
    width = following - begin
    side = np.minimum(local, width - local)
    wall = r * np.sin(np.clip(side, 0, math.pi / 2))
    pulp_end = 0.845 + 0.012 * np.sin(a * 7 + 1)
    # Rounded corners: a smooth minimum of the distances to the walls and to the pith.
    d1, d2 = wall - 0.013, pulp_end - r
    k = 0.05
    h = np.clip(0.5 + 0.5 * (d2 - d1) / k, 0, 1)
    inside = d2 * (1 - h) + d1 * h - k * h * (1 - h)
    inside = np.minimum(inside, r - 0.075)
    count = 3800
    pr, pa = np.sqrt(rng.uniform(0.004, 0.76, count)), rng.uniform(0, 2 * math.pi, count)
    # Sacs are long towards the centre: measure in (log-ish radius, angle) space.
    pts = np.stack([pr * 4.2, np.cos(pa) * pr**0.6 * 21, np.sin(pa) * pr**0.6 * 21], 1)
    grid = np.stack([r * 4.2, np.cos(a) * r**0.6 * 21, np.sin(a) * r**0.6 * 21], -1).reshape(-1, 3)
    near, who = cKDTree(pts).query(grid, k=2, workers=4)
    ridge = ((near[:, 1] - near[:, 0]) / (near[:, 1] + near[:, 0] + 1e-6)).reshape(r.shape)
    tone = rng.uniform(0, 1, count)[who[:, 0]].reshape(r.shape)
    sac = np.clip(ridge * 3.2, 0, 1) ** 0.6
    pulp = np.clip(inside / 0.018, 0, 1)
    dome = np.clip(inside / 0.10, 0, 1) ** 0.5
    height = pulp * (0.45 + 0.35 * dome + 0.20 * sac)
    peel = np.clip((r - 0.93) / 0.012, 0, 1)
    height = np.maximum(height, (1 - pulp) * 0.42)
    shade = pulp * (0.30 + 0.45 * sac + 0.25 * tone) + (1 - pulp)
    zone = (1 - pulp) * (0.5 + 0.5 * peel)
    return Image.fromarray((np.stack([height, shade, zone], -1) * 255).clip(0, 255).astype(np.uint8))


if __name__ == "__main__":
    out = HERE / "assets"
    out.mkdir(exist_ok=True)
    for key, name in FLAVOURS.items():
        label(name).quantize(64).save(out / f"label-{key}.png", optimize=True)
    citrus().save(out / "slice.png", optimize=True)
