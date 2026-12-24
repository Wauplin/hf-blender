"""The dispatcher against simulated workers: late, slow, dying, stuck, failing. No network, simulated clock."""

import heapq

import pytest

from hf_blender.remote.dispatch import Dispatcher


class SimulatedWorker:
    """`seconds` per frame; `dies_at`: vanishes silently; `stuck_on` / `fails_on`: frames that hang / raise."""

    def __init__(
        self, name, seconds=1.0, start=0.0, load=3.0, dies_at=None, stuck_on=(), fails_on=(), flavor="l4x1", first=None
    ):
        self.name, self.seconds, self.start, self.load, self.flavor = name, seconds, start, load, flavor
        self.dies_at, self.stuck_on, self.fails_on = dies_at, set(stuck_on), set(fails_on)
        self.first, self.compiled = first or seconds, set()  # seconds of the first frame of a shot
        self.restarts = 0
        self.loaded = None
        self.rendered = []
        self.loads = []
        self.left_at = None


class Simulation:
    """Runs a dispatcher and workers on an event queue, with a heartbeat every 5 s like the real worker."""

    def __init__(self, shots, workers, **options):
        self.now = 0.0
        self.dispatcher = Dispatcher(shots, expected_workers=len(workers), clock=lambda: self.now, **options)
        self.workers = workers
        self.ranges = {}  # range that a scene reveals when loaded
        self.stored = []  # every image received, duplicates included
        self.events, self.count = [], 0
        for worker in workers:
            self.at(worker.start, self.join, worker)

    def at(self, time, function, *args):
        self.count += 1
        heapq.heappush(self.events, (time, self.count, function, args))

    def run(self, limit=100_000.0):
        self.at(1, self.tick)
        while self.events and self.now < limit:
            self.now, _, function, args = heapq.heappop(self.events)
            function(*args)
        return self.now

    def over(self):
        return self.dispatcher.finished or self.dispatcher.error

    def tick(self):
        self.dispatcher.tick()
        if not self.over():
            self.at(self.now + 1, self.tick)

    def gone(self, worker):
        return worker.left_at is not None or (worker.dies_at is not None and self.now >= worker.dies_at)

    def join(self, worker):
        self.dispatcher.register(worker.name, worker.flavor)
        self.at(self.now + 5, self.heartbeat, worker)
        self.next(worker)

    def heartbeat(self, worker):
        if self.gone(worker):
            return
        order = self.dispatcher.heartbeat(worker.name)
        if order == "exit":
            worker.left_at = self.now
            return
        if order == "restart" and worker.hung:
            shot, frame = worker.hung
            worker.restarts += 1
            worker.compiled.clear()
            worker.hung = worker.loaded = None
            self.dispatcher.frame_failed(worker.name, shot, frame, "restarted")
            self.next(worker)
        self.at(self.now + 5, self.heartbeat, worker)

    def next(self, worker):
        if self.gone(worker):
            return
        order = self.dispatcher.next(worker.name)
        if order["do"] == "exit":
            worker.left_at = self.now
        elif order["do"] == "wait":
            self.at(self.now + order["seconds"], self.next, worker)
        elif order["do"] == "load":
            self.at(self.now + worker.load, self.loaded, worker, order["shot"], self.next, (worker,))
        elif worker.loaded != order["shot"]:
            render = (worker, order["shot"], order["frame"])
            self.at(self.now + worker.load, self.loaded, worker, order["shot"], self.render, render)
        else:
            self.render(worker, order["shot"], order["frame"])

    def loaded(self, worker, shot, then, args):
        if self.gone(worker):
            return
        worker.loaded = shot
        worker.loads.append(shot)
        self.dispatcher.loaded(worker.name, shot, worker.load)
        if shot in self.ranges:
            self.dispatcher.set_frames(shot, self.ranges[shot])
        then(*args)

    def render(self, worker, shot, frame):
        worker.hung = None
        if frame in worker.stuck_on:
            worker.hung = (shot, frame)
            return
        seconds = worker.seconds if shot in worker.compiled else worker.first
        worker.compiled.add(shot)
        worker.hung = (shot, frame) if seconds > 5 else None  # it can be stopped
        self.at(self.now + seconds, self.end_render, worker, shot, frame, seconds, worker.restarts)

    def end_render(self, worker, shot, frame, seconds, restarts):
        if self.gone(worker) or restarts != worker.restarts:
            return
        worker.hung = None
        if frame in worker.fails_on:
            self.dispatcher.frame_failed(worker.name, shot, frame, "CUDA out of memory")
        else:
            self.dispatcher.rendered(worker.name, shot, frame, seconds)
            worker.rendered.append((shot, frame))
            self.at(self.now + 0.3, self.store, shot, frame)
        self.next(worker)

    def store(self, shot, frame):
        self.stored.append((shot, frame))
        self.dispatcher.mark_done(shot, frame)


