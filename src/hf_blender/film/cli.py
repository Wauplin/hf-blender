"""The commands of a film, a folder with film.toml: draft, still, estimate and render, check, narrate and push, and `init --film`."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path

from ..spec import UserError, parse_fleet
from .. import draft
from ..layout import slugify
from ..spec import Settings
from . import catalog, soundtrack, spec
from . import timeline as timeline_module
from .formats import RESOLUTIONS
from .shots import render_job, render_shots, still_job

TEMPLATE = Path(__file__).parent / "templates" / "totem"  # what `init --film` copies
ON_FILM = ("draft", "still", "estimate", "render")  # they take a scene or a film
NOT_A_FILM = ("--project", "--name", "--out", "--frames-out", "--assets")  # a folder of a film may follow these words, and is not the film


def is_film(argv: list[str]) -> bool:
    """Do these words name a film? A folder with film.toml, or none when that is where you are."""
    if not argv or argv[0] not in ON_FILM:
        return False
    words = [word for before, word in zip(argv, argv[1:]) if before not in NOT_A_FILM]
    films = [word for word in words if (Path(word) / "film.toml").is_file()]
    scenes = [word for word in words if word.endswith((".py", ".blend"))]
    return not scenes and (len(films) == 1 or not films and Path("film.toml").is_file())


def film_parser(add_goal_arguments, add_frames_arguments) -> argparse.ArgumentParser:
    """`draft`, `still`, `estimate` and `render` of a film. Those of a scene are in cli.build_parser: they have other options."""
    parser = argparse.ArgumentParser(prog="hf blender")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name: str, function, help: str):
        sub = commands.add_parser(name, description=help)
        sub.set_defaults(run=function)
        add_film_arguments(sub)
        return sub

    usual = draft.choice()
    sub = command("draft", cmd_draft, "The whole film early: small and raw, with its real timing, text and sound. To send to the user")
    add_part_arguments(sub)
    add_draft_arguments(sub, usual["resolution"], usual["fps"])
    sub.add_argument("--engine", choices=catalog.ENGINES, help="with the light and materials of the film, in this engine: slower")

    sub = command("still", cmd_still, "Full quality at a few moments of the film, to judge the look")
    sub.add_argument("--at", required=True, help='moments: seconds of the film or of a shot, like "0.5,hero:1.2"')
    sub.add_argument("--format", action="append", help='only this aspect ratio, like "9:16" (default: all)')
    add_look_arguments(sub)
    sub.add_argument("--flavor", help="GPU of the jobs (default: the one for stills)")
    sub.add_argument("--workers", type=int, help="number of GPU jobs (default: from the number of pictures and their weight)")
    sub.add_argument("--out", help="local folder (default: <film>/out/stills)")

    sub = command("estimate", cmd_estimate, "Measure a few frames of each shot, then print time and cost of every fleet")
    add_goal_arguments(sub)
    add_part_arguments(sub)
    sub.add_argument("--quick", action="store_true", help="rough rule of thumb, no job")
    add_frames_arguments(sub)
    sub.add_argument("--probe", help="GPU to measure on, or several like t4-small,rtx-pro-6000 (one job each)")
    add_look_arguments(sub)

    sub = command("render", cmd_render, "Render what changed and make the film")
    add_goal_arguments(sub)
    add_part_arguments(sub)
    sub.add_argument("--flavor", help="GPU, or a mixed fleet like l4x1:6,t4-small:4 (default: from the estimate)")
    sub.add_argument("--workers", type=int, help="number of GPU jobs (default: from the estimate)")
    sub.add_argument("--max-usd", type=float, help="for this run: refuse to start above this price, stop before it is crossed")
    sub.add_argument(
        "--force", action="store_true", help="with --max-usd: do not measure first what changed since the estimate"
    )
    add_frames_arguments(sub)
    add_look_arguments(sub)
    sub.add_argument("--timeout", default="1h", help="hard limit of each job (default 1h)")
    sub.add_argument("--detach", action="store_true", help="return once the jobs are started")
    sub.add_argument("--out", help="local folder (default: <film>/out, or out/720p for another --resolution)")
    return parser


def add_film_commands(command) -> None:
    """What only a film has. `command(name, function, help)` adds a subcommand, see cli.build_parser."""
    add_film_arguments(command("check", cmd_check, "Validate film.toml and print the timeline. Free, runs here"))

    sub = command("narrate", cmd_narrate, "Speak audio/narration.txt of a film on a CPU job, and store voice and word times")
    add_film_arguments(sub)
    sub.add_argument("--voice", help="instead of film.toml's [narration], like am_michael (see VOICES.md of Kokoro-82M)")
    sub.add_argument("--speed", type=float, help="instead of film.toml's")

    add_film_arguments(command("push", cmd_push, "Send the folder of a film to <project>/source/ in your bucket. No job"))


def add_film_arguments(sub) -> None:
    sub.add_argument("film", nargs="?", default=".", metavar="FILM", help="folder of the film (default: here)")
    sub.add_argument("--project", help="folder in your bucket (default: name of the film folder)")
    sub.add_argument("--json", action="store_true", help="machine-readable output")


def add_look_arguments(sub) -> None:
    sub.add_argument("--quality", choices=catalog.QUALITIES, help="instead of film.toml's")
    sub.add_argument("--engine", choices=catalog.ENGINES, help="instead of film.toml's")
    sub.add_argument("--resolution", help="instead of film.toml's, like 720p or 4k")


def add_draft_arguments(sub, resolution: str, fps: float) -> None:
    """For the draft of a scene and of a film."""
    usual = draft.choice()
    sub.add_argument("--resolution", default=resolution, choices=list(RESOLUTIONS), help=f"default {resolution}")
    sub.add_argument("--fps", type=float, default=fps, help=f"pictures rendered per second of video (default {fps:g})")
    sub.add_argument("--look", help=f"raw look, see remote/raw.py (default {usual['look']})")
    sub.add_argument("--flavor", help=f"hardware of the jobs (default: {' or '.join(usual['gpus'])}, or both; cpu-upgrade when no GPU is free)")
    sub.add_argument("--workers", type=int, help="number of jobs (default: from the number of frames)")
    sub.add_argument("--max-usd", type=float, default=usual["max_usd"], help=f"never more (default {usual['max_usd']:g})")
    sub.add_argument("--timeout", default="30m", help="hard limit of each job (default 30m)")
    sub.add_argument("--detach", action="store_true", help="return once the jobs are started")
    sub.add_argument("--out", help="local folder (default: out/draft next to the source)")


def add_part_arguments(sub) -> None:
    sub.add_argument("--shot", action="append", help="only this shot, with its sound; repeat it for several")
    sub.add_argument("--format", action="append", help='only this aspect ratio, like "9:16"; repeat it for several')


def _part(args, film) -> dict:
    """The options of `render_job` for --shot and --format."""
    ids, formats = [shot.id for shot in film.shots], [fmt.name for fmt in film.formats]
    for flag, given, known in (("--shot", args.shot, ids), ("--format", args.format, formats)):
        if unknown := [name for name in given or () if name not in known]:
            raise UserError(f"{flag} {', '.join(unknown)}: the film has {', '.join(known)}.")
    return {"only": args.shot, "formats": args.format}


def _part_folder(args, film=None) -> str:
    """A part of a film, or a film in another resolution than the one of film.toml, does not replace the files of the whole
    one: out/, out/720p/, out/detail/, out/720p/detail/."""
    other = film and args.resolution and spec.load(args.film).formats != film.formats
    return "/".join(([args.resolution.lower()] if other else []) + (["-".join(args.shot)] if args.shot else []))


def _finish_at(args, film, overrides):
    """The post-production at another resolution, for the prices side by side."""

    def finish(name: str):
        changed = {**overrides, "resolution": name.lower()}
        return render_job(spec.load(args.film, **changed), _project(args), overrides=changed, **_part(args, film)).finish

    return finish


def _larger(args, overrides) -> list[str]:
    """--engine and the like for the next command, which renders the same film larger."""
    words = [f"--{key} {value}" for key, value in overrides.items() if key != "resolution"]
    words += [f"--project {args.project}"] if args.project else []
    for flag, values in (("--shot", args.shot), ("--format", args.format)):
        words += [f"{flag} {value}" for value in values or ()]
    return words


def create(args) -> None:
    """`init --film`. No bucket and no network: the first command that needs them creates the bucket."""
    if not args.project:
        raise UserError("Give the folder to create: hf blender init my-film --film")
    target = Path(args.dir or args.project)
    if target.exists() and any(target.iterdir()):
        raise UserError(f"{target} exists already. Choose another name.")
    shutil.copytree(TEMPLATE, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    _emit(
        args,
        {"film": str(target)},
        f"Created {target}/film.toml and {len(list((target / 'shots').glob('*.py')))} files in {target}/shots\n"
        f"Next: hf blender check {target}   (free)\n"
        f"      hf blender draft {target}   (a few cents: the whole film, raw, to show early)\n"
        f"      hf blender render {target}",
    )


def cmd_check(args) -> None:
    film = spec.load(args.film)
    timeline = timeline_module.build(film)
    music = soundtrack.check(film, timeline)
    renders = render_shots(film)
    fps, rows = film.fps, []
    for clip in timeline.clips:
        cut = next((c for c in timeline.cuts if timeline.clips[c.index] is clip), None)
        rows.append(
            {
                "shot": clip.shot.id,
                "start": round(clip.start / fps, 3),
                "seconds": round(clip.length / fps, 3),
                "frames": clip.length,
                "handles": clip.head + clip.tail,
                "transition": cut.transition.type if cut else "cut",
                "transition_seconds": round((cut.end - cut.start) / fps, 3) if cut else 0,
            }
        )
    data = {
        "title": film.title,
        "seconds": round(timeline.seconds, 3),
        "fps": fps,
        "formats": {
            f.name: [f.width, f.height, f"cut from {s}" if s != f.name else "rendered"]
            for f, s in ((f, film.sources[f.name]) for f in film.formats)
        },  # fmt: skip
        "frames_to_render": sum(len(shot.only) for shot in renders),
        "shots": rows,
        "texts": [
            {"text": s.text.text, "style": s.text.style, "start": round(s.start / fps, 3), "end": round(s.end / fps, 3)}
            for s in timeline.texts
        ],
        "music": music,
        "sounds": [{"sound": s.type or str(s.file), "at": round(at, 3), "gain": s.gain} for s, at in timeline.sounds],
    }
    lines = [f"{film.title}: {timeline.seconds:.2f} s at {fps} fps, {data['frames_to_render']} frames to render", ""]
    for row in rows:
        extra = f"  {row['transition']} {row['transition_seconds']:g}s" if row["transition"] != "cut" else ""
        handles = f" +{row['handles']} handle frames" if row["handles"] else ""
        lines.append(f"  {row['start']:7.2f}s  {row['shot']:20} {row['seconds']:6.2f}s{handles}{extra}")
    lines.append("")
    for text in data["texts"]:
        lines.append(f"  {text['start']:7.2f}s  {text['style']:12} until {text['end']:.2f}s  {text['text'][:50]!r}")
    lines += [f"  {s['at']:7.2f}s  sound        {s['sound']} ({s['gain']:+g} dB)" for s in data["sounds"]]
    lines += ["", f"  music: {music}", *(f"  {name}: {w}x{h}, {how}" for name, (w, h, how) in data["formats"].items())]
    _emit(args, data, "\n".join(lines))


def cmd_narrate(args) -> None:
    from ..store import Store
    from .narrate import narrate

    film = spec.load(args.film, narrating=True)
    chosen = {key: value for key in ("voice", "speed") if (value := getattr(args, key))}
    film = replace(film, narration=replace(film.narration, **chosen))
    result = narrate(film, timeline_module.build(film), _project(args), Store(), _say)
    lines = [
        f"{line['start']:7.2f} to {line['end']:6.2f}s  {line['shot']:16} {line['text'][:60]}"
        + (f"  <- {line['note']}" if line["note"] else "")
        for line in result.lines
    ]
    lines += ["", *map(str, result.files), f"${result.cost_usd:.4f}"]
    lines += ['Hear it: [[sound]] with file = "audio/narration.flac" (over a music: docs/audio.md, "mix --duck")']
    lines += ['See it: an empty [captions] table. In a shot: ctx.words, ctx.word("light")']
    _emit(args, result.to_dict(), "\n".join(lines))


def cmd_draft(args) -> None:
    """The scenes are built as for the film, then remote/raw.py strips what is slow. Text, transitions and sound are the real ones."""
    from ..cli import launch_draft

    engine = args.engine
    overrides = {"resolution": args.resolution, "outputs": ["preview"]} | ({"engine": engine} if engine else {})
    film = spec.load(args.film, **overrides)
    args.format = args.format or [film.formats[0].name]  # one is enough to judge a film
    look = None if engine else draft.look(args.look, flavor=args.flavor)
    settings = Settings(samples=16, noise_threshold=0.1) if engine else Settings()
    job = render_job(
        film, _project(args), draft.step_of(film.fps, args.fps), overrides, look, settings=settings, kind="draft", slug="draft",
        publish="" if args.shot else "draft", timeout=args.timeout, command=args.typed, **_part(args, film),
    )  # fmt: skip
    launch_draft(args, job, Path(args.out or film.root / "out" / "draft" / _part_folder(args)))


def cmd_push(args) -> None:
    from ..command import push
    from ..store import Store
    from .shots import film_files

    film = spec.load(args.film)
    files, store = film_files(film.root), Store()
    url = push(_project(args), files, store)
    size = sum(path.stat().st_size for path in files.values()) / 1e6
    _emit(args, {"url": url, "files": len(files)}, f"{len(files)} files ({size:.1f} MB) in {url}")


def cmd_still(args) -> None:
    """The frames go to the same folders as those of `render`, which reuses them when nothing changed."""
    from ..estimate import default_flavor, rough_fleet
    from ..render import inspect_shots, render
    from ..store import Store

    overrides = {k: v for k in ("quality", "engine", "resolution") if (v := getattr(args, k))}
    film = spec.load(args.film, **overrides)
    unknown = set(args.format or ()) - set(film.sources)
    if unknown:
        raise UserError(f"--format {', '.join(sorted(unknown))}: the film has {', '.join(film.sources)}.")
    moments = still_frames(film, args.at)
    store = Store()
    job = still_job(film, _project(args), moments, args.format, overrides, slug="still", timeout="30m", kind="still",
                    publish="stills", command=args.typed)  # fmt: skip
    shots, flavor = inspect_shots(job, store), args.flavor or default_flavor(store)
    if args.workers:
        job.fleet = [(flavor, args.workers)]
    else:
        job.fleet, why = rough_fleet(job, shots, store, flavor)
        _say(why)
    if (count := sum(len(shot.only) for shot in job.shots)) > len(moments) * len(args.format or film.formats):
        _say(f"{len(moments)} moments need {count} frames: both sides of a transition, and those that decide the colour of a text on them.")
    run = render(job, store=store, shots=shots, on_progress=_say)
    target = Path(args.out or film.root / "out" / "stills")
    images = [str(path) for path in run.download(target)]
    actual = run.meta["actual"]
    _emit(args, {"images": images, "run": run.id, **actual}, "\n".join([*images, *(f"WARNING: {w}" for w in actual["result"].get("warnings", [])), *run.links()]) + f"\n${actual['cost_usd']:.3f}")  # fmt: skip


def still_frames(film, moments: str) -> list[int]:
    """Film frames of "0.5,hero:1.2": seconds from the start of the film, or of a shot."""
    timeline, frames = timeline_module.build(film), []
    starts = {clip.shot.id: clip.start for clip in timeline.clips}
    for moment in moments.split(","):
        shot, _, seconds = moment.strip().rpartition(":")
        if shot and shot not in starts:
            raise UserError(f"--at {moment}: there is no shot {shot!r}. Shots: {', '.join(starts)}.")
        try:
            frames.append(starts.get(shot, 0) + round(float(seconds) * film.fps))
        except ValueError:
            raise UserError(f"--at {moment}: write seconds, or shot:seconds.") from None
        if not 0 <= frames[-1] < timeline.length:
            raise UserError(f"--at {moment} is outside of the film ({timeline.seconds:.2f} s).")
    return sorted(set(frames))


def cmd_estimate(args) -> None:
    from ..cli import make_goal, option_table
    from ..estimate import AllRendered, estimate
    from ..sizes import by_size, table
    from ..store import Store

    overrides = {k: v for k in ("quality", "engine", "resolution") if (v := getattr(args, k))}
    film = spec.load(args.film, **overrides)
    _say(f"Music: {soundtrack.check(film, timeline_module.build(film))}")
    job = render_job(film, _project(args), overrides=overrides, **_part(args, film))
    flavors = args.probe.split(",") if args.probe else None
    store, goal = Store(), make_goal(args)
    options = {"quick": args.quick, "keep_frames": args.keep_frames, "store": store, "on_progress": _say}
    at_size = _finish_at(args, film, overrides)
    try:
        result = estimate(job, goal, flavors=flavors, **options)
    except AllRendered as done:  # this size is finished: what would the others cost?
        sizes = by_size(done.shots, job, goal, store, at_size)
        _emit(args, {"rendered": True, "sizes": [s.to_dict() for s in sizes]}, "\n\n".join([str(done)] + [table(sizes)] * bool(sizes)))
        return
    sizes = by_size(result.shots, job, goal, store, at_size, quick=args.quick)
    plan = result.plan
    text = [option_table(plan.options, plan.choice), "", *(f"Note: {note}" for note in plan.notes)]
    text += [table(sizes), ""] if sizes else []
    text += [f"{plan.verdict} ({plan.goal}): {plan.choice.text}. {plan.why}", result.quote]
    _emit(args, {**result.to_dict(), "sizes": [s.to_dict() for s in sizes]}, "\n".join(text))


def cmd_render(args) -> None:
    from ..cli import make_goal, point_to_studio
    from ..estimate import prepare
    from ..render import render
    from ..sizes import after_render, next_step
    from ..store import Store

    overrides = {k: v for k in ("quality", "engine", "resolution") if (v := getattr(args, k))}
    film = spec.load(args.film, **overrides)
    _say(f"Music: {soundtrack.check(film, timeline_module.build(film))}")
    explicit = args.flavor and (args.workers or ":" in args.flavor)
    slug = f"film-{args.resolution}" if args.resolution else "film"
    job = render_job(film, _project(args), overrides=overrides, slug=slug, timeout=args.timeout, command=args.typed,
                     publish="" if args.shot else "film",
                     **_part(args, film))  # fmt: skip
    job.fleet = parse_fleet(args.flavor, args.workers) if explicit else None
    store = Store()
    options = {"max_usd": args.max_usd, "force": args.force, "keep_frames": args.keep_frames, "on_progress": _say}
    shots, option, cap = prepare(job, store, make_goal(args), flavor=None if explicit else args.flavor, **options)
    run = render(
        job, detach=args.detach, store=store, shots=shots, estimate=option, max_usd=cap, on_progress=_say
    )
    if args.detach:
        _emit(
            args, {"project": run.project, **run.meta}, f"{run.url}\nFollow: hf blender status {run.project} {run.id}"
        )
        return
    sizes = after_render(job, make_goal(args), store, _finish_at(args, film, overrides))
    more = " ".join(["", *_larger(args, overrides)])
    lines = next_step(sizes, lambda size: f"hf blender render {args.film}{more} --resolution {size.name.lower()}")
    _finish(args, run, Path(args.out or film.root / "out" / _part_folder(args, film)), sizes, lines)
    point_to_studio(args, store.bucket, run.project, for_agents=True)


def _finish(args, run, target: Path, sizes=(), lines=()) -> None:
    from ..cli import summary

    files = [str(path) for path in run.download(target)]
    look = "\n".join(files)
    data = {**run.meta, "downloaded": files, "larger": [size.to_dict() for size in sizes]}
    _emit(args, data, "\n".join([summary(run), look, "Look at contact.jpg before going on.", *lines]))


def _project(args) -> str:
    name = args.project or Path(args.film).resolve().name
    return slugify(name)


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _emit(args, data, text: str) -> None:
    print(json.dumps(data, indent=1, default=str) if args.json else text)
