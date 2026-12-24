"""Decides which worker renders which frame. No I/O and an injected clock, so it is tested with simulated workers.

Rules, in the order they matter:
- A worker walks through consecutive frames of one shot: the scene stays loaded and Cycles reuses what did not change.
  When its lane ends it takes the second half of the largest remaining gap.
- A worker takes a frame only when that makes the run end earlier: near the end, a slow or late worker leaves.
- Idle workers leave at once, except one spare while frames are still in flight: they may fail.
- A frame that takes far longer than expected is given to a second worker; the first result wins.
- A frame is never in flight without a reason: when its worker does something else, or when its image does not arrive, it
  is given again.
- A Blender that just started, or that opens another kind of scene, may need a minute for its first frame: it gets that time.
- A failed frame is tried again, by another worker if possible, at most `max_attempts` times; then the run fails.
- When Blender dies while it opens a shot, others try. The run fails only for a shot that nobody could open.
"""

import time
from collections import defaultdict
from dataclasses import dataclass, field
from statistics import median

HOPELESS = 8  # a frame that takes 20 times longer than expected (at least 80 s more) is stuck: restart Blender


@dataclass
class Worker:
    id: str
    flavor: str
    joined: float
    job: str  # several workers may belong to the same job: one per GPU, or more
    seen: float
    alive: bool = True
    loaded: str | None = None  # shot in memory
    loading: str | None = None
    current: tuple[str, int] | None = None  # frame being rendered (not the ones still uploading)
    since: float = 0.0  # when `current` started
    last: tuple[str, int] | None = None
    spare: bool = False
    seconds: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))  # shot -> frame times
    firsts: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))  # the same, of first frames
    warm: set[str] = field(default_factory=set)  # shots that its Blender process has rendered
    load_seconds: list[float] = field(default_factory=list)
    frames: int = 0
    note: str = ""


@dataclass
class Copy:
    """One worker's attempt at a frame."""

    rendered: float | None = None  # when it was rendered: its upload is in progress


