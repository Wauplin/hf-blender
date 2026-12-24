"""The finish step of `hf blender estimate`: chooses which frames to render, and turns their times into measurements.

Shots that resemble each other (the same script with other params, or the same shot in another format) are not all
measured in full. The first one is; the others follow it: a few of their frames say how many times heavier they are.
"""

import json
import math
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import mean, median

from ..planner import frame_curve, sample_frames, worst_gap
from .finish import FinishContext, contact_sheet

LIGHT_SECONDS = 2.0  # below this time per frame, try several Blender processes at once
GOOD_ERROR = 0.05  # relative standard error of the mean frame time that we are happy with
# Where followers are measured in their range. The first frame warms up: rendered and kept, but its time says nothing.
PLACES = {"twin": (0.25, 0.7), "relative": (0.1, 0.4, 0.8)}
RELATIVE_ERROR = {"twin": 0.04, "relative": 0.10}  # added to the error of the shot that they follow
OVERHEADS = ("first_overhead", "half_size_ratio", "half_samples_ratio")
LARGEST_SPREAD = 1.3  # when the frames of a follower disagree by more than that, it is measured by itself


def measure(context: FinishContext) -> dict:
    """`{"shots": {name: measurement}}`.

    Params: `samples` per shot (up to twice as many when frame times vary), `follow` {shot: {"kind": "twin" or
    "relative", "leader": a shot of this run, or "known": a measurement made before}}.
    """
    follow = context.params.get("follow", {})
    shots: dict[str, dict] = {}

    def one(shot: str) -> None:
        if shot in follow:
            leader = follow[shot].get("known") or shots[follow[shot]["leader"]]
            shots[shot] = _follow(context, shot, leader, follow[shot]["kind"])
        else:
            shots[shot] = _measure_shot(context, shot)
        # at once and from here: nothing is lost when the laptop that waits for the estimate is closed
        place = context.place(shot)
        [key] = [entry["key"] for entry in context.job["shots"] if entry["name"] == shot]
        path = context.project_folder / "shots" / key / "probe.json"
        flavor = place.pop("flavor")
        add(path, flavor, {**shots[shot], **place, "run": context.job["run"]})

    with ThreadPoolExecutor(
        context.job["options"]["workers"]
    ) as pool:  # one shot at a time per worker, to load it once
        list(pool.map(one, [shot for shot in context.shots if shot not in follow]))
        list(pool.map(one, [shot for shot in context.shots if shot in follow]))
    paths = [context.frame(shot, int(n)) for shot in context.shots for n in shots[shot]["frames"]]
    contact_sheet(paths[:24], context.out / "contact.jpg")
    return {"shots": shots, "contact": "contact.jpg"}


def slowdowns(timings: dict[int, dict]) -> dict[int, float]:
    """{processes on the GPU: how much longer a frame takes than with one}, when a render tried both."""
    groups = defaultdict(list)
    for timing in timings.values():
        if not timing["first"]:
            groups[timing.get("procs", 1)].append(timing["seconds"])
    if len(groups[1]) < 3:
        return {}
    return {
        procs: max(1.0, median(times) / median(groups[1]))
        for procs, times in groups.items()
        if procs > 1 and len(times) >= 3
    }


def from_render(
    timings: dict[int, dict], span: tuple[int, int], samples: int = 12, slower: dict[int, float] | None = None
) -> dict | None:
    """The same measurement out of a normal render: the price of the next one, without a probe.

    `slower`: see `slowdowns`, from this shot or another one of the run. Brings shared frames back to one process.
    """
    slower = {1: 1.0} | (slower or {})
    steady = {f: t for f, t in timings.items() if not t["first"] and t.get("procs", 1) in slower}
    if len(steady) < 5:
        return None
    seconds = {frame: timing["seconds"] / slower[timing.get("procs", 1)] for frame, timing in steady.items()}
    most = max(timing.get("procs", 1) for timing in steady.values())
    best = max(slower, key=lambda procs: procs / slower[procs])
    average = mean(seconds.values())
    warm_up = [timing["seconds"] - average for timing in timings.values() if timing["first"]]
    kept = sorted(seconds)[:: math.ceil(len(seconds) / samples)]
    return {
        "range": list(span),
        "frames": {str(frame): seconds[frame] for frame in kept},
        "mean_seconds": round(average, 4),
        "error": 0.03 if most == 1 else 0.12,
        "first_overhead": round(max(0.0, median(warm_up)), 3) if warm_up else 0.0,
        "half_size_ratio": 0.5,  # not measured: between a frame made of GPU work and one made of scene update
        "half_samples_ratio": 0.6,
        "vram_mb": round(max(timing["vram_mb"] / timing.get("procs", 1) for timing in steady.values())),
        "ram_mb": max(timing["ram_mb"] for timing in steady.values()),
        "cpu_seconds": round(median(timing["cpu_seconds"] for timing in steady.values()), 2),
        "trial": {"procs": best, "gain": round(best / slower[best], 2)} if most > 1 else None,
        "from_render": True,
    }


