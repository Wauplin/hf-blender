"""Cost and time of a render before launching it. No network.

A run of N workers ends at the time T where the useful seconds of all workers add up to the work:

    sum over workers of max(0, T - arrival - setup) / (seconds to render everything alone on this GPU) = 1

A worker arrives after its queue and boot, then loads the scene and warms up (setup). A late worker does less, as the
real dispatcher does. Only the jobs that find an idle machine start at once
(`supply`), the others come minutes later or never. Cost is the billed clock minutes of every job,
so each worker costs about one minute on top of its work. A light scene leaves the GPU idle most of the time, so several
Blender processes may share it, see `best_procs`. Each uncertain quantity (queue, boot, speed of a GPU that was not probed,
error of the sampled frames) is drawn at random a few hundred times, which gives p50 and p90.
"""

import math
import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from itertools import pairwise
from statistics import geometric_mean, mean

from .billing import billed_minutes
from .hardware import Coordinator, Flavor, data
from .spec import Finish

WORKER_COUNTS = (1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32, 40, 50, 64, 80, 99)
DRAWS = 150
UNMEASURED_HANDICAP = 1.2
RUN_SPREAD = 0.08  # how much the speed of a whole run differs from its prediction, beyond the errors that we know
Z90 = 1.2816  # 90th percentile of the normal law
DEFAULT_CORES = data()["coordinators"]["cpu-upgrade"]["cores"]
QUEUE_TIMEOUT = 300  # seconds after which a queued job gives up (RenderJob.queue_timeout)
LEAD_SECONDS = 3  # the coordinator job is created this long after the launch, and ends this long after the video
COORDINATOR_PRICE = 0.0005  # dollars per minute of cpu-upgrade, the usual coordinator
LATE_HANDICAP = 0.5  # how much worse a fleet looks when none of its GPUs starts at once
MAX_PROCS = 4  # Blender processes on one GPU: more was not measured
WORTH_A_PROCESS = 1.25  # expected throughput gain below which one process is enough
FINISH_LAG = 20.0  # seconds from the first frame to the first complete series of frames (measured on one 4K film)
# From one picture size to another, measured from 480p to 4K on five GPUs (docs/hardware.md):
RESIZE_ERROR = 0.08  # relative error for e times more pixels: 6% from 720p to 1080p, 18% from 720p to 4K
USUAL_FIXED = {
    "cycles": 0.15,
    "eevee": 0.5,
}  # share of a frame that does not depend on its size, when nobody measured it
GUESSED_ERROR = 0.15  # added to the error then
# Dollars that one minute of waiting is worth, for the balanced choice. Over 30 typical films (light, product, interior, fog; 10 to
# 90 s; 720p and 1080p) $0.50 instead of $0.10 costs 7% more in all and waits 44% less; $1 saves 9% more for 4% (benchmarks/time_value.py).
DEFAULT_TIME_VALUE = 0.50


@dataclass
class ShotWork:
    """What is known of one shot. `seconds` maps a measured flavor to its mean seconds per frame."""

    name: str
    frames: int  # left to render
    engine: str
    megapixels: float
    seconds: dict[str, float]
    load: float  # scene load, seconds
    first: float  # extra seconds of the first frame of a worker
    error: float  # relative standard error of the mean seconds per frame
    vram_gb: float = 0.0
    measured: bool = True
    fixed: float = 0.0  # share of a frame that does not depend on its size (scene update on the CPU), see fixed_share
    cpu_seconds: float = 0.0  # CPU time of one frame, about the same on every machine. 0: unknown
    ram_gb: float = 0.0
    trials: dict[str, tuple[int, float]] = field(default_factory=dict)  # flavor -> (processes, measured gain)


# The upper figures, "usually under", must hold in 9 runs out of 10. The simulation alone was too low for films it was never tuned on
# (docs/costs.md): 3 of 9 took 8 to 15% longer, and two later ones 18% longer and 3% dearer.
LATE, DEARER = 1.2, 1.05


