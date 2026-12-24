"""The two versions of the ad side by side: whole frames, and details at the size of the video.

uv run --no-project --with pillow python tools/compare.py EEVEE.mp4 CYCLES.mp4 OUT_FOLDER "EEVEE  $0.12" "CYCLES  $3.40"
"""

import io
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parents[4] / "src/hf_blender/film/fonts"
PAPER, INK, MUTED = "#FFF6E4", "#10222E", "#5B6B74"
MOMENTS = (0.7, 2.1, 3.9, 6.2, 10.4, 13.2)
DETAILS = ((0.9, (130, 1020)), (2.1, (330, 560)), (3.9, (220, 760)), (6.2, (290, 60)), (10.4, (200, 820)))  # second, corner


def frame(video, second):
    command = ["ffmpeg", "-v", "error", "-ss", str(second), "-i", video, "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"]
    return Image.open(io.BytesIO(subprocess.run(command, check=True, capture_output=True).stdout)).convert("RGB")


def sheet(rows, labels, out, gap=16, head=92):
    wide, high = rows[0][0].size
    count = len(rows[0])
    image = Image.new("RGB", (count * (wide + gap) + gap, len(rows) * (high + head) + gap), PAPER)
    draw = ImageDraw.Draw(image)
    big, small = ImageFont.truetype(FONTS / "Anton.ttf", 52), ImageFont.truetype(FONTS / "SpaceGrotesk.ttf", 30)
    for r, (row, label) in enumerate(zip(rows, labels)):
        top = r * (high + head)
        name, _, rest = label.partition("  ")
        draw.text((gap, top + head / 2), name, INK, big, anchor="lm")
        draw.text((gap + draw.textlength(name, big) + 24, top + head / 2 + 5), rest, MUTED, small, anchor="lm")
        for c, tile in enumerate(row):
            image.paste(tile, (gap + c * (wide + gap), top + head))
    image.save(out, quality=90)


if __name__ == "__main__":
    *videos, out, first, second = sys.argv[1:]
    whole = [[frame(v, t).resize((432, 768), Image.LANCZOS) for t in MOMENTS] for v in videos]
    close = [[frame(v, t).crop((x, y, x + 520, y + 640)) for t, (x, y) in DETAILS] for v in videos]
    sheet(whole, (first, second), Path(out) / "compare.jpg")
    sheet(close, (first, second), Path(out) / "compare-details.jpg")
