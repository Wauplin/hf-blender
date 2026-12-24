"""`hf blender film ...`: init, check, narrate, preview, still, estimate, render."""

from __future__ import annotations

import json
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path

from ..spec import Settings, UserError, parse_fleet
from . import catalog, soundtrack, spec
from . import timeline as timeline_module
from .shots import render_job, render_shots, still_job

TEMPLATES = Path(__file__).parent / "templates"
PREVIEW_FPS = 6  # frames rendered per second of film


def add_film_commands(commands, add_goal_arguments, add_frames_arguments) -> None:
    """Adds `film` to the subparsers of the main CLI. Each command sets `run`, a function of the parsed arguments."""
    film = commands.add_parser("film", help="Films: several shots, transitions, text, sound (film.toml)")
    commands = film.add_subparsers(dest="film_command", required=True, metavar="COMMAND")

    def command(name: str, function, help: str, folder: bool = True):
        sub = commands.add_parser(name, help=help, description=help)
        sub.set_defaults(run=function)
        if folder:
            sub.add_argument("film", nargs="?", default=".", help="folder of the film (default: here)")
        sub.add_argument("--json", action="store_true", help="machine-readable output")
        return sub

    sub = command("init", cmd_init, "Create a small film that renders as it is, to adapt", folder=False)
    sub.add_argument("name", help="folder to create")
    sub.add_argument("--template", default="totem", choices=sorted(p.name for p in TEMPLATES.iterdir() if p.is_dir()))

    command("check", cmd_check, "Validate film.toml and print the timeline. Free, runs here")

    sub = command("narrate", cmd_narrate, "Speak audio/narration.txt on a CPU job, and store voice and word times")
    sub.add_argument("--voice", help="instead of film.toml's [narration], like am_michael (see VOICES.md of Kokoro-82M)")
    sub.add_argument("--speed", type=float, help="instead of film.toml's")
    sub.add_argument("--project")

    sub = command("preview", cmd_preview, "Animatic and contact sheet for about a cent, to check timing and framing")
    add_part_arguments(sub)
    sub.add_argument("--fps", type=float, default=PREVIEW_FPS, help="frames rendered per second of film (default 6)")
    sub.add_argument("--engine", choices=("eevee", "cycles"), default="eevee")
    sub.add_argument("--resolution", default="360p", choices=("360p", "480p", "540p", "720p"))
    sub.add_argument("--flavor", default="t4-small")
    sub.add_argument("--workers", type=int, default=1)
    sub.add_argument("--out", help="local folder (default: <film>/out/preview)")
    sub.add_argument("--project", help="folder in your bucket (default: name of the film folder)")

    sub = command("still", cmd_still, "Finished pictures at a few moments, at full size and quality, to judge the look")
    sub.add_argument("--at", required=True, help='moments: seconds of the film or of a shot, like "0.5,hero:1.2"')
    sub.add_argument("--format", action="append", help='only this aspect ratio, like "9:16" (default: all)')
    sub.add_argument("--quality", choices=catalog.QUALITIES, help="instead of film.toml's")
    sub.add_argument("--engine", choices=catalog.ENGINES, help="instead of film.toml's")
    sub.add_argument("--resolution", help="instead of film.toml's, like 720p or 4k")
    sub.add_argument("--flavor", help="GPU of the job (default: the one for stills)")
    sub.add_argument("--workers", type=int, default=1)
    sub.add_argument("--out", help="local folder (default: <film>/out/stills)")
    sub.add_argument("--project")

    sub = command(
        "estimate", cmd_estimate, "Measure a few frames of each shot, then print time and cost of every fleet"
    )
    add_goal_arguments(sub)
    add_part_arguments(sub)
    sub.add_argument("--project")
    sub.add_argument("--quick", action="store_true", help="rough rule of thumb, no job")
    add_frames_arguments(sub)
    sub.add_argument("--probe", help="GPU to measure on, or several like t4-small,rtx-pro-6000 (one job each)")
    sub.add_argument("--quality", choices=catalog.QUALITIES, help="instead of film.toml's")
    sub.add_argument("--engine", choices=catalog.ENGINES, help="instead of film.toml's")
    sub.add_argument("--resolution", help="instead of film.toml's, like 720p or 4k")

    sub = command("render", cmd_render, "Render what changed and make the film")
    add_goal_arguments(sub)
    add_part_arguments(sub)
    sub.add_argument("--project")
    sub.add_argument("--flavor", help="GPU, or a mixed fleet like l4x1:6,t4-small:4 (default: from the estimate)")
    sub.add_argument("--workers", type=int, help="number of GPU jobs (default: from the estimate)")
    sub.add_argument("--max-usd", type=float, help="for this run: refuse to start above this price, stop before it is crossed")
    sub.add_argument(
        "--force", action="store_true", help="with --max-usd: do not measure first what changed since the estimate"
    )
    add_frames_arguments(sub)
    sub.add_argument("--quality", choices=catalog.QUALITIES, help="instead of film.toml's")
    sub.add_argument("--engine", choices=catalog.ENGINES, help="instead of film.toml's")
    sub.add_argument("--resolution", help="instead of film.toml's, like 720p or 4k: files go to out/720p")
    sub.add_argument("--timeout", default="1h", help="hard limit of each job (default 1h)")
    sub.add_argument("--detach", action="store_true", help="return once the jobs are started")
    sub.add_argument("--out", help="local folder (default: <film>/out)")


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


