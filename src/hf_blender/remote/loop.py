"""The finish step of `hf blender render --finish loop`: a clip that plays in a circle, and a check of its seam."""

from pathlib import Path

from .finish import FinishContext, video

WEBP_BYTES = 3_000_000  # GitHub refuses images above about 5 MB
SEAM_RATIO = 1.3


def loop(context: FinishContext) -> dict:
    """What `video` makes, plus preview.webp that repeats forever. The step from the last frame to the first has to look
    like any other step: `result["seam"]` compares them, and the delivery check complains when it stands out."""
    result = video(context)
    paths = [path for shot in context.shots for path in context.frames(shot)]
    fps = context.info(context.shots[0])["fps"]
    result["seam"] = seam(paths)
    if not result["seam"]["ok"]:
        result["check"]["ok"] = False
        result["check"]["problems"].append(
            f"the loop jumps: {result['seam']['ratio']} times the change of its neighbours between the last frame and the first"
        )
    result["preview_webp"] = "preview.webp"
    result["webp"] = webp(paths, context.out / "preview.webp", fps)
    return result


def seam(paths: list[Path]) -> dict:
    """Mean change of a pixel (0-255) from the last frame to the first, against the largest of the four steps around it.

    The same frame twice is a fault as well: a loop of N frames ends one frame before it repeats."""
    import numpy
    from PIL import Image

    around = paths[-3:] + paths[:3]
    images = []
    for path in around:
        with Image.open(path) as image:
            images.append(numpy.asarray(image.convert("RGB").resize((480, 480 * image.height // image.width)), float))
    steps = [float(abs(a - b).mean()) for a, b in zip(images, images[1:])]
    here, others = steps[len(paths[-3:]) - 1], steps[: len(paths[-3:]) - 1] + steps[len(paths[-3:]) :]
    usual = max(others, default=0.0)  # not the mean: a light that starts to change is no jump
    ratio = here / usual if usual else (1.0 if here == 0 else 99.0)
    return {
        "step": round(here, 3),
        "neighbours": round(usual, 3),
        "ratio": round(ratio, 2),
        "ok": ratio < SEAM_RATIO and not (here == 0 and usual > 0),
    }


def webp(paths: list[Path], target: Path, fps: float, width: int = 640, limit: int = WEBP_BYTES) -> dict:
    """An animated WebP below `limit` bytes. Lowers the quality first, then the size."""
    from PIL import Image

    # every second frame, unless that would break the rhythm at the seam
    step = next((s for s in (2, 3) if fps / s >= 12 and len(paths) % s == 0), 1)
    images = []
    for path in paths[::step]:
        with Image.open(path) as image:
            images.append(image.convert("RGB"))
    for size, quality in (
        (width, 82),
        (width, 70),
        (width, 55),
        (width * 3 // 4, 65),
        (width * 3 // 4, 45),
        (width // 2, 40),
    ):
        small = [i.resize((size, round(size * i.height / i.width / 2) * 2), Image.LANCZOS) for i in images]
        duration = [round((n + 1) * 1000 * step / fps) - round(n * 1000 * step / fps) for n in range(len(small))]
        small[0].save(
            target, save_all=True, append_images=small[1:], duration=duration, loop=0, quality=quality, method=4
        )
        if target.stat().st_size <= limit:
            break
    return {
        "width": size,
        "quality": quality,
        "fps": round(fps / step, 2),
        "size_mb": round(target.stat().st_size / 1e6, 2),
    }