def frames(count):
    return list(range(1, count + 1))


def check_complete(simulation, shots):
    assert simulation.dispatcher.error is None
    assert simulation.dispatcher.done == {shot: set(numbers) for shot, numbers in shots.items()}


@pytest.mark.parametrize("count", [1, 4, 20])
def test_all_frames_once_and_balanced(count):
    workers = [SimulatedWorker(f"w{i}") for i in range(count)]
    simulation = Simulation({"a": frames(200)}, workers)
    end = simulation.run()
    check_complete(simulation, {"a": frames(200)})
    assert len(simulation.stored) == 200
    assert end < 3 + 200 / count + 8


def test_temporal_locality():
    workers = [SimulatedWorker(f"w{i}") for i in range(4)]
    Simulation({"a": frames(200)}, workers).run()
    following = sum(b[1] == a[1] + 1 for w in workers for a, b in zip(w.rendered, w.rendered[1:]))
    assert following > 200 * 0.85


def test_shots_are_spread_and_rarely_reloaded():
    shots = {name: frames(40) for name in "abcd"}
    workers = [SimulatedWorker(f"w{i}") for i in range(4)]
    simulation = Simulation(shots, workers)
    simulation.run()
    check_complete(simulation, shots)
    assert {w.loads[0] for w in workers} == set("abcd")
    assert sum(len(w.loads) for w in workers) <= 6


def test_late_worker_gets_fewer_frames():
    workers = [SimulatedWorker("w0"), SimulatedWorker("w1"), SimulatedWorker("late", start=40)]
    simulation = Simulation({"a": frames(100)}, workers)
    simulation.run()
    check_complete(simulation, {"a": frames(100)})
    assert 0 < len(workers[2].rendered) < len(workers[0].rendered) / 2


def test_worker_that_comes_too_late_leaves_at_once():
    workers = [SimulatedWorker("w0"), SimulatedWorker("w1"), SimulatedWorker("late", start=50.5, load=10)]
    simulation = Simulation({"a": frames(100)}, workers)
    simulation.run()
    check_complete(simulation, {"a": frames(100)})
    assert workers[2].rendered == [] and workers[2].left_at < 55  # stayed as the spare


def test_dead_worker_is_replaced():
    workers = [SimulatedWorker("w0"), SimulatedWorker("w1"), SimulatedWorker("dies", dies_at=20.5)]
    simulation = Simulation({"a": frames(150)}, workers)
    simulation.run()
    check_complete(simulation, {"a": frames(150)})
    assert "no sign of life" in simulation.dispatcher.workers["dies"].note


def test_worker_dying_on_the_last_frame():
    """The spare worker is there for that."""
    workers = [SimulatedWorker("w0", seconds=5), SimulatedWorker("dies", seconds=5, dies_at=26)]
    simulation = Simulation({"a": frames(10)}, workers)
    simulation.run()
    check_complete(simulation, {"a": frames(10)})


