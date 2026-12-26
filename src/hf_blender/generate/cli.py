"""`hf blender assets make`, `animate`, `song` and `pick`: a thin layer over the functions of this package."""

import argparse
import json
from pathlib import Path

from ..recipes.motion.route import ROUTES
from ..spec import UserError
from . import animate, asset, presets, song

TAKES = 4  # for one asset, 45 s and $0.05 more than a single one: benchmarks/data/take_runs.json
ASSET = """examples:
  hf blender assets make lamp.jpg                        4 takes; takes.jpg shows them side by side, front and back
  hf blender assets make "a red toy robot"               draws a picture first, another one for each take
  hf blender assets make lamp.jpg chair.jpg plant.jpg    a set in one Job. With --takes 1 it costs less
  hf blender assets make model.glb --name lamp           a GLB made elsewhere

A model sees one side of the object and invents the others, differently in each take: look at the backs in takes.jpg.
Good: toys, animals, plants, tools, furniture, characters. Bad: glass, small text, logos, exact sizes, parts that open."""
MOVE = """examples:
  hf blender assets animate robot --motion "walks in and waves"
  hf blender assets animate lamp --motion "dances"
  hf blender assets animate rex --motion "trots" --subject "a small dog"

It prints the lines to paste in build(ctx), and motion.jpg shows what they do.
A person or a robot that moves needs a picture with the arms away from the body and the legs apart: say so in the sentence."""
SONG = """examples:
  hf blender assets song monday.txt --style "bouncy indie pop, female voice, handclaps"
  hf blender assets song --instrumental --style "calm piano, warm strings" --duration 30 --name calm
  hf blender assets song demo.txt --audio demo.mp3    a song made elsewhere: its beats and the times of its words

monday.txt has one line per sung line, with [verse] and [chorus] on lines of their own.
Few words: 3 lines for 20 s, 7 for 45 s. With too many, lines go missing; the answer says how many words were sung."""

PICK = """examples:
  hf blender assets pick lamp take-3       the third take is now the lamp; the others stay
  hf blender assets pick lamp              what there is to choose from"""
HELP = "Props for a scene. assets make PHOTO: a 3D object; assets animate NAME: makes it move; assets song: a song from your lyrics; assets pick NAME: another take"
PARTS = ("make", "animate", "song", "pick")


def in_full(argv: list[str]) -> list[str]:
    """`assets chair.jpg` means `assets make chair.jpg`. A file only: a mistyped word must not become an object that is paid for."""
    return ["assets", "make", *argv[1:]] if argv[:1] == ["assets"] and argv[1:] and argv[1] not in PARTS and Path(argv[1]).is_file() else argv


def add_generate_commands(commands) -> None:
    group = commands.add_parser("assets", help=HELP, description="Props for a scene: 3D objects, their motion, and songs. Each is made in several takes, to choose from")
    parts = group.add_subparsers(dest="part", required=True, metavar="COMMAND")
    add_make(part(parts, "make", cmd_make, "A photo or a sentence -> a textured GLB in assets/<name>/", ASSET))
    add_animate(part(parts, "animate", cmd_animate, "Makes an asset move: says how, shows it, prints the lines for the scene", MOVE))
    add_song(part(parts, "song", cmd_song, "Lyrics and a style -> a song in audio/<name>/, with its beats and the times of its words", SONG))
    add_pick(part(parts, "pick", cmd_pick, "Another take becomes the asset, or the song. Free, no Job", PICK))


def part(parts, name: str, function, help: str, epilog: str):
    sub = parts.add_parser(name, help=help, description=help, epilog=epilog, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub.set_defaults(run=function)
    return sub


def add_common(sub, kind: str) -> None:
    """The same words for assets and songs."""
    sub.add_argument("--name", help="default: from the file or the sentence")
    sub.add_argument("--takes", type=int, default=TAKES, help=f"how many to make, to choose from (default {TAKES})")
    how = sub.add_argument_group("how")
    table = "; ".join(f"{name}: {presets.find(kind, name).about}" for name in presets.names(kind))
    how.add_argument("--preset", help=f"{table}. Or FILE.py, a recipe of yours".replace("%", "%%"))
    how.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="a setting of the recipe, like seed=7")
    add_run(sub, how)


class Gone(argparse.Action):
    def __call__(self, parser, *_):
        parser.error("--on no longer exists: everything is made on a GPU Job. Leave it out.")


def add_run(sub, how) -> None:
    how.add_argument("--on", action=Gone, help=argparse.SUPPRESS)
    how.add_argument("--max-usd", type=float, default=1.0, help="never pay more for this command (default 1)")
    how.add_argument("--project", help="folder here, and in your bucket (default: the folder where you are)")
    sub.add_argument("--json", action="store_true", help="machine-readable output")