def cmd_init(args) -> None:
    target = Path(args.name)
    if target.exists() and any(target.iterdir()):
        raise UserError(f"{target} exists already. Choose another name.")
    shutil.copytree(TEMPLATES / args.template, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    _emit(
        args,
        {"film": str(target)},
        f"Created {target}/film.toml and {len(list((target / 'shots').glob('*.py')))} files in {target}/shots\n"
        f"Next: hf blender film check {target}   (free)\n"
        f"      hf blender film preview {target} (about a cent)\n"
        f"      hf blender film render {target}",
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


def cmd_preview(args) -> None:
    from ..render import render

    overrides = {"resolution": args.resolution, "outputs": ["preview"], "engine": args.engine}
    film = spec.load(args.film, **overrides)
    step = max(round(film.fps / args.fps), 1)
    settings = Settings(samples=16 if args.engine == "eevee" else 24, noise_threshold=0.1)
    fleet = [(args.flavor, args.workers)]
    job = render_job(
        film, _project(args), step, overrides, preview=True, settings=settings, fleet=fleet, slug="preview", timeout="30m",
        allow_cpu=args.flavor.startswith("cpu"), **_part(args, film),
    )  # fmt: skip
    _finish(args, render(job, on_progress=_say), Path(args.out or film.root / "out" / "preview" / _part_folder(args)))


def cmd_still(args) -> None:
    """The frames go to the same folders as those of `render`, which reuses them when nothing changed."""
    from ..estimate import default_flavor
    from ..render import render
    from ..store import Store

    overrides = {k: v for k in ("quality", "engine", "resolution") if (v := getattr(args, k))}
    film = spec.load(args.film, **overrides)
    unknown = set(args.format or ()) - set(film.sources)
    if unknown:
        raise UserError(f"--format {', '.join(sorted(unknown))}: the film has {', '.join(film.sources)}.")
    moments = still_frames(film, args.at)
    fleet = [(args.flavor or default_flavor(Store()), args.workers)]
    job = still_job(film, _project(args), moments, args.format, overrides, fleet=fleet, slug="still", timeout="30m",
                    kind="still")  # fmt: skip
    run = render(job, on_progress=_say)
    target = Path(args.out or film.root / "out" / "stills")
    images = [str(path) for path in run.download(target)]
    actual = run.meta["actual"]
    _emit(args, {"images": images, "run": run.id, **actual}, "\n".join([*images, *(f"WARNING: {w}" for w in actual["result"].get("warnings", []))]) + f"\n${actual['cost_usd']:.3f}")  # fmt: skip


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
    lines = next_step(sizes, lambda size: f"hf blender film render {args.film}{more} --resolution {size.name.lower()}")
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
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def _emit(args, data, text: str) -> None:
    print(json.dumps(data, indent=1, default=str) if args.json else text)
