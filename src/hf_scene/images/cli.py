"""`hf scene image`: a thin layer over render_images()."""

import argparse
import re

from .. import made_of
from ..planner import duration
from ..spec import Settings, UserError, parse_params
from .make import MAX_USD, Result, render_images
from .pictures import CUT_OUTS, FORMATS
from .plan import enough
from .sizes import NAMES

EXAMPLES = """examples:
  hf scene image robot.blend --draft                         small, same light: how it looks, and the price of the finished one
  hf scene image robot.blend                                 out/images/robot.png
  hf scene image robot.blend --camera all                    one picture for each camera
  hf scene image can.py --vary flavour=lemon,lime            two variants, of ctx.params["flavour"]
  hf scene image can.py --size 16:9,square,story,a3          the formats of a campaign
  hf scene image can.py --transparent                        a cut-out, with its shadow (--transparent clean: without)
  hf scene image can.py --size a3 --text poster.toml         a poster
  hf scene image can.py --format exr                         for retouching (or --color-depth 16)"""


def add_image_command(command) -> None:
    """`command(name, function, help)` adds a subcommand, see cli.build_parser."""
    sub = command("image", cmd_image, "Finished pictures: one or many, any size, cut-outs, posters")
    sub.formatter_class = argparse.RawDescriptionHelpFormatter
    sub.epilog = EXAMPLES
    sub.add_argument("scenes", nargs="*", metavar="SCENE", help=".blend, or .py with build(ctx)")
    sub.add_argument(
        "--draft", action="store_true", help="small and quick, with the real light: then the price of the finished ones"
    )
    what = sub.add_argument_group("which pictures (several values: all combinations)")
    what.add_argument("--camera", help="names of cameras, like Front,Side, or all")
    what.add_argument("--at", help="frames, like 1,60 (default: the frame at which the .blend was saved; 1 for a .py)")
    what.add_argument(
        "--vary",
        action="append",
        default=[],
        metavar="NAME=A,B",
        help="variants: values of ctx.params[NAME]. Can be repeated",
    )
    what.add_argument("--size", help=f"{NAMES}; 3:2; 1200x630 (default: the size of the .blend, 4k for a .py)")
    what.add_argument(
        "--params", default="{}", help="JSON object, available as ctx.params: the same for all, and not in the names"
    )
    look = sub.add_argument_group("look (default: what the .blend says; Cycles with 256 samples for a .py)")
    look.add_argument(
        "--transparent",
        nargs="?",
        const=CUT_OUTS[0],
        metavar="clean",
        help="no background: the object and its shadow (clean: without its shadow)",
    )
    look.add_argument(
        "--text",
        metavar="WORDS|FILE.toml",
        help='"Title|A line under it", or a poster.toml with [[text]] like in film.toml',
    )
    look.add_argument("--engine", choices=Settings.ENGINES)
    look.add_argument("--samples", type=int, help="samples per pixel: 2048 or more for light through glass")
    look.add_argument("--noise", type=float, help="Cycles noise threshold, 0 = always all samples")
    look.add_argument("--denoiser", choices=Settings.DENOISERS)
    files = sub.add_argument_group("files")
    files.add_argument("--format", choices=FORMATS, default="png", help="default png")
    files.add_argument("--color-depth", type=int, choices=(8, 16), help="16: a PNG for retouching")
    files.add_argument("--out", help="local folder (default: out/images next to the scene)")
    files.add_argument(
        "--assets", nargs="+", default=[], help="files or folders that the scene needs, remembered (none: forget them)"
    )
    files.add_argument("--blend", help="with a .py: open this .blend first, then run build(ctx) on it")
    files.add_argument("--scene", help="scene name in the .blend")
    files.add_argument("--frames", help="range of an animated .py, when it has one: the --frames of its video")
    files.add_argument("--project", help="folder in your bucket (default: the film it lies in, else the name of the scene)")
    run = sub.add_argument_group("money and machines (default: chosen for the price and the wait)")
    run.add_argument("--max-usd", type=float, default=MAX_USD, help=f"never pay more (default {MAX_USD:g})")
    run.add_argument("--flavor", help="GPU, see hf scene hardware")
    run.add_argument("--workers", type=int, help="number of GPUs")
    run.add_argument("--detach", action="store_true", help="do not wait")
    sub.add_argument("--json", action="store_true", help="machine-readable output")