def test_stuck_frame_is_given_to_another_worker():
    workers = [SimulatedWorker("w0", stuck_on={20}), SimulatedWorker("w1"), SimulatedWorker("w2")]
    simulation = Simulation({"a": frames(90)}, workers)
    end = simulation.run()
    check_complete(simulation, {"a": frames(90)})
    assert simulation.dispatcher.reissued == 1 and end < 65


def test_everybody_stuck_restarts_then_fails():
    workers = [SimulatedWorker("w0", stuck_on={5}), SimulatedWorker("w1", stuck_on={5})]
    simulation = Simulation({"a": frames(10)}, workers, frame_timeout=60)
    simulation.run()
    assert "Frame 5 of a failed 3 times" in simulation.dispatcher.error


def test_failing_frame_moves_to_another_worker():
    workers = [SimulatedWorker("w0", fails_on=set(frames(100))), SimulatedWorker("w1")]
    simulation = Simulation({"a": frames(30)}, workers, max_attempts=3)
    simulation.run()
    check_complete(simulation, {"a": frames(30)})
    assert not workers[0].rendered


def test_frame_failing_everywhere_ends_the_run():
    workers = [SimulatedWorker(f"w{i}", fails_on={7}) for i in range(3)]
    simulation = Simulation({"a": frames(500)}, workers)
    end = simulation.run()
    assert "Frame 7 of a failed 3 times. Last error: CUDA out of memory" in simulation.dispatcher.error
    assert end < 250 and all(w.left_at for w in workers)


def test_slow_worker_does_not_hold_the_end():
    fast = [SimulatedWorker(f"l4-{i}", seconds=1) for i in range(3)]
    slow = SimulatedWorker("t4", seconds=12, flavor="t4-small")
    simulation = Simulation({"a": frames(120)}, [*fast, slow])
    end = simulation.run()
    check_complete(simulation, {"a": frames(120)})
    assert end < 3 + 120 / 3.08 + 6


def test_idle_workers_leave_at_once():
    workers = [SimulatedWorker("w0", seconds=60), *(SimulatedWorker(f"w{i}", seconds=60) for i in range(1, 6))]
    simulation = Simulation({"a": frames(7)}, workers)
    simulation.run()
    check_complete(simulation, {"a": frames(7)})
    leaving = sorted(w.left_at for w in workers)
    assert leaving[3] <= 64  # one renders the 7th frame, one is spare, the others left


def test_nobody_comes():
    simulation = Simulation({"a": frames(5)}, [SimulatedWorker("w0", start=10**6)], start_timeout=600)
    simulation.run(limit=2000)
    assert "never started" in simulation.dispatcher.error


def test_unknown_range_comes_from_the_scene():
    workers = [SimulatedWorker(f"w{i}") for i in range(4)]
    simulation = Simulation({"a": None, "b": None}, workers)
    simulation.ranges = {"a": frames(30), "b": frames(10)}
    simulation.run()
    check_complete(simulation, simulation.ranges)


def test_resume_renders_only_what_is_missing():
    simulation = Simulation({"a": []}, [SimulatedWorker("w0"), SimulatedWorker("w1")])
    for frame in range(1, 90):
        if frame % 7:
            simulation.dispatcher.mark_done("a", frame)
    simulation.dispatcher.set_frames("a", frames(100))
    simulation.run()
    assert simulation.dispatcher.done["a"] == set(frames(100))
    assert len(simulation.stored) == 12 + 11


def test_hold_keeps_workers_for_more_frames():
    worker = SimulatedWorker("w0")
    simulation = Simulation({"a": [1, 50, 100]}, [worker], hold=True)
    simulation.at(20, simulation.dispatcher.set_frames, "a", [25])
    simulation.at(30, setattr, simulation.dispatcher, "hold", False)
    simulation.run(limit=60)
    assert [frame for _, frame in worker.rendered] == [1, 50, 100, 25]
    assert 30 <= worker.left_at <= 31