@dataclass
class Option:
    fleet: list[tuple[str, int]]  # [(flavor, jobs)]
    time_p50: float  # seconds from launch to video
    time_p90: float
    cost_p50: float
    cost_p90: float
    measured: bool  # this scene was measured on these GPUs (otherwise scaled from another GPU, or a rule of thumb)
    cost_mean: float = 0.0  # what the same render costs on average: the price to announce, see `price`
    pareto: bool = False
    coordinator: str | None = None  # its flavor, when it is not the default one
    finish_s: float = 0.0  # seconds from the last frame to the video
    procs: dict[str, int] = field(default_factory=dict)  # {flavor: Blender processes on each GPU}
    availability: float = 1.0  # expected share of the GPUs that start at once

    @property
    def workers(self) -> int:
        return sum(count for _, count in self.fleet)

    @property
    def price(self) -> float:
        """The dollars to announce. Short jobs pay one clock minute or two, a coin flip that the median hides."""
        return max(self.cost_mean, self.cost_p50)

    @property
    def dollars(self) -> str:
        """For people, the same words everywhere. The second figure is rounded up."""
        digits = 3 if self.price < 0.1 else 2
        most = math.ceil(max(self.cost_p90, self.price) * 10**digits - 1e-6) / 10**digits
        return f"about ${self.price:.{digits}f}, usually under ${most:.{digits}f}"

    @property
    def wait(self) -> str:
        return f"in about {duration(self.time_p50)}, usually under {duration(self.time_p90)}"

    @property
    def text(self) -> str:
        fleet = " + ".join(f"{count} x {flavor}{procs_note(self.procs.get(flavor, 1))}" for flavor, count in self.fleet)
        return fleet + (f", coordinator on {self.coordinator}" if self.coordinator else "")


@dataclass
class Plan:
    """Every option, and the recommended one with the reason."""

    options: list[Option]
    choice: Option
    goal: str
    why: str
    notes: list[str] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        return "Closest" if self.why.startswith("NOT REACHED") else "Recommended"

    def to_dict(self) -> dict:
        return {
            "goal": self.goal,
            "choice": asdict(self.choice),
            "why": self.why,
            "notes": self.notes,
            "options": [asdict(option) for option in self.options if option.pareto],  # the others are never better
        }


def procs_note(procs: int) -> str:
    return f" ({procs} Blenders each)" if procs > 1 else ""


def frame_curve(samples: dict[int, float], first: int, last: int) -> tuple[float, float]:
    """Mean seconds per frame over first..last from sampled frames, and its relative standard error.

    Linear interpolation between samples. The error comes from how badly each sample is predicted by its neighbours.
    """
    frames = sorted(samples)
    total = sum(_interpolate(samples, frames, f) for f in range(first, last + 1))
    average = total / (last - first + 1)
    if len(frames) < 3:
        return average, 0.25
    misses = []
    for index in range(1, len(frames) - 1):
        others = frames[:index] + frames[index + 1 :]
        misses.append(samples[frames[index]] - _interpolate(samples, others, frames[index]))
    spread = math.sqrt(mean(miss * miss for miss in misses)) / average
    return average, max(0.02, spread / math.sqrt(len(frames)))


def _interpolate(samples: dict[int, float], frames: list[int], frame: int) -> float:
    if frame <= frames[0]:
        return samples[frames[0]]
    for left, right in pairwise(frames):
        if frame <= right:
            return samples[left] + (samples[right] - samples[left]) * (frame - left) / (right - left)
    return samples[frames[-1]]


def sample_frames(first: int, last: int, count: int) -> list[int]:
    """`count` frames spread over a range: always the first and the last, and the middle from 3 on."""
    total = last - first + 1
    if total <= count:
        return list(range(first, last + 1))
    if count == 1:
        return [first]
    return sorted({first + round(i * (total - 1) / (count - 1)) for i in range(count)})