def cmd_image(args) -> None:
    from ..cli import emit, point_to_studio, say

    if args.transparent and args.transparent not in CUT_OUTS:
        if not args.transparent.endswith((".py", ".blend")):
            raise UserError(f"--transparent {args.transparent}: use --transparent alone, or --transparent clean.")
        args.scenes, args.transparent = [args.transparent, *args.scenes], CUT_OUTS[0]  # `image --transparent scene.py`
    same = ("camera", "at", "vary", "size", "frames", "engine", "samples", "noise", "denoiser", "format", "color_depth")
    same += ("text", "assets", "blend", "scene", "draft", "max_usd", "flavor", "workers", "out", "project", "detach")
    options = {name: getattr(args, name) for name in same}
    options |= {"params": parse_params(args.params), "transparent": args.transparent or False, "command": args.typed}
    result = render_images(args.scenes, **options, on_progress=say)
    emit(args, result.to_dict(), text_of(result, args))
    if not args.detach:
        point_to_studio(args, result.run.store.bucket, result.run.project, for_agents=not args.draft)


def text_of(result: Result, args) -> str:
    """For people, and for agents that read it: the files first, then the price, then what to do."""
    run = result.run
    if args.detach:
        source = f"{run.url}/out" if args.draft else run.store.url(f"{run.project}/latest/images")
        get = f"hf buckets sync {source} {args.out or ('out/images/draft' if args.draft else 'out/images')}"
        return f"{run.url}\nFollow: hf scene status {run.project} {run.id}\nThen:     {get}\nStop:   hf scene stop {run.id}"
    lines = [_line(image) for image in result.images]
    if result.contact:
        lines.append(f"{result.contact}  all of them on one page")
    lines += cut_outs(result.images)
    if result.made_of:
        lines += [f"Made of ({made_of.FILE}, and in each PNG):", *made_of.table(result.made_of)]
    lines += [f"WARNING: {warning}" for warning in result.warnings]
    lines.append(f"Link: {result.link}")
    if result.time_s is not None:
        said = f" (said before: about ${result.price.option.price:.2f})" if result.price and result.price.option else ""
        lines.append(f"{duration(result.wait_s or result.time_s)}, ${result.cost_usd:.3f}{said}")
    if args.draft:
        lines.append("This is a DRAFT: true light, materials and framing; small, and a little soft.")
        if result.finished:
            lines.append(f"Finished: {result.finished.text}")
            lines.append(f"  {finished_command(args.typed, args.max_usd, result.finished.option)}")
    return "\n".join(lines)


def finished_command(typed: str, cap: float, option) -> str:
    """What was typed, without --draft, and with a --max-usd that the finished pictures fit in: the cap of a draft is often too low."""
    typed = typed.replace(" --draft", "", 1)
    if not option or enough(option) <= cap:
        return typed
    typed = re.sub(r" --max-usd[ =]\S+", "", typed)
    return f"{typed} --max-usd {enough(option):g}"


def _line(image: dict) -> str:
    size = f"{image['width']}x{image['height']}"
    size += f" ({image['dpi']} dpi)" if image.get("dpi") else ""
    again = ", was finished before" if image.get("reused") else ""
    weight = f"{image['bytes'] / 1e6:.1f} MB" if image["bytes"] > 99_999 else f"{image['bytes'] / 1e3:.0f} KB"
    return f"{image['path']}  {size}, {weight}{again}"


def cut_outs(images: list[dict]) -> list[str]:
    """What the command took for the background: it chose by itself, so it says it."""
    found = {}
    for image in images:
        if cutout := image.get("cutout"):
            found.setdefault((cutout["mode"], tuple(cutout["removed"])), []).append(image["name"])
    words = {
        "shadow": "Cut out, only the shadow stays: {}",
        "clean": "Cut out, still lights the object: {}",
        "of the scene": "Cut out as the scene says (its shadow catchers and holdouts): {}",
    }
    return [words[mode].format(", ".join(names) or "the sky") for mode, names in found]