class Dispatcher:
    """Not thread-safe: the coordinator calls it under a lock."""

    def __init__(
        self,
        shots: dict[str, list[int] | None],
        expected_workers: int = 1,
        max_attempts: int = 3,
        hold: bool = False,
        start_timeout: float = 900,
        heartbeat_timeout: float = 40,
        frame_timeout: float = 1800,
        upload_timeout: float = 300,
        clock=time.monotonic,
    ):
        """`shots` maps each shot to the frames to render, or None while its range is unknown (the scene says)."""
        self.clock = clock
        self.expected_workers = expected_workers
        self.max_attempts = max_attempts
        self.hold = hold
        self.start_timeout = start_timeout
        self.heartbeat_timeout = heartbeat_timeout
        self.frame_timeout = frame_timeout
        self.upload_timeout = upload_timeout
        self.started = clock()
        self.last_alive = self.started
        self.workers: dict[str, Worker] = {}
        self.unknown = {shot for shot, frames in shots.items() if frames is None}
        self.pending: dict[str, set[int]] = {shot: set(frames or ()) for shot, frames in shots.items()}
        self.in_flight: dict[tuple[str, int], dict[str, Copy]] = defaultdict(dict)
        self.done: dict[str, set[int]] = {shot: set() for shot in shots}
        self.attempts: dict[tuple[str, int], int] = defaultdict(int)
        self.failed_on: dict[tuple[str, int], set[str]] = defaultdict(set)
        self.crashes: dict[str, set[str]] = defaultdict(set)  # shot -> workers whose Blender died while opening it
        self.opened: set[str] = set()  # shots that some worker could open
        self.crash_count: dict[str, int] = defaultdict(int)  # since somebody opened it
        self.reissued = 0
        self.error: str | None = None

    # ---- what the coordinator and the finish step read

    @property
    def total(self) -> int:
        frames = {(shot, f) for shot in self.pending for f in self.pending[shot] | self.done[shot]}
        return len(frames | {key for key, copies in self.in_flight.items() if copies})

    @property
    def finished(self) -> bool:
        return not self.unknown and not any(self.pending.values()) and not any(self.in_flight.values())

    def alive(self) -> list[Worker]:
        return [w for w in self.workers.values() if w.alive]

    # ---- frames

    def set_frames(self, shot: str, frames: list[int]) -> None:
        """Add frames to a shot (idempotent). Also how the range of an unknown shot becomes known."""
        self.unknown.discard(shot)
        in_flight = {f for (s, f), copies in self.in_flight.items() if s == shot and copies}
        self.pending[shot] |= set(frames) - self.done[shot] - in_flight

    def mark_done(self, shot: str, frame: int) -> None:
        """The image is safely stored, by this run or an earlier one."""
        self.done[shot].add(frame)
        self.pending[shot].discard(frame)
        self.in_flight.pop((shot, frame), None)

    # ---- worker events

    def register(self, worker_id: str, flavor: str, job: str = "") -> None:
        now = self.clock()
        self.workers[worker_id] = Worker(worker_id, flavor, joined=now, job=job or worker_id, seen=now)

    def loaded(self, worker_id: str, shot: str, seconds: float) -> None:
        worker = self._see(worker_id)
        worker.loaded, worker.loading = shot, None
        worker.load_seconds.append(seconds)
        self.opened.add(shot)
        self.crash_count[shot] = 0
        if worker.current and worker.current[0] == shot:
            worker.since = self.clock()  # loading does not count as rendering time

    def rendered(self, worker_id: str, shot: str, frame: int, seconds: float) -> None:
        """Rendered; the image is on its way (`mark_done` once stored)."""
        worker = self._see(worker_id)
        (worker.seconds if shot in worker.warm else worker.firsts)[shot].append(seconds)
        worker.warm.add(shot)
        worker.frames += 1
        if copy := self.in_flight.get((shot, frame), {}).get(worker_id):
            copy.rendered = self.clock()
        if worker.current == (shot, frame):
            worker.current = None

    def frame_failed(self, worker_id: str, shot: str, frame: int, error: str) -> None:
        worker = self._see(worker_id)
        if worker.current == (shot, frame):
            worker.current = None
        worker.loaded = None if worker.loading else worker.loaded
        worker.warm.clear()  # its Blender may be a new one
        self._give_back(worker_id, (shot, frame), error)

    def load_crashed(self, worker_id: str, shot: str, frame: int | None, error: str) -> None:
        """Blender died while it opened a shot (not a Python error of the scene). `frame`: the one it was wanted for."""
        worker = self._see(worker_id)
        worker.loaded, worker.loading, worker.current = None, None, None
        worker.warm.clear()
        if frame is not None and frame in self.done[shot]:  # we stopped it ourselves: nobody needs this frame any more
            return self._give_back(worker_id, (shot, frame), error)
        self.crashes[shot].add(worker_id)
        self.crash_count[shot] += 1
        opened = shot in self.opened  # then the scene is probably fine: more patience, not without end
        if self.crash_count[shot] >= self.max_attempts * (3 if opened else 1):
            who = "nobody can open it any more" if opened else "nobody could open it"
            return self.fail(f"{shot} cannot be rendered, {who}:\n{error}")
        if frame is not None:
            self._give_back(worker_id, (shot, frame), error)

    def worker_left(self, worker_id: str, note: str = "", blame: bool = True) -> None:
        """The worker ended (well or not), or stopped answering. Its unfinished frames are available again. `blame`:
        count the frame that it was rendering as a failed attempt."""
        worker = self.workers.get(worker_id)
        if not worker or not worker.alive:
            return
        worker.alive, worker.spare, worker.note = False, False, note
        for key in [key for key, copies in self.in_flight.items() if worker_id in copies]:
            lost_while_rendering = blame and self.in_flight[key][worker_id].rendered is None
            self._give_back(worker_id, key, note or "worker lost", count=lost_while_rendering)
        worker.current = None

    def heartbeat(self, worker_id: str) -> str:
        """`ok`, `restart` (kill Blender: its frame is hopeless or already done by another worker) or `exit`."""
        worker = self._see(worker_id)
        if self.error or not worker.alive or (self.finished and not self.hold):
            self.worker_left(worker_id, "the run is over")
            return "exit"
        if worker.current:
            elapsed = self.clock() - worker.since
            done_elsewhere = worker.current[1] in self.done[worker.current[0]]
            patience = 1 if done_elsewhere else HOPELESS
            if elapsed > self.frame_timeout or self._lateness(worker) > patience:
                return "restart"
        return "ok"

    def tick(self) -> None:
        """Call every second or so: notices silent workers and runs that nobody works on."""
        now = self.clock()
        for worker in self.alive():
            if now - worker.seen > self.heartbeat_timeout:
                self.worker_left(worker.id, f"no sign of life for {self.heartbeat_timeout:.0f}s")
        self._reclaim()
        if self.alive():
            self.last_alive = now
        elif not self.finished and not self.error:
            missing = self.expected_workers - len({w.job for w in self.workers.values()})
            if missing > 0:
                if now - self.started > self.start_timeout:
                    self.fail(f"{missing} of {self.expected_workers} workers never started and none is left.")
            elif now - self.last_alive > 3:
                notes = "; ".join(sorted({w.note for w in self.workers.values() if w.note}))
                self.fail(f"All workers ended before the last frame. {notes}".strip())

    def fail(self, error: str) -> None:
        self.error = self.error or error

    # ---- the decision

    def next(self, worker_id: str) -> dict:
        """What the worker does now: `load` a shot, `render` a frame, `wait` or `exit`."""
        worker = self._see(worker_id)
        worker.spare = False
        if self.error or not worker.alive:
            self.worker_left(worker_id, "the run failed")
            return {"do": "exit"}
        worker.current = None  # still set: the order was lost on its way
        self._reclaim()
        if self.unknown:
            return self._load_unknown(worker)
        for shot in self._shots_by_need(worker):
            if self._worth_it(worker, shot) and (frame := self._pick_frame(worker, shot)) is not None:
                return self._assign(worker, shot, frame)
        if late := self._straggler(worker):
            self.reissued += 1
            return self._assign(worker, *late)
        if self.hold:
            return {"do": "wait", "seconds": 0.5}
        if any(worker_id in copies for copies in self.in_flight.values()):
            return {"do": "wait", "seconds": 0.2}  # its own uploads are still running
        others_busy = any(self.in_flight.values())
        if others_busy and not any(w.spare for w in self.alive()):
            worker.spare = True
            return {"do": "wait", "seconds": 0.5}
        self.worker_left(worker_id, "done")
        return {"do": "exit"}

    def _reclaim(self) -> None:
        """Take back the frames that nobody renders nor uploads."""
        for key, copies in list(self.in_flight.items()):
            for worker_id, copy in list(copies.items()):
                if copy.rendered is None and self.workers[worker_id].current != key:
                    self._give_back(worker_id, key, "the order was lost", count=False)
                elif copy.rendered is not None and self.clock() - copy.rendered > self.upload_timeout:
                    self._give_back(worker_id, key, "its image never arrived")

    def _load_unknown(self, worker: Worker) -> dict:
        """Nobody knows the frame range yet: load the scene that the fewest workers are loading."""
        if worker.loaded in self.unknown:  # cannot happen when the worker reports the range with `loaded`
            return {"do": "wait", "seconds": 0.5}
        loading = [w.loading for w in self.alive()]
        shot = min(sorted(self.unknown), key=lambda s: (self._avoids(worker, s), loading.count(s)))
        worker.loading = shot
        return {"do": "load", "shot": shot}

    def _shots_by_need(self, worker: Worker) -> list[str]:
        """The loaded shot first, then the shots with the most frames per worker."""

        def need(shot: str) -> float:
            on_it = sum(1 for w in self.alive() if w is not worker and shot in (w.loaded, w.loading))
            return len(self.pending[shot]) / (1 + on_it)

        wanted = (s for s in self.pending if self.pending[s] and not self._avoids(worker, s))
        shots = sorted(wanted, key=need, reverse=True)
        return sorted(shots, key=lambda shot: shot != worker.loaded)

    def _avoids(self, worker: Worker, shot: str) -> bool:
        """Its Blender died on this shot, and somebody else may do better."""
        crashed = self.crashes[shot]
        return worker.id in crashed and any(w.id not in crashed for w in self.alive())

    def _worth_it(self, worker: Worker, shot: str) -> bool:
        """Would the frame be ready before the others are through with this shot?"""
        rates, active = 0.0, 0
        for other in self.alive():
            if other is not worker and shot in (other.loaded, other.loading):
                active += 1
                if seconds := self._expected(other, shot):
                    rates += 1 / seconds
        if not active or not rates:
            return True
        in_flight = sum(len(copies) for (s, _), copies in self.in_flight.items() if s == shot)
        others_need = (len(self.pending[shot]) + 0.5 * in_flight) / rates
        load = 0.0 if worker.loaded == shot else self._expected_load(worker)
        if shot not in worker.warm and (firsts := self._firsts(shot)):
            load += max(0.0, median(firsts) - (self._expected(worker, shot) or 0))
        return load + (self._expected(worker, shot) or 0) <= 1.2 * others_need

    def _pick_frame(self, worker: Worker, shot: str) -> int | None:
        frames = self.pending[shot]
        others = [w for w in self.alive() if w is not worker]
        if others:  # a frame that failed here goes to somebody else
            frames = {f for f in frames if worker.id not in self.failed_on[(shot, f)]}
        if not frames:
            return None
        if worker.last and worker.last[0] == shot:
            following = [f for f in frames if f > worker.last[1]]
            if following and self._lane(worker.last[1] + 1, min(following), shot):
                return min(following)
        start, gap = max(_gaps(sorted(frames)), key=lambda item: len(item[1]))
        walked = any(w.last and w.last[0] == shot and self._lane(w.last[1] + 1, start, shot) for w in others)
        return gap[len(gap) // 2] if walked else start

    def _lane(self, first: int, frame: int, shot: str) -> bool:
        """No frame to render lies between `first` and `frame`, and nobody else took one: still the same lane."""
        between = range(first, frame)
        return len(between) <= 64 and not any((shot, f) in self.in_flight or f in self.pending[shot] for f in between)

    def _straggler(self, worker: Worker) -> tuple[str, int] | None:
        """The most overdue frame of another worker, if it is late enough to be worth paying twice."""
        late = []
        for key, copies in self.in_flight.items():
            if (
                len(copies) != 1
                or worker.id in copies
                or worker.id in self.failed_on[key]
                or self._avoids(worker, key[0])
            ):
                continue
            owner = self.workers[next(iter(copies))]
            if owner.current == key and (lateness := self._lateness(owner)) > 1:
                late.append((lateness, key))
        return max(late)[1] if late else None

    def _lateness(self, worker: Worker) -> float:
        """Above 1: the current frame takes far longer than expected. 0 when there is nothing to compare with."""
        shot = worker.current[0]
        expected = self._expected(worker, shot)
        if expected is None:
            return 0.0
        slowest = max((t for w in self.workers.values() for t in w.seconds.get(shot, ())), default=0.0)
        if shot not in worker.warm:
            expected = max([2 * expected, *self._firsts(shot)])
        if worker.loaded != shot:
            expected += self._expected_load(worker)
        return (self.clock() - worker.since) / max(2.5 * expected, expected + 10, 1.5 * slowest)

    def _firsts(self, shot: str) -> list[float]:
        """Seconds of the first frames of this shot, else of all shots. The render kernels are compiled in them: 60 s
        instead of 5 s, unless the process rendered a similar scene before."""
        found = [t for w in self.workers.values() for t in w.firsts.get(shot, ())]
        return found or [t for w in self.workers.values() for times in w.firsts.values() for t in times]

    def _assign(self, worker: Worker, shot: str, frame: int) -> dict:
        self.pending[shot].discard(frame)
        self.in_flight[(shot, frame)][worker.id] = Copy()
        worker.current = worker.last = (shot, frame)
        worker.since = self.clock()
        worker.loading = shot if worker.loaded != shot else None
        return {"do": "render", "shot": shot, "frame": frame}

    def _give_back(self, worker_id: str, key: tuple[str, int], error: str, count: bool = True) -> None:
        shot, frame = key
        copies = self.in_flight.get(key, {})
        copies.pop(worker_id, None)
        if frame in self.done[shot]:
            return
        if count:
            self.attempts[key] += 1
            self.failed_on[key].add(worker_id)
        if self.attempts[key] >= self.max_attempts:
            self.fail(f"Frame {frame} of {shot} failed {self.attempts[key]} times. Last error: {error}")
        if not copies:
            self.in_flight.pop(key, None)
            self.pending[shot].add(frame)

    def _expected(self, worker: Worker, shot: str) -> float | None:
        """Seconds per frame of this worker on this shot, else of its flavor, else of anybody."""
        if times := worker.seconds.get(shot):
            return median(times[-5:])
        same = [t for w in self.workers.values() if w.flavor == worker.flavor for t in w.seconds.get(shot, ())]
        everyone = [t for w in self.workers.values() for t in w.seconds.get(shot, ())]
        firsts = [t for w in self.workers.values() for t in w.firsts.get(shot, ())]
        found = same or everyone or firsts
        return median(found) if found else None

    def _expected_load(self, worker: Worker) -> float:
        times = worker.load_seconds or [t for w in self.workers.values() for t in w.load_seconds]
        return median(times) if times else 0.0

    def _see(self, worker_id: str) -> Worker:
        worker = self.workers[worker_id]
        worker.seen = self.clock()
        return worker


def _gaps(frames: list[int]) -> list[tuple[int, list[int]]]:
    """Consecutive runs of sorted frames, as (start, frames)."""
    gaps: list[tuple[int, list[int]]] = []
    for frame in frames:
        if gaps and gaps[-1][1][-1] == frame - 1:
            gaps[-1][1].append(frame)
        else:
            gaps.append((frame, [frame]))
    return gaps
