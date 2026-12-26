"""`hf scene ...`: a thin layer over the Python API. Progress goes to stderr, results to stdout, `--json` for programs."""

import argparse
import json
import re
import shlex
import sys
from collections import defaultdict
from dataclasses import replace
from functools import partial
from importlib.resources import files
from pathlib import Path

from huggingface_hub.errors import HfHubHTTPError
from huggingface_hub.utils import get_session, hf_raise_for_status

from . import __version__, cleanup, draft, hardware, made_of
from . import jobs as jobs_api
from .assets import recall_assets
from .bake import bake
from .command import assemble, run_command
from .estimate import DEFAULT_FLAVORS, AllRendered, Goal, default_flavor, estimate, prepare, rough_fleet
from .film.cli import ON_FILM, add_draft_arguments, add_film_commands, film_parser, is_film
from .film.cli import create as create_film
from .generate.cli import add_generate_commands, in_full
from .images.cli import add_image_command
from .images.pictures import Request, versions_of
from .layout import project_name, studio_url
from .planner import DEFAULT_TIME_VALUE, Option, duration
from .projects import list_runs, update_project_page
from .render import NoGpu, RenderError, Run, inspect_shots, progress_line, render
from .sizes import after_render, by_size, next_step, table
from .spec import (
    Finish,
    RenderJob,
    Settings,
    Shot,
    UserError,
    parse_duration,
    parse_fleet,
    parse_frames,
    parse_params,
    python_tree,
)
from .store import Store

MAKES = ("asset", "motion", "song")  # runs that made an asset or a song, see generate/
FAST_TIME_VALUE = 2.0  # dollars per minute of waiting, for --fast


def main(argv: list[str] | None = None) -> int:
    argv = in_full(sys.argv[1:] if argv is None else argv)
    parser = film_parser(add_goal_arguments, add_frames_arguments) if is_film(argv) else build_parser()
    cut = argv.index("--") if argv[:1] == ["run"] and "--" in argv else len(argv)
    args = parser.parse_args(argv[:cut])
    args.words = argv[cut + 1 :]  # the command of `run`
    args.typed = shlex.join(["hf", "scene", *argv])
    try:
        return args.run(args) or 0
    except (UserError, RenderError, HfHubHTTPError) as error:
        if getattr(args, "json", False):
            print(json.dumps({"error": str(error)}))
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. A run that was launched goes on: hf scene status, hf scene stop", file=sys.stderr)
        return 130


def say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def emit(args, data, text: str) -> None:
    print(json.dumps(data, indent=1, default=str) if args.json else text)


def point_to_studio(args, bucket: str, project: str = "", for_agents: bool = False) -> None:
    """One line to the page that shows projects. Agents only read it at the end of a render, where they can pass it on."""
    if not args.json and (for_agents or sys.stderr.isatty()):
        say(f"See it, compare versions, free space: {studio_url(bucket, project)}")


# ---- shared arguments