def test_fast_upload_does_not_lose_frames_on_exit():
    """A worker asks for work while its last upload runs: the frame must not be given back."""
    simulation = Simulation({"a": frames(3)}, [SimulatedWorker("w0")])
    simulation.run()
    assert simulation.stored == [("a", 1), ("a", 2), ("a", 3)]


def test_a_first_frame_that_compiles_its_kernels_is_not_stopped():
    """60 s for the first frame of a shot, about 6 s for the next ones, like a real film on 23 GPUs: near its end, workers
    that changed shot were stopped again and again. Nobody is, and nobody renders the same twice."""
    workers = [SimulatedWorker(f"w{i}", seconds=4 + i / 3, first=60, load=3) for i in range(12)]
    shots = {f"s{number}": frames(30 + 11 * number) for number in range(8)}
    simulation = Simulation(shots, workers)
    simulation.run()
    check_complete(simulation, shots)
    assert simulation.dispatcher.reissued == 0 and not any(w.restarts for w in workers)


def test_a_slow_stretch_of_a_shot_is_not_stopped():
    now = [0.0]
    dispatcher = Dispatcher({"a": frames(100)}, clock=lambda: now[0])
    dispatcher.register("w", "gpu")
    for seconds in (30, 5, 40, 5, 5, 5, 5, 5):  # the 40 s frame is one of this shot
        frame = dispatcher.next("w")["frame"]
        dispatcher.loaded("w", "a", 1)
        now[0] += seconds
        dispatcher.rendered("w", "a", frame, seconds)
        dispatcher.mark_done("a", frame)
    dispatcher.next("w")
    dispatcher.mark_done("a", dispatcher.workers["w"].current[1])  # even when somebody else has it
    now[0] += 45
    assert dispatcher.heartbeat("w") == "ok"
    now[0] += 30
    assert dispatcher.heartbeat("w") == "restart"


def crash_everywhere(dispatcher, names, times):
    for _ in range(times):
        for name in names:
            order = dispatcher.next(name)
            if order["do"] == "render":
                dispatcher.load_crashed(name, order["shot"], order["frame"], "code -9")


def test_a_shot_that_one_worker_cannot_open_goes_to_the_others():
    dispatcher = Dispatcher({"a": frames(10)}, expected_workers=2)
    for name in ("bad", "good"):
        dispatcher.register(name, "gpu")
    order = dispatcher.next("good")
    dispatcher.loaded("good", "a", 1)
    crash_everywhere(dispatcher, ["bad"], 1)
    assert not dispatcher.error and dispatcher.next("bad")["do"] != "render"  # it leaves the shot to the other one
    dispatcher.rendered("good", "a", order["frame"], 1.0)
    dispatcher.mark_done("a", order["frame"])
    dispatcher.worker_left("good")
    dispatcher.register("late", "gpu")
    crash_everywhere(dispatcher, ["late"], 5)
    assert not dispatcher.error
    crash_everywhere(dispatcher, ["late"], 3)  # nobody else is left, and that has an end
    assert "nobody can open it any more" in dispatcher.error


def test_a_shot_that_nobody_can_open_ends_the_run():
    dispatcher = Dispatcher({"a": frames(500)}, expected_workers=4)
    names = [f"w{i}" for i in range(4)]
    for name in names:
        dispatcher.register(name, "gpu")
    crash_everywhere(dispatcher, names, 1)
    assert "a cannot be rendered, nobody could open it:\ncode -9" in dispatcher.error


def test_a_load_that_we_stopped_ourselves_counts_for_nothing():
    dispatcher = Dispatcher({"a": [1, 2]}, expected_workers=1)
    dispatcher.register("w", "gpu")
    frame = dispatcher.next("w")["frame"]
    dispatcher.mark_done("a", frame)  # by another worker
    for _ in range(5):
        dispatcher.load_crashed("w", "a", frame, "code -9")
    assert not dispatcher.error and dispatcher.next("w")["do"] == "render"