def add_make(sub) -> None:
    sub.add_argument("sources", nargs="*", metavar="PHOTO|SENTENCE", help="pictures, sentences between quotes, or a .glb")
    sub.add_argument("--draft", action="store_true", help="the same as --preset fast: a lighter file")
    add_common(sub, "asset")


def add_animate(sub) -> None:
    sub.add_argument("names", nargs="+", metavar="NAME", help="assets of this project")
    sub.add_argument("--motion", required=True, help='what it does, in a few words: "walks in and waves", "dances"')
    how = sub.add_argument_group("how")
    how.add_argument("--subject", default="", help='what it is, when its name does not say it: "a small dog"')
    how.add_argument("--route", choices=ROUTES, help="default: the best one for this subject and motion")
    how.add_argument("--takes", type=int, help="takes of the skeleton or of the video, the best one is kept")
    add_run(sub, how)


def add_song(sub) -> None:
    sub.add_argument("lyrics", nargs="?", metavar="LYRICS", help="text file, one line per sung line")
    sub.add_argument("--style", default="", help="genre, mood, voice, instruments")
    sub.add_argument("--instrumental", action="store_true", help="music without a voice")
    sub.add_argument("--audio", metavar="FILE", help="a song made elsewhere: only its beats and words are found")
    sub.add_argument("--duration", type=float, help="seconds, exact to the sample (default: what the lyrics need)")
    sub.add_argument("--bpm", type=int, help="beats per minute (default: the model chooses)")
    sub.add_argument("--key", help='like "A minor"')
    sub.add_argument("--language", help="of the lyrics, like fr (default: found from the words)")
    add_common(sub, "song")


def add_pick(sub) -> None:
    sub.add_argument("name", metavar="NAME", help="an asset or a song of this project")
    sub.add_argument("take", nargs="?", help="take-3, or 3. Without it: what there is to choose from")
    sub.add_argument("--kind", choices=("asset", "song"), help="when an asset and a song have the same name")
    sub.add_argument("--project", help="folder here, and in your bucket (default: the folder where you are)")
    sub.add_argument("--json", action="store_true", help="machine-readable output")


def settings_of(pairs: list[str]) -> dict:
    settings = {}
    for pair in pairs:
        name, equal, value = pair.partition("=")
        if not equal:
            raise UserError(f"--set {pair}: write KEY=VALUE.")
        try:
            settings[name] = json.loads(value)
        except ValueError:
            settings[name] = value
    return settings


def with_the_good(make):
    """(assets, None), or the ones that worked and what is wrong with the others."""
    try:
        return make(), None
    except asset.SomeFailed as error:
        if not error.done:
            raise
        return error.done, error


def cmd_make(args) -> int:
    if args.draft and args.preset:
        raise UserError("--draft is --preset fast: give one of the two.")
    done, wrong = with_the_good(lambda: asset.make(args.sources, preset="fast" if args.draft else args.preset, **common(args)))
    show(args, done, asset_text)
    return told(wrong)


def told(wrong: UserError | None) -> int:
    """After the good ones, on stderr: with --json, the answer stays one document."""
    from ..cli import say

    if wrong:
        say(f"Error: {wrong}")
    return 1 if wrong else 0


def cmd_animate(args) -> int:
    options = {"subject": args.subject, "way": args.route, "count": args.takes, "max_usd": args.max_usd, "project": args.project}
    from ..cli import say

    done, wrong = with_the_good(lambda: animate.animate(args.names, args.motion, **options, typed=args.typed, say=say))
    show(args, done, motion_text)
    return told(wrong)


def cmd_song(args) -> None:
    same = ("audio", "instrumental", "duration", "bpm", "key", "language", "preset")
    done = song.make(args.lyrics, args.style, **{name: getattr(args, name) for name in same}, **common(args))
    show(args, [done], song_text)


def cmd_pick(args) -> None:
    done = asset.pick(args.name, args.take, args.project, args.kind)
    show(args, [done], song_text if done.kind == "song" else asset_text)


def common(args) -> dict:
    from ..cli import say

    if not 1 <= args.takes <= 20:
        raise UserError(f"--takes must be from 1 to 20, not {args.takes}.")
    options = {"name": args.name, "count": args.takes, "settings": settings_of(args.set)}
    return {**options, "max_usd": args.max_usd, "project": args.project, "typed": args.typed, "say": say}


def show(args, done: list, text) -> None:
    from ..cli import emit, point_to_studio

    data = [one.to_dict() for one in done]
    emit(args, data if len(data) > 1 else data[0], "\n\n".join(text(one) for one in done))
    point_to_studio(args, done[0].place.store.bucket, done[0].place.project)


# ---- what is said at the end: the files, what to look at, then what to do


def file_line(made, name: str, about: str) -> str:
    return f"{asset.shown(made.folder / name)}  {about}"