def worst_gap(samples: dict[int, float]) -> int | None:
    """The frame to render next: the middle of the gap where frame times differ most. None when all gaps are closed."""
    gaps = [(abs(samples[b] - samples[a]) * (b - a), (a + b) // 2) for a, b in _pairs(sorted(samples)) if b - a > 1]
    return max(gaps)[1] if gaps else None


def _pairs(items: list[int]) -> list[tuple[int, int]]:
    return list(pairwise(items))


# ---- simulation


def evaluate(
    work: list[ShotWork],
    fleet: list[tuple[Flavor, int]],
    draws: int = DRAWS,
    finish: Finish | None = None,
    coordinator: Coordinator | None = None,
    procs: int | None = None,
    second: float | None = None,
) -> Option:
    """Time and cost of rendering `work` on a fleet. `coordinator`: the CPU job of the finish step, when not the usual one.
    `procs`: Blender processes per GPU (default: the best number). `second`: where in a clock minute the run is launched,
    when it is launched now; it decides whether short jobs pay for one minute or two."""
    names = [(flavor.name, count) for flavor, count in fleet]
    rng = random.Random(str(names))  # same question, same answer
    fixed = data()["seconds"]
    jobs = [flavor for flavor, count in fleet for _ in range(count)]
    share = math.ceil(sum(shot.frames for shot in work) / len(jobs))  # frames of each job
    per_gpu = {flavor.name: min(procs or best_procs(work, flavor), share) for flavor, _ in fleet}
    single = {flavor.name: [_seconds_on(shot, flavor) for shot in work] for flavor, _ in fleet}
    # seconds between two frames of the same GPU, whatever its number of processes
    speeds = {
        flavor.name: [
            (seconds / throughput_gain(shot, flavor, per_gpu[flavor.name]), spread)
            for shot, (seconds, spread) in zip(work, single[flavor.name])
        ]
        for flavor, _ in fleet
    }
    pixels = sum(shot.frames * shot.megapixels for shot in work)
    longest_frame = max(seconds * per_gpu[name] for name, shots in speeds.items() for seconds, _ in shots)
    lanes = sum(per_gpu[flavor.name] for flavor in jobs)  # processes that render, each its own part of the video
    loads_each = max(1.0, len(work) / len(jobs))  # scenes that a worker loads
    cores = coordinator.cores if coordinator else DEFAULT_CORES
    times, costs, tails, quick = [], [], [], 0
    for _ in range(draws):
        whole = _lognormal(rng, RUN_SPREAD)
        errors = [whole * _lognormal(rng, shot.error) for shot in work]
        alone, setup = {}, {}  # per flavor: seconds to render everything alone, seconds before its first frame
        for name, shots in speeds.items():
            total = sum(shot.frames * seconds * error for shot, (seconds, _), error in zip(work, shots, errors))
            alone[name] = total * _lognormal(rng, max(spread for _, spread in shots))
            warm_ups = [s.load + s.first * seconds / _probe_seconds(s) for s, (seconds, _) in zip(work, single[name])]
            setup[name] = loads_each * mean(warm_ups) * _lognormal(rng, 0.15)
        launch = _draw(rng, fixed["launch_fleet"])
        arrivals, at_once = _arrivals(rng, fleet)
        quick += at_once
        arrived = [flavor for flavor, _ in arrivals]
        starts = [launch + wait for _, wait in arrivals]
        ready = [start + _draw(rng, fixed["boot"]) + setup[job.name] for start, job in zip(starts, arrived)]
        end = _fill(ready, [1 / alone[job.name] for job in arrived]) + (0.5 * longest_frame if len(jobs) > 1 else 0)
        if finish and finish.cpu_seconds:  # it works while frames arrive
            alone_s = finish.cpu_seconds / cores * _lognormal(rng, 0.15)
            tail = max(0.0, min(ready) + FINISH_LAG + alone_s - end) + finish.last_seconds * _lognormal(rng, 0.3)
        else:
            # frames are encoded in order: while they render, only those of the first process are ready
            encoding = pixels * _draw(rng, fixed["encode_per_megapixel_frame"]) * DEFAULT_CORES / cores
            tail = _draw(rng, fixed["finish"]) + encoding * (1 - 1 / lanes)
        times.append(end + tail)
        tails.append(tail)
        clock = rng.uniform(0, 60) if second is None else second
        gpu_end = clock + end + _draw(rng, fixed["leave"])
        bills = [
            billed_minutes(clock + start, gpu_end) * job.price for start, job in zip(starts, arrived) if start < end
        ]
        price = coordinator.price if coordinator else COORDINATOR_PRICE
        bills.append(billed_minutes(clock + LEAD_SECONDS, clock + end + tail + LEAD_SECONDS) * price)
        costs.append(sum(bills))
    times.sort()
    costs.sort()
    return Option(
        fleet=names,
        time_p50=round(times[draws // 2], 1),
        time_p90=round(times[draws * 9 // 10] * LATE, 1),
        cost_p50=round(costs[draws // 2], 4),
        cost_p90=round(max(costs[draws * 9 // 10], mean(costs)) * DEARER, 4),
        cost_mean=round(mean(costs), 4),
        measured=all(shot.measured and flavor.name in shot.seconds for shot in work for flavor, _ in fleet),
        coordinator=coordinator.name if coordinator else None,
        finish_s=round(sorted(tails)[draws // 2], 1),
        procs={name: count for name, count in per_gpu.items() if count > 1},
        availability=round(quick / draws / len(jobs), 2),
    )


def evaluate_all(
    work: list[ShotWork],
    fleet: list[tuple[Flavor, int]],
    finish: Finish | None = None,
    coordinators: Sequence[Coordinator] = (),
    procs: int | None = None,
    second: float | None = None,
) -> list[Option]:
    """The fleet with the usual coordinator, then with larger ones when the finish step would keep us waiting."""
    usual = evaluate(work, fleet, finish=finish, procs=procs, second=second)
    if not finish or not finish.cpu_seconds or usual.finish_s < 1.5 * finish.last_seconds:
        return [usual]
    larger = (evaluate(work, fleet, finish=finish, coordinator=c, procs=procs, second=second) for c in coordinators[1:])
    return [usual, *larger]


def finish_alone(
    finish: Finish, coordinators: Sequence[Coordinator], time_value: float | None = None, deadline: float | None = None
) -> Coordinator:
    """The machine that finishes frames which are all rendered: the least expensive one, unless somebody is in a hurry.

    `time_value` weighs waiting against dollars, `deadline` (seconds) leaves out the machines that are too slow for it.
    """

    def minutes(machine: Coordinator) -> float:
        return (finish.cpu_seconds / machine.cores + finish.last_seconds) / 60

    def burden(machine: Coordinator) -> float:
        waiting = minutes(machine)
        return (waiting + 1) * machine.price + waiting * (time_value or 0)  # billing adds about a minute

    if time_value is None and deadline is None:
        return min(coordinators, key=lambda machine: machine.price)
    in_time = [m for m in coordinators if deadline is None or (minutes(m) + 0.5) * 60 <= deadline]
    return min(in_time, key=burden) if in_time else min(coordinators, key=minutes)


def _arrivals(rng: random.Random, fleet: list[tuple[Flavor, int]]) -> tuple[list[tuple[Flavor, float]], int]:
    """([(flavor, seconds in the queue)] of the jobs that get a machine, how many of them at once).

    As many jobs as there are idle machines start within seconds. About as many again start minutes later, mostly
    together: half of their luck is shared. The others give up. At least one job starts.
    """
    seconds, jobs, at_once = data()["seconds"], [], 0
    for flavor, count in fleet:
        idle = min(count, int(flavor.supply * _lognormal(rng, flavor.supply_spread)))
        at_once += idle
        jobs += [(flavor, _draw(rng, seconds["queue_quick"])) for _ in range(idle)]
        late, shared = seconds["queue_late"], rng.gauss(0, 1)
        freed = max(1, int(flavor.supply * _lognormal(rng, flavor.supply_spread)))
        for _ in range(min(count - idle, freed)):
            luck = (shared + rng.gauss(0, 1)) / math.sqrt(2)
            jobs.append((flavor, late["p50"] * math.exp(_sigma(late) * luck)))
    in_time = [job for job in jobs if job[1] < QUEUE_TIMEOUT]
    return in_time or [min(jobs, key=lambda job: job[1])], at_once


# ---- several Blender processes on one GPU


def throughput_gain(shot: ShotWork, flavor: Flavor, procs: int) -> float:
    """Frames per second of `procs` processes on one GPU, relative to a single one.

    Measured by the probe, else from what a frame asks: N processes give at most N times more, until the GPU work or the
    CPU work fills the machine. Within 17% (rms) of 40 measurements of docs/hardware.md.
    """
    if procs == 1:
        return 1.0
    tried, gain = shot.trials.get(flavor.name, (0, 0.0))
    if tried == procs:
        return gain
    seconds, _ = _seconds_on(shot, flavor)
    overhead = flavor.split.get("overhead", {}).get(shot.engine, 0.0) * _size_factor(shot.megapixels)
    gpu = min(1.0, 1.1 * (1 - min(overhead / seconds, 0.9)))  # share of a frame that waits for the GPU
    cpu = shot.cpu_seconds / seconds / (1.2 * flavor.cpus or 1)
    return 0.95 * (procs**-4 + gpu**4 + cpu**4) ** -0.25


def best_procs(work: list[ShotWork], flavor: Flavor) -> int:
    """How many Blender processes to run on each GPU of this flavor: more only when it clearly pays, and fits."""
    if not flavor.cpus or not all(shot.cpu_seconds for shot in work):
        return 1
    limit = min(MAX_PROCS, int(flavor.cpus // 2))
    tried = {shot.trials[flavor.name][0] for shot in work if flavor.name in shot.trials}
    seconds = [shot.frames * _seconds_on(shot, flavor)[0] for shot in work]
    best, best_gain = 1, 1.0
    for procs in range(2, limit + 1):
        fits = fits_memory(
            procs, max(s.vram_gb for s in work), flavor.vram_gb, max(s.ram_gb for s in work), flavor.ram_gb
        )
        if not fits or (tried and procs not in tried):
            continue
        gain = sum(seconds) / sum(s / throughput_gain(shot, flavor, procs) for shot, s in zip(work, seconds))
        if gain >= max(WORTH_A_PROCESS, 1.05 * best_gain):
            best, best_gain = procs, gain
    return best


def fits_memory(procs: int, vram: float, vram_total: float, ram: float, ram_total: float) -> bool:
    """Whether several processes fit, each using `vram` and `ram`, with a margin."""
    return procs * vram <= 0.85 * vram_total and procs * ram <= 0.75 * ram_total


def _fill(ready: list[float], rates: list[float]) -> float:
    """The time T with sum(rate * max(0, T - r)) == 1: when workers that start at `ready` have done all the work."""
    pairs = sorted(zip(ready, rates))
    rate = offset = 0.0
    for index, (start, speed) in enumerate(pairs):
        rate += speed
        offset += speed * start
        end = (1 + offset) / rate
        if index + 1 == len(pairs) or end <= pairs[index + 1][0]:
            return end
    raise AssertionError("no worker")


def _probe_seconds(shot: ShotWork) -> float:
    return next(iter(shot.seconds.values()))


def _seconds_on(shot: ShotWork, flavor: Flavor) -> tuple[float, float]:
    """(seconds per frame on this flavor, relative uncertainty of the scaling). Measured when it was probed."""
    if flavor.name in shot.seconds:
        return shot.seconds[flavor.name], 0.03
    known = data()["flavors"]
    guesses = [
        scaled_seconds(seconds, shot.engine, shot.megapixels, shot.fixed, known[source], flavor.entry)
        for source, seconds in shot.seconds.items()
    ]
    return geometric_mean(guesses), flavor.spread


def scaled_seconds(seconds: float, engine: str, megapixels: float, fixed: float, source: dict, target: dict) -> float:
    """Seconds per frame on GPU type `target`, from those measured on `source` (entries of hardware.json).

    A frame is overhead (start, read back, denoise, save: about 0.3 s at 1080p on every machine, so a large GPU gains
    nothing there), then in Cycles the scene update on the CPU (`fixed`, a share of the frame), then work of the GPU.
    """
    if "gpu" not in source or "gpu" not in target:
        return seconds * source["speed"][engine] / target["speed"][engine]
    size = _size_factor(megapixels)
    overhead = min(source["overhead"][engine] * size, 0.9 * seconds)
    update = min(fixed * seconds, seconds - overhead) if engine == "cycles" else 0.0
    gpu = seconds - overhead - update
    return (
        target["overhead"][engine] * size
        + update * source["cpu"] / target["cpu"]
        + gpu * source["gpu"][engine] / target["gpu"][engine]
    )


def _size_factor(megapixels: float) -> float:
    """How the overhead of a frame grows with its size: 1 at 1080p."""
    return 0.2 + 0.8 * megapixels / 2.0736


def fixed_share(half_size_ratio: float) -> float:
    """Share of a frame that does not depend on its size, from (time at half size / time at full size). A frame made
    only of GPU work gives 0.28, not 0.25."""
    return min(1.0, max(0.0, (half_size_ratio - 0.28) / 0.72))


def resize_times(flavors: dict[str, dict], engine: str, grown: float) -> dict[str, dict]:
    """The measurements of a shot ({flavor: measurement}, see remote/probe.py) for `grown` times the pixels.

    A part of a frame does not depend on its size, the rest follows the pixels. The probe measures that part with a picture of
    half the size; a render does not, so its times take the one of another GPU, or the usual one. See docs/hardware.md.
    """
    if abs(grown - 1) < 0.001:
        return flavors
    measured = [data for data in flavors.values() if not data.get("from_render")]
    resized = {}
    for name, times in flavors.items():
        source = measured[0] if times.get("from_render") and measured else times
        guessed = source.get("from_render")
        fixed = USUAL_FIXED[engine] if guessed else fixed_share(source["half_size_ratio"])
        error = math.hypot(times["error"], RESIZE_ERROR * abs(math.log(grown)), GUESSED_ERROR if guessed else 0)
        resized[name] = {**times, "mean_seconds": times["mean_seconds"] * (fixed + (1 - fixed) * grown), "error": error}
        if abs(math.log(grown)) > 1:  # from 480p to 1080p, several Blenders on a GPU help as much; 4K was not measured
            resized[name]["trial"] = None
    return resized


def _lognormal(rng: random.Random, sigma: float) -> float:
    return math.exp(rng.gauss(0, sigma))


def _draw(rng: random.Random, law: dict) -> float:
    """A lognormal draw with the given p50 and p90."""
    return law["p50"] * math.exp(rng.gauss(0, _sigma(law)))


def _sigma(law: dict) -> float:
    return math.log(max(law["p90"] / max(law["p50"], 0.01), 1.0)) / Z90


# ---- choice


def make_plan(
    work: list[ShotWork],
    flavors: list[Flavor],
    max_workers: int = 50,
    deadline: float | None = None,
    budget: float | None = None,
    time_value: float = DEFAULT_TIME_VALUE,
    finish: Finish | None = None,
    coordinators: Sequence[Coordinator] = (),
    procs: int | None = None,
    second: float | None = None,
) -> Plan:
    """Evaluate every flavor and count, mark the Pareto front, choose for the goal (balanced by default)."""
    frames = sum(shot.frames for shot in work)
    need = max(shot.vram_gb for shot in work)
    usable = [f for f in flavors if f.vram_gb >= need] or flavors
    limit = min(max_workers, frames, 99)
    counts = sorted({c for c in WORKER_COUNTS if c <= limit} | {limit})
    fleets = [[(flavor, count)] for flavor in usable for count in counts] + mixed_fleets(work, usable, counts)
    options = [option for fleet in fleets for option in evaluate_all(work, fleet, finish, coordinators, procs, second)]
    mark_pareto(options)
    notes = []
    if skipped := [f.name for f in flavors if f.vram_gb < need]:
        notes.append(f"Left out, less than the {need:.1f} GB of GPU memory that the scene uses: {', '.join(skipped)}.")
    choice, goal, why = choose(options, deadline, budget, time_value)
    if not choice.measured and any(f.source != "measured" for f in usable if f.name in dict(choice.fleet)):
        names = ",".join(name for name, _ in choice.fleet)
        notes.append(f"The speed of this choice on this scene is a rough guess. To measure it: --probe {names}")
    if choice.coordinator:
        usual = next(o for o in options if o.fleet == choice.fleet and not o.coordinator)
        notes.append(
            f"The finish step is slower than these GPUs, so its machine is chosen too: with the usual one, the video would "
            f"come {duration(usual.finish_s)} after the last frame instead of {duration(choice.finish_s)}."
        )
    return Plan(options, choice, goal, why, notes)


def mixed_fleets(work: list[ShotWork], flavors: list[Flavor], counts: list[int]) -> list[list[tuple[Flavor, int]]]:
    """Two GPU types together, for more workers than one type usually supplies: all we can get of the first one,
    completed by the second."""
    value = {f.name: f.price * sum(s.frames * _seconds_on(s, f)[0] for s in work) for f in flavors}  # dollars of work
    best = sorted(flavors, key=lambda f: value[f.name])[:4]
    fleets = []
    for first in best:
        base = round(first.supply)
        for second in best:
            if second is not first:
                extra = [c for c in counts if c <= second.supply and base + c <= counts[-1]]
                fleets += [[(first, base), (second, count)] for count in extra]
    return fleets


def mark_pareto(options: list[Option]) -> None:
    """Pareto = no other option is both faster and cheaper."""
    best = math.inf
    for option in sorted(options, key=lambda o: (o.time_p50, o.price)):
        option.pareto = option.price < best
        best = min(best, option.price)


def choose(
    options: list[Option], deadline: float | None, budget: float | None, time_value: float
) -> tuple[Option, str, str]:
    """(option, goal, one sentence that explains it)."""
    if deadline is not None or budget is not None:
        goal = " and ".join(
            ([f"deadline {duration(deadline)}"] if deadline is not None else [])
            + ([f"budget ${budget:.2f}"] if budget is not None else [])
        )
        good = [
            o
            for o in options
            if (deadline is None or o.time_p90 <= deadline) and (budget is None or o.cost_p90 <= budget)
        ]
        if good and deadline is not None:
            choice = min(good, key=lambda o: (o.price, o.time_p50))
            return choice, goal, f"The least expensive option whose usual maximum is within {duration(deadline)}."
        if good:
            choice = min(good, key=lambda o: (o.time_p50, o.price))
            return choice, goal, f"The fastest option usually under ${budget:.2f}."
        choice, why = _closest(options, deadline, budget)
        return choice, goal, why

    choice = min(options, key=lambda option: burden(option, time_value))
    more = [
        o
        for o in options
        if [f for f, _ in o.fleet] == [f for f, _ in choice.fleet]
        and o.workers > choice.workers
        and o.coordinator == choice.coordinator
    ]
    why = f"Minimizes cost + waiting, one minute of waiting being worth ${time_value:.2f} (--time-value)"
    if more:
        following = min(more, key=lambda o: o.workers)
        saved, extra = choice.time_p50 - following.time_p50, following.price - choice.price
        if saved > 0:
            why += f": {following.workers} workers would save {duration(saved)} for ${max(extra, 0):.3f} more"
        else:
            why += f": {following.workers} workers would not be faster"
    usual = time_value == DEFAULT_TIME_VALUE
    return choice, "balanced" if usual else f"a minute is worth ${time_value:g}", why + "."


def _closest(options: list[Option], deadline: float | None, budget: float | None) -> tuple[Option, str]:
    """When no option meets the goal: never one above the budget when something is below it, and what the other side of the
    compromise would be."""

    def words(option: Option) -> str:
        return f"{option.text} usually takes less than {duration(option.time_p90)} and ${option.cost_p90:.3f}"

    fastest = min(options, key=lambda o: (o.time_p90, o.cost_p90))
    cheapest = min(options, key=lambda o: (o.cost_p90, o.time_p90))
    if budget is None:
        return fastest, "NOT REACHED: no option is usually that fast. This is the fastest one."
    if cheapest.cost_p90 > budget:
        return cheapest, (
            f"NOT REACHED: nothing costs less than ${budget:.2f} in 9 runs out of 10. This is the least expensive option, ABOVE the "
            "budget."
        )
    within = min((o for o in options if o.cost_p90 <= budget), key=lambda o: (o.time_p90, o.cost_p90))
    in_time = min((o for o in options if o.time_p90 <= deadline), key=lambda o: o.cost_p90, default=None)
    other = (
        f"In time, above the budget: {words(in_time)}." if in_time else f"Even the fastest is late: {words(fastest)}."
    )
    return within, f"NOT REACHED together. This is the fastest option within ${budget:.2f}. {other}"


def burden(option: Option, time_value: float) -> float:
    """Dollars, waiting included. A GPU on which this scene was not measured, or which often comes late, must look clearly
    better to win."""
    doubt = 1.0 if option.measured else UNMEASURED_HANDICAP
    doubt *= 1 + LATE_HANDICAP * (1 - option.availability)
    return doubt * (option.price + time_value * option.time_p50 / 60)


def duration(seconds: float) -> str:
    """75 -> "1m15s"."""
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    return f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"
