"""The finish step of `hf blender estimate`: chooses which frames to render, and turns their times into measurements."""

from concurrent.futures import ThreadPoolExecutor

from ..planner import frame_curve, sample_frames, worst_gap
from .finish import FinishContext, contact_sheet

GOOD_ERROR = 0.05  # relative standard error of the mean frame time that we are happy with


def measure(context: FinishContext) -> dict:
    """`{"shots": {name: measurement}}`. Params: `samples` per shot (up to twice as many when frame times vary)."""
    workers = context.job["options"]["workers"]
    with ThreadPoolExecutor(workers) as pool:  # one shot at a time per worker, to load each scene once
        shots = dict(zip(context.shots, pool.map(lambda shot: _measure_shot(context, shot), context.shots)))
    paths = [context.frame(shot, int(n)) for shot, result in shots.items() for n in result["frames"]]
    contact_sheet(paths[:24], context.out / "contact.jpg")
    return {"shots": shots, "contact": "contact.jpg"}


def _measure_shot(context: FinishContext, shot: str) -> dict:
    first, last = context.info(shot)["frames"]
    count = context.params["samples"]
    _render(context, shot, sample_frames(first, last, count))
    while True:
        timings = context.timings(shot)
        seconds = {frame: timing["seconds"] for frame, timing in timings.items()}
        average, error = frame_curve(seconds, first, last)
        extra = worst_gap(seconds)
        if error <= GOOD_ERROR or len(seconds) >= 2 * count or extra is None:
            break
        context.log(f"{shot}: frame times vary (error {error:.0%}), adding frame {extra}")
        _render(context, shot, [extra])
    # the first frame of a worker was rendered four times, see Worker.explore
    [start] = [timing for timing in timings.values() if timing["first"]][:1]
    return {
        "range": [first, last],
        "frames": {str(frame): value for frame, value in sorted(seconds.items())},
        "mean_seconds": round(average, 4),
        "error": round(error, 4),
        "first_overhead": round(max(0.0, start["first_seconds"] - start["seconds"]), 3),
        "half_size_ratio": round(start["half_size_seconds"] / start["seconds"], 3),
        "half_samples_ratio": round(start["half_samples_seconds"] / start["seconds"], 3),
        "vram_mb": max(timing["vram_mb"] for timing in timings.values()),
    }


def _render(context: FinishContext, shot: str, frames: list[int]) -> None:
    context.request(shot, frames)
    for frame in frames:
        context.frame(shot, frame)