def all_takes(made, judge: str) -> list[str]:
    """How to choose: one line for each take, the suggested one and why, the command. `judge`: what no machine measured."""
    rows, now = made.record["takes"], made.record["take"]
    if len(rows) < 2:
        return []
    suggested = made.record.get("suggested") or {}
    lines = []
    for row in rows:
        marks = [name for name, number in (("in use", now), ("suggested", suggested.get("take"))) if number == row["take"]]
        link = [] if (made.folder / asset.SHEET).is_file() else [made.look_at(row)]  # one picture shows them all
        lines.append("  ".join([f"  take-{row['take']}", "; ".join([*measures(row["facts"]), *marks]), *link]))
    if suggested:
        lines.append(f"Suggested: take-{suggested['take']}, {suggested['why']}. {judge}")
    other = next(row["take"] for row in rows if row["take"] != now)
    return [*lines, f"Choose another, free: hf blender assets pick {made.name} take-{other}"]


def measures(facts: dict) -> list[str]:
    mesh, warned = facts.get("mesh") or {}, len(facts.get("warnings", []))
    said = [
        "faces" in facts and f"{facts['faces']:,} faces",
        mesh.get("open_edges") and "holes",
        mesh.get("pieces", 1) > 1 and f"{mesh['pieces']} pieces",
        facts.get("likeness") and f"outline {facts['likeness']:.0%} like the picture",
        "arms_out" in facts and ("arms out to the sides" if facts["arms_out"] else "arms down"),
        "bpm" in facts and f"{facts.get('seconds', 0):.1f} s, {facts['bpm'] or 0:.0f} BPM",
        facts.get("sung") is not None and f"{facts['sung']:.0%} of the words",
        warned and f"{warned} warning{'s' * (warned > 1)}",
    ]
    return list(filter(None, said))


def cost_line(made) -> list[str]:
    if not made.takes:
        return []
    row = made.chosen
    total = sum(one["cost_usd"] or 0 for one in made.record["takes"] if one["take"] in made.takes)
    seconds = sum(one["gpu_seconds"] or 0 for one in made.record["takes"] if one["take"] in made.takes)
    return [f"${total:.3f}, {seconds:.0f} s of GPU on {row['hardware']}."] if row["place"] == "job" else []


def asset_text(made) -> str:
    facts = made.chosen["facts"]
    about = f"{facts.get('faces', 0):,} faces, {facts.get('bytes', 0) / 1e6:.1f} MB"
    lines = [file_line(made, made.record["file"], about)]
    if (made.folder / "preview.jpg").is_file():
        lines.append(file_line(made, "preview.jpg", "LOOK AT IT: the input and the asset from several sides. The back is invented"))
        lines.append(f"Link for the user: {made.link('preview.jpg')}")
    lines += [f"WARNING: {warning}" for warning in facts.get("warnings", [])]
    lines += [f"WARNING: take-{number} failed: {why}" for number, why in made.failed.items()]
    if (made.folder / asset.SHEET).is_file() and len(made.record["takes"]) > 1:
        lines.append(file_line(made, asset.SHEET, "LOOK AT IT, then choose: each take from the front, and from the back below"))
        lines.append(f"Link for the user: {made.link(asset.SHEET)}")
    lines += all_takes(made, "Nobody judged the backs: the model invents them, look.")
    lines += cost_line(made)
    lines.append(f'In a scene: {made.name.replace("-", "_")} = kit.asset.load(ctx.asset("{made.name}"), height=0.4)  # metres')
    lines.append(f'Move it:    hf blender assets animate {made.name} --motion "dances"')
    return "\n".join(lines)


def motion_text(made) -> str:
    motion = made.record["motion"]
    lines = [file_line(made, made.record["file"], f"{len(motion['clips'])} clip{'s' if len(motion['clips']) > 1 else ''} inside: {', '.join(clip['name'] for clip in motion['clips'])}" if motion["clips"] else "moved by the code below")]
    lines.append(file_line(made, "motion.jpg", "LOOK AT IT: twelve moments of the motion"))
    lines.append(f"Link for the user: {made.link('motion.jpg')}")
    lines += [f"WARNING: {warning}" for warning in motion.get("warnings", [])]
    return "\n".join([*lines, "In build(ctx):", *(f"    {line}" for line in motion["scene"])])


def song_text(made) -> str:
    facts = made.chosen["facts"]
    about = f"{facts.get('seconds', 0):.1f} s, {facts.get('bpm') or 0:.0f} BPM"
    about += f", {facts['sung']:.0%} of the words sung" if facts.get("sung") is not None else ""
    lines = [file_line(made, "song.flac", about), f"Link for the user: {made.link('song.flac')}"]
    lines += [f"WARNING: {warning}" for warning in facts.get("warnings", [])]
    lines += all_takes(made, "Nobody listened: give the user these links.")
    lines += cost_line(made)
    return "\n".join([*lines, "In film.toml:", *(f"    {line}" if line else "" for line in song.film_lines(made))])