def add(path: Path, flavor: str, measured: dict) -> None:
    try:
        known = json.loads(path.read_text())
    except (OSError, ValueError):
        known = {"flavors": {}}
    known["flavors"][flavor] = {**measured, "date": time.strftime("%Y-%m-%d")}
    path.write_text(json.dumps(known, indent=1))


def _range(context: FinishContext, shot: str) -> tuple[int, int]:
    first, last = context.info(shot)["frames"]
    [wanted] = [entry.get("only") for entry in context.job["shots"] if entry["name"] == shot]
    # a film shot may have a range far wider than what it shows: measure only what will be rendered
    return (wanted[0], wanted[-1]) if wanted else (first, last)


def _measure_shot(context: FinishContext, shot: str, leader: dict | None = None) -> dict:
    """`leader`: what is not measured on a follower comes from there."""
    first, last = _range(context, shot)
    count = context.params["samples"]
    _render(context, shot, sample_frames(first, last, count))
    while True:
        timings = context.timings(shot)
        steady = [frame for frame, timing in timings.items() if not timing["first"] or "first_seconds" in timing]
        seconds = {frame: timings[frame]["seconds"] for frame in steady or timings}
        average, error = frame_curve(seconds, first, last)
        extra = worst_gap(seconds)
        if error <= GOOD_ERROR or len(seconds) >= 2 * count or extra is None:
            break
        context.log(f"{shot}: frame times vary (error {error:.0%}), adding frame {extra}")
        _render(context, shot, [extra])
    trial = None
    if average < LIGHT_SECONDS:
        frames = sample_frames(0, len(seconds) - 1, 5)
        frames = [sorted(seconds)[index] for index in frames]
        trial = context.trial(shot, frames)
        alone = mean(seconds[frame] for frame in frames)
        trial["gain"] = round(trial["procs"] * alone / trial["seconds"], 2) if "seconds" in trial else 1.0
        context.log(f"{shot}: {trial['procs']} processes on the GPU give {trial['gain']} times the frames per second")
    # the first frame of a worker was rendered four times, see Worker.explore
    start = next((timing for timing in timings.values() if "first_seconds" in timing), None)
    return {
        "range": [first, last],
        "frames": {str(frame): value for frame, value in sorted(seconds.items())},
        "mean_seconds": round(average, 4),
        "error": round(error, 4),
        **(_overheads(start) if start else {key: leader[key] for key in OVERHEADS}),
        "vram_mb": max(timing["vram_mb"] for timing in timings.values()),
        "ram_mb": max(timing["ram_mb"] for timing in timings.values()),
        "cpu_seconds": round(median(timing["cpu_seconds"] for timing in timings.values()), 2),
        "trial": trial,
    }


def _overheads(start: dict) -> dict:
    return {
        "first_overhead": round(max(0.0, start["first_seconds"] - start["seconds"]), 3),
        "half_size_ratio": round(start["half_size_seconds"] / start["seconds"], 3),
        "half_samples_ratio": round(start["half_samples_seconds"] / start["seconds"], 3),
    }


def _follow(context: FinishContext, shot: str, leader: dict, kind: str) -> dict:
    """Two or three frames, compared with the same moments of the shot that this one resembles."""
    first, last = _range(context, shot)
    frames = [first + round(place * (last - first)) for place in PLACES[kind]]
    if len(set(frames)) < len(frames):
        return _measure_shot(context, shot, leader)
    for frame in frames:  # one after the other: the first one has to come first
        _render(context, shot, [frame])
    timings = context.timings(shot)
    seconds = {frame: timings[frame]["seconds"] for frame in frames[1:]}
    ratios = [seconds[frame] / at(leader, (frame - first) / max(1, last - first)) for frame in seconds]
    if max(ratios) > LARGEST_SPREAD * min(ratios):
        context.log(f"{shot}: unlike the shot it follows ({min(ratios):.2f} to {max(ratios):.2f} times), measuring it")
        return _measure_shot(context, shot, leader)
    ratio = mean(ratios)
    error = math.hypot(leader["error"], RELATIVE_ERROR[kind], (max(ratios) / min(ratios) - 1) / 2)
    context.log(f"{shot}: {ratio:.2f} times the frames of the shot it follows")
    return {
        **{key: leader[key] for key in (*OVERHEADS, "trial")},
        "range": [first, last],
        "frames": {str(frame): value for frame, value in seconds.items()},
        "mean_seconds": round(leader["mean_seconds"] * ratio, 4),
        "error": round(error, 4),
        "vram_mb": max(leader["vram_mb"], *(timing["vram_mb"] for timing in timings.values())),
        "ram_mb": max(leader.get("ram_mb", 0), *(timing["ram_mb"] for timing in timings.values())),
        "cpu_seconds": round(median(timings[frame]["cpu_seconds"] for frame in seconds), 2),
        "follows": True,
    }


def at(measured: dict, place: float) -> float:
    """Seconds per frame at a place (0..1) of a measured shot, between its samples."""
    first, last = measured["range"]
    seconds = {int(frame): value for frame, value in measured["frames"].items()}
    frame = round(first + place * (last - first))
    return frame_curve(seconds, frame, frame)[0]


def _render(context: FinishContext, shot: str, frames: list[int]) -> None:
    context.request(shot, frames)
    for frame in frames:
        context.frame(shot, frame)