def add_scene_arguments(parser, quality: bool = True) -> None:
    """`quality` False: for drafts, which have their own."""
    parser.add_argument(
        "scenes", nargs="*", metavar="SCENE", help=".blend, .py with build(ctx), or the folder of a film. Several scenes = one after the other"
    )
    parser.add_argument("--project", help="folder in your bucket (default: name of the scene)")
    parser.add_argument("--frames", help="range, like 1-240 (default: the range of the scene)")
    parser.add_argument(
        "--assets",
        nargs="+",
        default=[],
        help="files or folders that the scene needs, remembered for the next commands (none: forget them)",
    )
    parser.add_argument("--blend", help="with .py scenes: open this .blend first, then run build(ctx) on it")
    parser.add_argument("--camera", help="name of the camera to use")
    parser.add_argument("--scene", help="scene name in the .blend")
    parser.add_argument("--params", default="{}", help="JSON object, available as ctx.params")
    parser.add_argument(
        "--vary",
        nargs="+",
        action="extend",
        default=[],
        metavar="NAME=A,B",
        help="versions of one scene, each value in ctx.params: a video shows them side by side, with what kit.record measured",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    if not quality:
        parser.set_defaults(size=None, engine=None, samples=None, noise_threshold=None, denoiser=None, format=None)
        parser.set_defaults(color_depth=None)
        return
    look = parser.add_argument_group("quality (default: what the .blend says; 1080p, 128 samples for a .py)")
    look.add_argument("--size", help="like 1920x1080")
    look.add_argument("--fps", type=int)
    look.add_argument("--engine", choices=Settings.ENGINES)
    look.add_argument("--samples", type=int, help="samples per pixel")
    look.add_argument(
        "--noise", type=float, dest="noise_threshold", help="Cycles noise threshold, 0 = always all samples"
    )
    look.add_argument("--denoiser", choices=Settings.DENOISERS)
    look.add_argument("--format", choices=Settings.FORMATS, help="format of the frames (default png)")
    look.add_argument("--color-depth", type=int, choices=(8, 16))


def add_frames_arguments(parser) -> None:
    frames = parser.add_mutually_exclusive_group()
    frames.add_argument(
        "--keep-frames",
        action="store_true",
        default=None,
        help="go on with finished frames that only an update of hf-scene made obsolete",
    )
    frames.add_argument(
        "--new-frames", action="store_false", dest="keep_frames", help="render them again with the new version"
    )


def add_goal_arguments(parser) -> None:
    goal = parser.add_argument_group("goal (default: balanced)")
    goal.add_argument("--deadline", type=duration_argument, help="done within, like 5m, in 9 runs out of 10")
    goal.add_argument("--budget", type=float, help="dollars, kept in 9 runs out of 10. The hard limit is --max-usd")
    goal.add_argument(
        "--fast",
        action="store_true",
        help=f"pay more to wait less: a minute is worth ${FAST_TIME_VALUE:g}, also when only the video has to be made again",
    )
    goal.add_argument("--time-value", type=float, help=f"dollars per minute of waiting (default {DEFAULT_TIME_VALUE})")
    goal.add_argument("--max-workers", type=int, default=50)
    goal.add_argument(
        "--procs",
        type=procs_argument,
        metavar="N|auto",
        help="Blender processes on each GPU: several are faster on light scenes (default auto: from the estimate, else added while they help)",
    )


def procs_argument(text: str) -> int | None:
    if text == "auto":
        return None
    if not text.isdigit() or not 1 <= int(text) <= 16:
        raise argparse.ArgumentTypeError(f"{text!r}: use auto, or a number from 1 to 16")
    return int(text)


def duration_argument(text: str) -> float:
    try:
        return parse_duration(text)
    except UserError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def make_job(args, **options) -> RenderJob:
    if not args.scenes:
        raise UserError("Give a scene: a .blend, or a .py with build(ctx). Create one: hf scene init my-video")
    if folders := [scene for scene in args.scenes if Path(scene).is_dir()]:
        if any((Path(folder) / "film.toml").is_file() for folder in folders):
            raise UserError(f"{folders[0]} is a film: give it alone, without scenes or other films.")
        raise UserError(f"{folders[0]} is a folder without a film.toml. Give a .blend, a .py, or a film. Create a film: hf scene init my-film --film")
    size = re.fullmatch(r"(\d+)x(\d+)", args.size or "")
    if args.size and not size:
        raise UserError(f"Size {args.size!r}: use WIDTHxHEIGHT, like 1920x1080.")
    settings = Settings(
        engine=args.engine,
        width=int(size[1]) if size else None,
        height=int(size[2]) if size else None,
        fps=args.fps,
        samples=args.samples,
        noise_threshold=args.noise_threshold,
        denoiser=args.denoiser,
        format=args.format,
        color_depth=args.color_depth,
        scale=getattr(args, "scale", None),
    )
    params = parse_params(args.params)
    shots = [
        Shot(
            source=scene,
            frames=parse_frames(args.frames) if args.frames else None,
            camera=args.camera,
            scene=args.scene,
            params=params,
            base=getattr(args, "blend", None),
        )
        for scene in args.scenes
    ]
    job = RenderJob(project=args.project or shots[0].name, shots=shots, settings=settings, **options)
    store = Store()
    for shot in shots:
        shot.validate()
        if message := recall_assets(shot, args.assets, job.project, store):
            say(message)
    if vary := getattr(args, "vary", None):
        if len(shots) > 1:
            raise UserError("--vary shows the versions of one scene: give one, or `hf scene image` for several.")
        [shot] = shots
        versions = versions_of(shot.source, Request([shot.source], vary=vary, assets=shot.assets))
        job.shots = [replace(shot, name=name, params={**params, **own}) for name, own in versions]
    return job


def side_by_side(finish: Finish, args) -> Finish:
    """The versions of --vary at the same moment, instead of one after the other."""
    if args.vary and finish.function == Finish.function:
        finish.function = "hf_scene.remote.sheet:film"
    return finish


def make_finish(text: str) -> tuple[Finish, dict]:
    """--finish, and the file to send with it when the step is yours: `my_step.py:function`."""
    known = {"video": Finish.function, "none": "hf_scene.remote.finish:none", "loop": "hf_scene.remote.loop:loop"}
    path, _, function = text.rpartition(":")
    if not path.endswith(".py"):
        if text not in known and not path:
            raise UserError(f"--finish {text}: use {', '.join(known)}, FILE.py:FUNCTION or MODULE:FUNCTION.")
        return Finish(known.get(text, text)), {}
    file = Path(path).expanduser()
    if not file.is_file():
        raise UserError(f"--finish: {path} does not exist.")
    if not file.stem.isidentifier():
        raise UserError(f"--finish: rename {file.name}, Python cannot import a file with that name.")
    tree = python_tree(file)
    if not tree or function not in [getattr(node, "name", None) for node in tree.body]:
        raise UserError(f"--finish: {path} is not valid Python or has no function {function}.")
    return Finish(f"own_finish.{file.stem}:{function}"), {f"code/own_finish/{file.name}": file}


def make_goal(args) -> Goal:
    time_value = FAST_TIME_VALUE if args.fast and args.time_value is None else args.time_value
    return Goal(args.deadline, args.budget, time_value, args.max_workers, args.procs)


# ---- commands


def cmd_init(args) -> None:
    if args.film:
        return create_film(args)
    store = Store()
    store.create()
    project = project_name(args.project) if args.project else None
    private = store.private
    text = f"Bucket {store.bucket} is ready (private)." if private else store.public_warning
    scene = None
    if project:
        scene = Path(args.dir or project) / "scene.py"
        if not scene.exists():
            scene.parent.mkdir(parents=True, exist_ok=True)
            scene.write_text(files("hf_scene").joinpath("data/starter_scene.py").read_text())
        update_project_page(store, project, args.description or "")
        text += f"\nProject {project}: {store.url(project)}\nStarter scene: {scene}"
        text += f"\nAs a picture: hf scene image {scene} --draft"
        text += f"\nAs a video:   hf scene still {scene} --project {project}, then hf scene render"
    emit(
        args,
        {"bucket": store.bucket, "private": private, "project": project, "scene": str(scene) if scene else None},
        text,
    )
    point_to_studio(args, store.bucket)


def doctor_checks(store: Store) -> list[tuple]:
    """(name, function that returns a detail or raises)."""
    return [
        ("login", lambda: store.user),
        ("bucket", lambda: store.folders() and store.bucket or store.bucket),
        ("private", lambda: _private(store)),
        ("jobs", lambda: f"{len(jobs_api.list_jobs(store.api, active=True))} active hf-scene job(s)"),
        ("image", lambda: f"{jobs_api.IMAGE} is {_image_state(store)}"),
        (
            "gpus",
            lambda: ", ".join(f.name for f in hardware.flavors(store.api).values() if f.availability == "available"),
        ),
    ]


def cmd_doctor(args) -> int:
    """Everything that a render needs."""
    store = Store()
    results = []
    for name, check in doctor_checks(store):
        try:
            results.append({"check": name, "ok": True, "detail": check()})
        except Exception as error:
            results.append({"check": name, "ok": False, "detail": str(error)})
    if args.run_job and all(result["ok"] for result in results):
        try:
            with jobs_api.Launch(store.api) as launch:
                job = launch.start(
                    store.api.run_job,
                    image=jobs_api.IMAGE,
                    command=["blender", "--version"],
                    flavor="cpu-basic",
                    timeout="5m",
                    labels={"role": "doctor"},
                )
                stage = store.api.wait_for_job(job.id, timeout=300).status.stage
            results.append({"check": "test job", "ok": stage == "COMPLETED", "detail": f"{stage} {job.url}"})
        except Exception as error:
            results.append({"check": "test job", "ok": False, "detail": str(error)})
    lines = [f"{'ok  ' if r['ok'] else 'FAIL'} {r['check']:9} {r['detail']}" for r in results]
    emit(args, results, "\n".join(lines))
    return 0 if all(result["ok"] for result in results) else 1


def _private(store: Store) -> str:
    if not store.private:
        raise UserError(store.public_warning)
    return f"only you can read {store.bucket}"


def _image_state(store: Store) -> str:
    found = re.match(r"cr\.hf\.co/([^/:@]+/[^/:@]+)", jobs_api.IMAGE)
    if not found:
        return "a custom image (not checked)"
    reply = get_session().get(f"{store.api.endpoint}/api/containers/{found[1]}", headers=store.api._build_hf_headers())
    if reply.status_code == 404:
        raise UserError(f"{jobs_api.IMAGE} is not there, or you cannot read it: unset HF_SCENE_IMAGE.")
    hf_raise_for_status(reply)
    return "published" + (" (private)" if reply.json().get("private") else "")


def cmd_still(args) -> None:
    frames = sorted({int(f) for f in args.at.split(",")}) if args.at else None
    store = Store()
    job = make_job(
        args,
        kind="still",
        publish="stills",
        slug="still",
        finish=Finish("hf_scene.remote.finish:stills", {"max_size": args.max_size}),
    )
    for shot in job.shots:
        shot.only = frames or [shot.frames[0] if shot.frames else 1]
    shots, flavor = inspect_shots(job, store), args.flavor or default_flavor(store)
    if args.workers:
        job.fleet = [(flavor, args.workers)]
    else:
        job.fleet, why = rough_fleet(job, shots, store, flavor)
        say(why)
    run = render(job, store=store, shots=shots, on_progress=say)
    target = Path(args.out or "hf-scene-out") / run.project / run.id
    images = [str(path) for path in run.download(target)]
    actual = run.meta["actual"]
    warnings = [f"WARNING: {warning}" for warning in actual["result"].get("warnings", [])]
    if found := actual["result"].get("made_of"):
        warnings += [f"Made of ({made_of.FILE}, and inside of the pictures):", *made_of.table(found)]
    text = "\n".join([*images, *warnings, *run.links()]) + f"\n{duration(actual['time_s'])}, ${actual['cost_usd']:.3f}"
    emit(args, {"images": images, "run": run.id, **actual}, text)


def cmd_draft(args) -> None:
    """Scenes without a film.toml: one after the other, with --audio."""
    drawn, args.fps = args.fps, args.source_fps
    job = make_job(args, kind="draft", publish="draft", slug="draft", timeout=args.timeout, command=args.typed)
    step = draft.step_of(args.source_fps, drawn)
    for shot in job.shots:
        shot.look, shot.step = draft.look(args.look, args.resolution, args.flavor), step
    job.finish, files = with_audio(side_by_side(Finish(params={"step": step, "crf": 26}), args), args.audio)
    job.files |= files
    launch_draft(args, job, Path(args.out or Path(args.scenes[0]).parent / "out" / "draft"))


def launch_draft(args, job: RenderJob, target: Path) -> None:
    """Also for films: size the fleet, say the price, render, publish, and say what to do with it."""
    store = Store()
    job.allow_cpu = bool(args.flavor and args.flavor.startswith("cpu"))
    shots = inspect_shots(job, store)
    option, message = draft.plan_draft(job, shots, store, args.flavor, args.workers, args.max_usd)
    say(message)
    start = partial(render, store=store, detach=args.detach, max_usd=args.max_usd, on_progress=say)
    try:
        run = start(job, shots=shots, estimate=option, patience=None if args.flavor else draft.PATIENCE)
    except NoGpu as error:
        say(f"{error} CPUs draw this draft instead: any light scene takes about a minute more, an interior several.")
        for shot in job.shots:
            shot.look = {**(shot.look or {}), "name": draft.look(flavor=draft.CPU)["name"]}
        job.allow_cpu, shots = True, inspect_shots(job, store)
        left = args.max_usd - ((error.run.meta.get("actual") or {}).get("cost_usd") or 0)
        option, message = draft.plan_draft(job, shots, store, draft.CPU, args.workers, left)
        say(message)
        run = start(job, shots=shots, max_usd=left)
    link = store.link(f"{run.project}/latest/draft.mp4") if job.publish else ""
    if args.detach:
        text = [run.url, f"Follow: hf scene status {run.project} {run.id}"]
        text += [draft.goodbye(link, duration(option.time_p50) if option else "a minute")] if link else []
        emit(args, {"project": run.project, "link": link, **run.meta}, "\n".join(text))
        return
    files = [str(path) for path in run.download(target)]
    text = [summary(run, links=False), *files, "Look at contact.jpg, and at motion-01.jpg for the movements."]
    text += [draft.goodbye(link)] if link else []
    emit(args, {**run.meta, "downloaded": files, "link": link}, "\n".join(text))


def with_audio(finish: Finish, audio: str | None) -> tuple[Finish, dict]:
    """A sound file for the built-in video, and the file to send with the run."""
    if not audio:
        return finish, {}
    path = Path(audio).expanduser()
    if not path.is_file():
        raise UserError(f"--audio {audio} does not exist.")
    finish.params["audio"] = f"source/{path.name}"
    return finish, {f"source/{path.name}": path}


def cmd_run(args) -> None:
    env = dict(pair.partition("=")[::2] for pair in args.env)
    run = run_command(
        args.project,
        args.words,
        flavor=args.flavor,
        workers=args.workers,
        timeout=args.timeout,
        files=args.files,
        env=env,
        image=args.image,
        max_usd=args.max_usd,
        typed=args.typed,
        on_progress=say,
    )
    follow_command(args, run)


def cmd_assemble(args) -> None:
    run = assemble(
        args.project or Path(args.frames[0].rstrip("/")).name,
        args.frames,
        fps=args.fps,
        audio=args.audio,
        flavor=args.flavor,
        crf=args.crf,
        timeout=args.timeout,
        typed=args.typed,
        on_progress=say,
    )
    follow_command(args, run)


def follow_command(args, run: Run) -> None:
    """The end of `run` and `assemble`."""
    if args.detach:
        text = f"{run.url}\nFollow: hf scene status {run.project} {run.id}\nStop:     hf scene stop {run.id}"
        emit(args, {"project": run.project, **run.meta}, text)
        return
    run.wait(say)
    files = [str(path) for path in run.download(args.out)] if args.out else []
    emit(args, {**run.meta, "outputs": run.outputs(), "downloaded": files}, "\n".join([summary(run), *files]))


def cmd_estimate(args) -> None:
    job = make_job(args)
    flavors = args.probe.split(",") if args.probe else None
    store, goal = Store(), make_goal(args)
    try:
        result = estimate(
            job,
            goal,
            flavors=flavors,
            samples=args.samples_per_shot,
            quick=args.quick,
            keep_frames=args.keep_frames,
            store=store,
            on_progress=say,
        )
    except AllRendered as done:  # this size is finished: what would the others cost?
        sizes = by_size(done.shots, job, goal, store)
        text = "\n\n".join([str(done)] + [table(sizes)] * bool(sizes))
        emit(args, {"rendered": True, "sizes": [size.to_dict() for size in sizes]}, text)
        return
    sizes = by_size(result.shots, job, goal, store, quick=args.quick)
    data = {**result.to_dict(), "sizes": [size.to_dict() for size in sizes]}
    if args.json:
        print(json.dumps(data, indent=1))
        return
    plan = result.plan
    for name, flavors_ in result.details.items():
        for flavor, probe in flavors_.items():
            print(
                f"{name} on {flavor}: {probe['mean_seconds']:.2f}s/frame (+-{probe['error']:.0%}, "
                f"{len(probe['frames'])} frames), load {probe['load']:.1f}s, first frame +{probe['first_overhead']:.1f}s, "
                f"{probe['vram_mb'] / 1024:.1f} GB VRAM. Half size: x{probe['half_size_ratio']:.2f} time, "
                f"half samples: x{probe['half_samples_ratio']:.2f}"
            )
    print()
    print(option_table(plan.options, plan.choice))
    print()
    if sizes:
        print(table(sizes), end="\n\n")
    for note in plan.notes:
        print(f"Note: {note}")
    print(f"{plan.verdict} ({plan.goal}): {plan.choice.text}. {plan.why}")
    print(result.quote)
    if result.probes:
        print(f"This probe cost ${data['probe_cost_usd']:.3f}; its frames are kept for the render.")


def cmd_bake(args) -> None:
    [scene] = args.scenes if len(args.scenes) == 1 else [None]
    if not scene:
        raise UserError("Give one file: a .py with bake(ctx), or a .blend with physics.")
    job = make_job(args)
    shot = job.shots[0]
    result = bake(
        shot,
        args.project or shot.name,
        out=args.out,
        settings=job.settings,
        flavor=args.flavor,
        timeout=args.timeout,
        force=args.force,
        on_progress=say,
    )
    for line in result.log:
        say(f"| {line}")
    text = "\n".join(f"{path}  ({size / 1e6:.1f} MB)" for path, size in result.files.items())
    text += "\nReused, nothing to pay." if result.reused else f"\n{duration(result.time_s)}, ${result.cost_usd:.4f}"
    if shot.is_python:
        text += f"\nNext: hf scene still SCENE.py --assets {result.out}"
    else:
        text += f"\nNext: hf scene still {next(iter(result.files))}"
    emit(args, result.to_dict(), text)


def option_table(options: list[Option], choice: Option, rows: int = 12) -> str:
    """The Pareto front (thinned out), with the choice."""
    front = sorted((o for o in options if o.pareto or o is choice), key=lambda o: o.time_p50)
    if len(front) > rows:
        step = (len(front) - 1) / (rows - 1)
        kept = {round(i * step) for i in range(rows)} | {front.index(choice)}
        front = [option for index, option in enumerate(front) if index in kept]
    wide = max(22, *(len(o.text) + 1 for o in front))
    lines = [f"  {'fleet':{wide}}{'time':>10}{'usually<':>9}{'price':>11}{'usually<':>9}   speed"]
    for o in front:
        mark = "->" if o is choice else "  "
        lines.append(
            f"{mark}{o.text:{wide}}{duration(o.time_p50):>10}{duration(o.time_p90):>9}{o.price:>10.3f}${o.cost_p90:>8.3f}$   "
            + ("measured" if o.measured else "extrapolated")
        )
    return "\n".join(lines)


def cmd_render(args) -> None:
    store = Store()
    finish, files = make_finish(args.finish)
    if args.audio and args.finish not in ("video", "loop"):
        raise UserError("--audio is for the built-in video: your own finish step adds its sound itself.")
    finish, sound = with_audio(side_by_side(finish, args), args.audio)
    if args.workers and not args.flavor:
        args.flavor = default_flavor(store)
    explicit = args.flavor and (args.workers or ":" in args.flavor)
    job = make_job(
        args,
        fleet=parse_fleet(args.flavor, args.workers) if explicit else None,
        finish=finish,
        files=files | sound,
        publish="film",
        slug=args.name or "",
        timeout=args.timeout,
        queue_timeout=args.queue_timeout,
        max_attempts=args.max_attempts,
        allow_cpu=args.allow_cpu,
        command=args.typed,
    )
    job.validate()
    options = {"max_usd": args.max_usd, "force": args.force, "keep_frames": args.keep_frames, "on_progress": say}
    shots, option, cap = prepare(job, store, make_goal(args), flavor=None if explicit else args.flavor, **options)
    run = render(job, detach=args.detach, store=store, shots=shots, estimate=option, max_usd=cap, on_progress=say)
    if args.detach:
        text = (
            "\n".join([run.url, *frames_text(run)])
            + f"\nFollow: hf scene status {run.project} {run.id}\nStop:     hf scene stop {run.id}"
        )
        emit(args, {"project": run.project, **run.meta}, text)
        return
    downloaded = [str(path) for path in run.download(args.out)] if args.out else []
    if args.frames_out:
        frames = run.download_frames(args.frames_out)
        downloaded += map(str, frames)
        say(f"{len(frames)} frames in {args.frames_out}")
    sizes = after_render(job, make_goal(args), store)
    lines = next_step(sizes, lambda size: f"the same command with --size {size.width}x{size.height}")
    data = {"outputs": run.outputs(), "frames": run.frame_folders(), "downloaded": downloaded}
    emit(
        args,
        {**run.meta, **data, "larger": [size.to_dict() for size in sizes]},
        "\n".join([summary(run), *lines]),
    )
    point_to_studio(args, store.bucket, run.project, for_agents=True)


def summary(run: Run, links: bool = True) -> str:
    """What a finished run gave, and how good its estimate was."""
    actual = run.meta["actual"]
    lines = []
    if actual["status"] != "done":
        lines.append(f"{run.project} {run.id}: {actual['status']}, ${actual['cost_usd']:.3f}")
        lines += [actual["error"]] if actual["error"] else []
        if command := run.meta.get("command"):
            lines.append(f"Go on, finished frames are reused: {command}")
        return "\n".join([*lines, *frames_text(run)])
    result = actual["result"] or {}
    lines += [actual["quote"]] if actual["quote"] else []
    if result.get("video"):
        lines.append(f"{run.url}/out/{result['video']}")
        lines += [f"Link for the user: {link}" for link in run.links() if links]
    if check := result.get("check"):
        fine = f"{check['frames']} frames, {check['fps']:g} fps, {check['duration']}s, {check['size_mb']} MB"
        lines.append(
            f"Delivery check: ok, {fine}"
            if check["ok"]
            else f"Delivery check: LOOK AT IT: {'; '.join(check['problems'])}"
        )
    lines += [f"WARNING: {warning}" for warning in result.get("warnings", [])]
    if found := result.get("made_of"):
        lines += [f"Made of ({made_of.FILE}, and inside of the video):", *made_of.table(found)]
    if seam := result.get("seam"):
        lines.append(f"Loop: the step from the last frame to the first is {seam['ratio']} x its neighbours")
    if planned := run.meta.get("estimate"):
        lines.append(
            f"Estimate was {duration(planned['time_p50'])} (usually under {duration(planned['time_p90'])}), "
            f"${max(planned['cost_p50'], planned.get('cost_mean', 0)):.3f} (usually under ${planned['cost_p90']:.3f}); actual {duration(actual['time_s'])}, "
            f"${actual['cost_usd']:.3f}"
        )
    return "\n".join([*lines, *frames_text(run)])


def frames_text(run: Run) -> list[str]:
    """Where the frames are, and how to get them."""
    if run.meta.get("kind") in MAKES:
        return []  # its files are in assets/ or audio/
    if run.meta.get("kind") in ("run", "assemble"):
        return [f"Files: {run.url}/out"]
    folders = run.frame_folders()
    if len(folders) > 1:
        root = run.store.url(f"{run.project}/shots")
        return [f"Frames: {root}/<shot>/frames, all of them: hf scene frames {run.project} {run.id} --out DIR"]
    return [f"Frames: {url}\nGet them: hf buckets sync {url} DIR" for url in folders.values()]


def cmd_frames(args) -> None:
    run = Run.open(Store(), project_name(args.project), args.run_id)
    folders = run.frame_folders()
    files = [str(path) for path in run.download_frames(args.out)] if args.out else []
    text = f"{len(files)} frames in {args.out}" if args.out else "\n".join(f"{n}: {url}" for n, url in folders.items())
    emit(args, {"project": run.project, "run": run.id, "frames": folders, "downloaded": files}, text)


def cmd_status(args) -> int:
    if args.named:  # then the first word, if any, is a run
        if args.run_id:
            raise UserError(f"Two projects: {args.project} and --project {args.named}. Give one.")
        args.project, args.run_id = args.named, args.project
    store = Store()
    if not args.project:
        active, mine = jobs_api.list_jobs(store.api, active=True), jobs_api.extra_labels()
        ours = [job for job in active if mine.items() <= job.labels.items()]
        runs = defaultdict(list)
        for job in ours:  # a Job started by hand has no project nor run
            runs[(job.labels.get("project") or job.labels.get("group", "(no project)"), job.labels.get("run") or f"job {job.id}")].append(job)
        data = [{"project": p, "run": r, "jobs": [_job_dict(j) for j in js]} for (p, r), js in runs.items()]
        lines = [f"{d['project']} {d['run']}: {len(d['jobs'])} active job(s)" for d in data]
        lines = lines or ["Nothing is running. See: hf scene projects"]
        if others := len(active) - len(ours):
            lines.append(f"({others} more job(s) of this account without your HF_SCENE_LABELS)")
        elif ours and not mine:
            lines.append("These are all jobs of this account, those of other agents too: stop only runs that you started.")
        emit(args, data, "\n".join(lines))
        return 0
    run = Run.open(store, project_name(args.project), args.run_id)
    if args.wait:
        run.wait(say)
    state = run.state()
    actual = run.finalize(state)
    if not actual and state and state["status"] in ("done", "failed", "stopped"):
        # ended a moment ago, or detached: remove what is still queued
        run._clean_up()
        actual = run.finalize(state)
    data = {**run.meta, "status": actual["status"] if actual else "running", "state": state}
    emit(args, data, summary(run) if actual else f"{run.project} {run.id}: {progress_line(state, run.meta)}")
    return 1 if actual and actual["status"] == "failed" else 0


def _job_dict(job) -> dict:
    return {
        "id": job.id,
        "flavor": str(job.flavor),
        "role": (job.labels or {}).get("role"),
        "stage": str(job.status.stage),
        "seconds": round(jobs_api.seconds(job)),
        "url": job.url,
    }


def cmd_stop(args) -> None:
    store = Store()
    if not args.run_id and not args.all:
        raise UserError("Which run? Give its id, or --all. See: hf scene status")
    active = jobs_api.list_jobs(store.api, active=True, **jobs_api.extra_labels())
    names = {(job.labels or {}).get("run", "") for job in active}
    chosen = names if args.all else _one_run(args.run_id, names)
    ours = [job for job in active if (job.labels or {}).get("run", "") in chosen]
    stopped = jobs_api.cancel(store.api, ours)
    text = f"Stopped {len(stopped)} job(s). Finished frames are kept." if stopped else "Nothing to stop."
    emit(args, [_job_dict(job) for job in stopped], text)


def _one_run(wanted: str, names: set[str]) -> set[str]:
    """The only active run with that id, or with that text in its id. Never several: they would all be cancelled."""
    found = {wanted} & names or {name for name in names if wanted in name}
    if len(found) == 1:
        return found
    if found:
        raise UserError(f"{wanted!r} is in the id of {len(found)} active runs, give one: {', '.join(sorted(found))}")
    hint = f"Active: {', '.join(sorted(names))}" if names else "Nothing is running."
    raise UserError(f"No active run with {wanted!r} in its id, nothing was stopped. {hint}")


def cmd_costs(args) -> None:
    """From the Jobs API and, when the token may read them, the billing records."""
    store = Store()
    prices, billed = jobs_api.prices(store.api), jobs_api.billed(store.api)
    filters = {"project": project_name(args.project)} if args.project else {}
    groups: dict[tuple, dict] = {}
    for job in jobs_api.list_jobs(store.api, **filters):
        labels = job.labels or {}
        key = (labels.get("project", "(none)"), labels.get("run", "(none)") if args.project else "")
        group = groups.setdefault(key, {"jobs": 0, "minutes": 0.0, "usd": 0.0, "from_billing": 0})
        group["jobs"] += 1
        group["minutes"] += jobs_api.seconds(job) / 60
        group["usd"] += billed.get(job.id, jobs_api.cost(job, prices))
        group["from_billing"] += job.id in billed
    if args.project and not groups and filters["project"] not in (known := store.projects()):
        raise UserError(f"No jobs of a project named {filters['project']}. Projects: {', '.join(known) or 'none yet'}")
    rows = [
        {"project": p, **({"run": r} if r else {}), **{k: round(v, 4) for k, v in g.items()}}
        for (p, r), g in groups.items()
    ]
    lines = [
        f"{r.get('run', r['project']):48}{r['jobs']:>5} jobs{r['minutes']:>9.1f} min{r['usd']:>9.3f}$" for r in rows
    ]
    total = sum(row["usd"] for row in rows)
    lines.append(f"{'total':48}{sum(r['jobs'] for r in rows):>5} jobs{'':13}{total:>9.3f}$")
    emit(args, {"rows": rows, "total_usd": round(total, 4)}, "\n".join(lines))
    point_to_studio(args, store.bucket, filters.get("project", ""))


def cmd_clean(args) -> int:
    """Rules: cleanup.py. Films, sources and records stay, whatever the level."""
    store = Store()
    project = project_name(args.project)

    def active() -> set[str]:
        jobs = jobs_api.list_jobs(store.api, active=True, project=project)
        return {(job.labels or {}).get("run", "") for job in jobs}

    def confirm(report: dict) -> bool:
        if args.dry_run or args.yes:
            return not args.dry_run
        say(cleanup_text(report))
        if not sys.stdin.isatty():
            raise UserError("Nothing was deleted. This cannot be undone: ask the user, then add --yes.")
        print(f"This cannot be undone. Type {project} to delete: ", end="", file=sys.stderr, flush=True)
        return input().strip() == project

    report = cleanup.clean(store, project, args.level, tuple(args.also), active, confirm, say)
    emit(args, report, cleanup_text(report))
    return 1 if report["refused"] or (report["deleted"] or {}).get("left") else 0


def cleanup_text(report: dict) -> str:
    size = lambda count: f"{count / 1e9:.2f} GB" if count >= 1e8 else f"{count / 1e6:.1f} MB"  # noqa: E731
    if report["refused"]:
        return f"{report['project']}: refused. " + " ".join(report["refused"])
    if done := report["deleted"]:
        left = f" {done['left']} are still there: run it again." if done["left"] else ""
        return f"{report['project']}: {done['files']} files deleted, {size(done['bytes'])} freed.{left}"
    lines = [f"{report['project']}, level {report['level']}: {report['files']} files, {size(report['bytes'])} of "
             f"{size(report['project_bytes'])}"]  # fmt: skip
    rows = sorted(report["delete"].items(), key=lambda row: -row[1]["bytes"])
    lines += [f"  {size(row['bytes']):>10}  {row['files']:>6} files  {cleanup.WORDS[name]}" for name, row in rows]
    if "frames_current" in report["delete"]:
        usd = report["render_again_usd"]
        price = "an unknown price" if usd is None else f"about ${usd:.2f}"
        lines.append(
            f"Then any change of a film, even a title, or of a picture, renders its frames again: {price}, from the recorded times."
        )
    lines += [f"Note: {note}" for note in report["notes"]]
    lines.append(
        f"Kept: the films and pictures of {len(report['films_kept'])} run(s), all sources, records, audio and assets."
    )
    return "\n".join(lines)


def cmd_hardware(args) -> None:
    found = hardware.flavors(Store().api)
    rows = [{**vars(f), "price_per_hour": round(f.price * 60, 2)} for f in found.values()]
    lines = [
        f"{'flavor':15}{'GPU':20}{'VRAM':>6}{'$/hour':>8}{'cycles':>8}{'eevee':>7}  speed is     {'start at once':16}availability"
    ]
    for f in found.values():
        lines.append(
            f"{f.name:15}{f.gpu:20}{f.vram_gb:>4.0f}GB{f.price * 60:>8.2f}{f.speed['cycles']:>8.2f}{f.speed['eevee']:>7.2f}"
            f"  {f.source:13}{f'about {f.supply:g}':16}{f.availability}"
        )
    lines.append(f"Speeds are relative to {hardware.data()['reference']}, data of {hardware.data()['updated']}.")
    emit(args, rows, "\n".join(lines))


def cmd_projects(args) -> None:
    store = Store()
    if args.project:
        runs = list_runs(store, project_name(args.project))
        lines = []
        for meta in runs:
            actual = meta.get("actual") or {}
            cost = f"${actual['cost_usd']:.3f}" if actual else ""
            lines.append(f"{meta['run']:46}{meta['kind']:10}{actual.get('status', 'running?'):9}{cost}")
        emit(args, runs, "\n".join(lines) or "No runs.")
        if runs:
            point_to_studio(args, store.bucket, project_name(args.project))
        return
    names = store.projects()
    emit(args, names, "\n".join(names) or "No projects yet. Create one: hf scene init my-video")
    if names:
        point_to_studio(args, store.bucket)


# ---- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hf scene",
        description="See it before you build it: Blender pictures and films on Hugging Face Jobs, with the price known before you pay. "
        "Typical use: init, then image for finished pictures; still, draft, estimate, render for a video. A film is a folder with film.toml: "
        "several shots, text, sound.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name: str, function, help: str):
        sub = commands.add_parser(name, help=help, description=help)
        sub.set_defaults(run=function)
        if name in ON_FILM:
            sub.epilog = f"A film, a folder with film.toml, has other options: hf scene {name} my-film --help"
        return sub

    sub = command("init", cmd_init, "A starter scene and your bucket. With --film: a small film that renders as it is, to adapt")
    sub.add_argument("project", nargs="?", help="folder to create, and name of the project")
    sub.add_argument("--film", action="store_true", help="several shots, transitions, text, sound: a folder with film.toml")
    sub.add_argument("--dir", help="local folder of the starter scene (default: the project name)")
    sub.add_argument("--description", help="one sentence for PROJECT.md")
    sub.add_argument("--json", action="store_true")

    sub = command("doctor", cmd_doctor, "Check login, bucket, image and access to Jobs")
    sub.add_argument("--run-job", action="store_true", help="also run a tiny job in the image")
    sub.add_argument("--json", action="store_true")

    sub = command("still", cmd_still, "A quick look: a few frames of a scene, or moments of a film")
    add_scene_arguments(sub)
    sub.add_argument("--at", help="frames, like 1,60,120 (default: the first)")
    sub.add_argument("--scale", type=int, help="percent of the resolution, like 50")
    sub.add_argument("--max-size", type=int, default=1600, help="longest side of the JPG")
    sub.add_argument("--flavor", help=f"GPU (default: first available of {', '.join(DEFAULT_FLAVORS)})")
    sub.add_argument(
        "--workers", type=int, help="number of GPU jobs (default: from the number of frames and their weight)"
    )
    sub.add_argument("--out", help="local folder (default: hf-scene-out)")

    add_image_command(command)
    add_generate_commands(commands)

    sub = command("draft", cmd_draft, "The whole video or film early: small and raw, in a minute, for a few cents")
    add_scene_arguments(sub, quality=False)
    add_draft_arguments(sub, draft.choice()["resolution"], draft.choice()["fps"])
    sub.add_argument("--audio", help="sound file, cut at the end of the video")
    sub.add_argument(
        "--source-fps", type=int, help="frames per second of the scene (default: 24 for a .py, about 30 for a .blend)"
    )

    sub = command("bake", cmd_bake, "Run a simulation once on a CPU job, and keep the result for all workers")
    sub.add_argument("scenes", nargs="*", metavar="FILE", help=".py with bake(ctx), or a .blend with physics")
    sub.add_argument("--project", help="folder in your bucket (default: name of the file)")
    sub.add_argument("--frames", help="range, like 1-240, available as ctx.frame_start and ctx.frame_end")
    sub.add_argument("--fps", type=int)
    sub.add_argument(
        "--assets", nargs="+", default=[], help="files or folders that the file needs, remembered (none: forget them)"
    )
    sub.add_argument("--params", default="{}", help="JSON object, available as ctx.params")
    sub.add_argument("--flavor", default="cpu-upgrade", help="CPU job to use (default: cpu-upgrade)")
    sub.add_argument("--timeout", type=duration_argument, default="1h", help="hard limit of the job")
    sub.add_argument("--force", action="store_true", help="bake again, even if nothing changed")
    sub.add_argument("--out", help="local folder of the result (default: bakes/<name> next to the file)")
    sub.add_argument("--json", action="store_true", help="machine-readable output")
    sub.set_defaults(
        size=None, engine=None, samples=None, noise_threshold=None, denoiser=None, format=None, color_depth=None
    )
    sub.set_defaults(camera=None, scene=None)

    sub = command("estimate", cmd_estimate, "Time and price before you pay: measures a few frames of a scene or film")
    add_scene_arguments(sub)
    add_goal_arguments(sub)
    sub.add_argument("--probe", help="GPU(s) to measure on, like l4x1,a10g-small (default: one inexpensive GPU)")
    sub.add_argument("--samples-per-shot", type=int, default=5, help="frames to measure in each scene")
    sub.add_argument("--quick", action="store_true", help="rough rule of thumb, no job")
    add_frames_arguments(sub)

    sub = command("render", cmd_render, "The finished video of a scene or film")
    add_scene_arguments(sub)
    add_goal_arguments(sub)
    sub.add_argument("--flavor", help="GPU, or a mixed fleet like l4x1:6,t4-small:4 (default: from the estimate)")
    sub.add_argument("--workers", type=int, help="number of GPU jobs (default: from the estimate)")
    sub.add_argument(
        "--max-usd",
        type=float,
        help="for this run, with what it measures first: refuse to start above this price, stop before it is crossed. A "
        "run that you launch again has a new cap",
    )
    sub.add_argument(
        "--force", action="store_true", help="with --max-usd: do not measure first what changed since the estimate"
    )
    add_frames_arguments(sub)
    sub.add_argument("--detach", action="store_true", help="return once the jobs are started")
    sub.add_argument("--audio", help="sound file for the video, cut at its end")
    sub.add_argument("--out", help="download the results into this folder")
    sub.add_argument("--frames-out", help="download the frames into this folder")
    sub.add_argument("--name", help="readable part of the run id")
    sub.add_argument(
        "--finish",
        default="video",
        help="video, loop (checks the seam, adds a WebP), none, or your own: FILE.py:FUNCTION",
    )
    sub.add_argument(
        "--timeout",
        type=duration_argument,
        help="hard limit of each job (default: 3 times the estimate, at least 20m; else 1h)",
    )
    sub.add_argument(
        "--queue-timeout", type=duration_argument, default="5m", help="give up on a GPU after that time in the queue"
    )
    sub.add_argument("--max-attempts", type=int, default=3, help="per frame")
    sub.add_argument("--allow-cpu", action="store_true", help="accept to render on CPU, much slower")

    add_film_commands(command)

    sub = command(
        "run", cmd_run, "Your own command in jobs, with the project folder at /project: seen by status, stop, costs"
    )
    sub.add_argument("project", help="folder in your bucket")
    sub.add_argument("--flavor", required=True, help="hardware, see hf scene hardware")
    sub.add_argument("--timeout", type=duration_argument, required=True, help="hard limit of each job, like 20m")
    sub.add_argument(
        "--workers", type=int, default=1, help="so many jobs, each with WORKER=0, 1... and WORKERS in its environment"
    )
    sub.add_argument("--files", nargs="+", default=[], help="files or folders to send: the command starts next to them")
    sub.add_argument("--env", action="append", default=[], metavar="NAME=VALUE")
    sub.add_argument("--image", help="Docker image (default: the one of hf-scene, with Blender and ffmpeg)")
    sub.add_argument(
        "--max-usd", type=float, help="refuse to start when the jobs could cost more, all running until --timeout"
    )
    sub.add_argument("--detach", action="store_true", help="return once the jobs are started")
    sub.add_argument("--out", help="download what the jobs wrote in $OUT into this folder")
    sub.add_argument("--json", action="store_true")

    sub = command("assemble", cmd_assemble, "A video from frames made elsewhere, with a sound file, in one CPU job")
    sub.add_argument(
        "frames", nargs="+", help="folder of PNG or JPG, here or hf://buckets/...; several: one after the other"
    )
    sub.add_argument("--fps", type=float, required=True)
    sub.add_argument("--audio", help="sound file, here or hf://buckets/..., cut at the end of the video")
    sub.add_argument("--project", help="folder in your bucket (default: name of the first folder)")
    sub.add_argument(
        "--flavor", default=jobs_api.COORDINATOR_FLAVOR, help=f"CPU (default {jobs_api.COORDINATOR_FLAVOR})"
    )
    sub.add_argument("--crf", type=int, default=16, help="quality of H.264: lower is better and larger (default 16)")
    sub.add_argument("--timeout", type=duration_argument, default="1h")
    sub.add_argument("--detach", action="store_true", help="return once the job is started")
    sub.add_argument("--out", help="download the results into this folder")
    sub.add_argument("--json", action="store_true")

    sub = command(
        "status", cmd_status, "Progress of a run (default: the latest of the project; no project: active jobs)"
    )
    sub.add_argument("project", nargs="?")
    sub.add_argument("run_id", nargs="?")
    sub.add_argument("--project", dest="named", metavar="PROJECT", help="the same, as the other commands write it")
    sub.add_argument("--wait", action="store_true", help="follow it until it ends")
    sub.add_argument("--json", action="store_true")

    sub = command("frames", cmd_frames, "Where the frames of a run are; --out downloads them")
    sub.add_argument("project")
    sub.add_argument("run_id", nargs="?", help="default: the latest")
    sub.add_argument("--out", help="local folder")
    sub.add_argument("--json", action="store_true")

    sub = command("stop", cmd_stop, "Cancel the jobs of a run (never touches other jobs of your account)")
    sub.add_argument("run_id", nargs="?")
    sub.add_argument("--all", action="store_true", help="every hf-scene job")
    sub.add_argument("--json", action="store_true")

    sub = command("costs", cmd_costs, "Real spend per project, or per run of a project")
    sub.add_argument("project", nargs="?")
    sub.add_argument("--json", action="store_true")

    sub = command(
        "clean", cmd_clean, "Delete what a finished project no longer needs. Films, pictures and sources always stay"
    )
    sub.add_argument("project")
    sub.add_argument(
        "--level",
        choices=list(cleanup.LEVELS),
        default="tidy",
        help="tidy: tests and copies of our code; versions: also the frames of older versions of the shots; films: also the frames of the "
        "films, which a later change would render again (default: tidy)",
    )
    sub.add_argument(
        "--also",
        action="append",
        default=[],
        choices=cleanup.EXTRAS,
        help="something that no level deletes, by its name",
    )
    sub.add_argument("--dry-run", action="store_true", help="only say what would go")
    sub.add_argument("--yes", action="store_true", help="do not ask")
    sub.add_argument("--json", action="store_true")

    sub = command("hardware", cmd_hardware, "GPU types: price, speed, availability")
    sub.add_argument("--json", action="store_true")

    sub = command("projects", cmd_projects, "Your projects, or the runs of one")
    sub.add_argument("project", nargs="?")
    sub.add_argument("--json", action="store_true")
    return parser


if __name__ == "__main__":
    sys.exit(main())
