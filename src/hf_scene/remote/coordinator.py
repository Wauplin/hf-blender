"""One per run: hands out frames over HTTP, stores them in the bucket, runs the finish step, reports progress.

    python3 -m hf_scene.remote.coordinator <project folder> <run> <run folder> [--solo]

It is always a CPU job: no GPU waits for a video to be encoded. `--solo` also starts a worker here, for the tests. The job needs no token: the bucket
is mounted. Everything it knows is in `runs/<run>/state.json`, rewritten every few seconds.
"""

import importlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from .. import made_of
from . import probe
from .budget import Budget
from .dispatch import Dispatcher
from .finish import FinishContext, RunFailed
from .worker import Blender, BlenderDied, Gpu

PORT = int(os.environ.get("HFS_PORT", 8765))
WORK = Path(os.environ.get("HFS_WORK", "/tmp/hfs"))  # local disk
STATE_SECONDS = 3
CHECKERS = 4  # Blender processes that open new scenes at once, before the GPUs start
REMEMBERED = 50  # replies of each worker, to give them again when they were lost


class Coordinator:
    def __init__(self, project: Path, run: str, run_folder: Path):
        self.project, self.run, self.run_folder = project, run, run_folder
        self.job = json.loads((self.run_folder / "job.json").read_text())
        self.options = self.job["options"]
        self.shots = {shot["name"]: shot for shot in self.job["shots"]}
        self.local = WORK / "frames"
        self.started = time.time()
        self.budget = Budget(self.options, os.environ.get("JOB_ID", ""), self.started)
        self.replies: dict[str, dict[str, dict]] = {}  # worker -> number of its call -> what we answered
        self.stage, self.status, self.error = "waiting for workers", "running", None
        self.times: dict[str, float] = {}
        self.info: dict[str, dict] = {}
        self.printed: dict[str, list[str]] = {}  # what build(ctx) printed
        self.timings: dict[str, dict[int, dict]] = {name: {} for name in self.shots}
        self.wanted: dict[str, list[int]] = {name: [] for name in self.shots}
        self.reused = 0
        self.capped, self.capped_since = False, None
        self.workers: dict[str, dict] = {}  # what the dispatcher does not need: job id, device, times
        self.places: dict[str, dict] = {}  # shot -> flavor, device, seconds to load it on its latest worker
        self.trials: dict[str, dict | None] = {}  # shot -> result of Worker.trial, None while it is wanted
        self.trial_order: dict | None = None
        self.result: dict | None = None
        self.checked = not self.options["check_scenes"]
        self.changed = threading.Condition()  # guards everything above and the dispatcher
        self.dispatcher = Dispatcher(
            {name: None for name in self.shots},
            expected_workers=self.options["workers"],
            max_attempts=self.options["max_attempts"],
            hold=self.options["on_request"],
            start_timeout=self.options["start_timeout"],
        )
        self.stored = {name: self._stored_frames(shot) for name, shot in self.shots.items()}
        for name, shot in self.shots.items():
            (self.local / name).mkdir(parents=True, exist_ok=True)
            known = self._read_json(self.project / "shots" / shot["key"] / "shot.json").get("info")
            if known:
                self.info[name] = known
            if known or (shot["frames"] and not self.options["on_request"]):  # a probe first opens the scene
                self.set_range(name, shot["frames"] or known["frames"])

    # ---- frames

    def frame_path(self, shot: str, frame: int) -> Path:
        return self.local / shot / f"{frame:04d}.{self.extension(shot)}"

    def extension(self, shot: str) -> str:
        return self.shots[shot]["settings"].get("format", "png")

    def bucket_frames(self, shot: str) -> Path:
        return self.project / "shots" / self.shots[shot]["key"] / "frames"

    def _stored_frames(self, shot: dict) -> set[int]:
        folder = self.project / "shots" / shot["key"] / "frames"
        extension = shot["settings"].get("format", "png")
        return {int(path.stem) for path in folder.glob(f"*.{extension}")} if folder.is_dir() else set()

    def set_range(self, shot: str, frame_range: list[int]) -> None:
        first, last = frame_range
        frames = (
            []
            if self.options["on_request"]
            else self.shots[shot]["only"] or range(first, last + 1, self.shots[shot].get("step", 1))
        )
        self._want(shot, list(frames))

    def _want(self, shot: str, frames: list[int]) -> None:
        """Take the frames that the bucket already has, ask the dispatcher for the others."""
        measuring = self.options["on_request"]  # a probe wants the time, not the image
        reusable = [] if measuring else [frame for frame in frames if frame in self.stored[shot]]
        with ThreadPoolExecutor(32) as pool:
            good = [f for f, ok in zip(reusable, pool.map(lambda f: self._fetch(shot, f), reusable)) if ok]
        self.reused += len(good)
        for frame in good:
            self.dispatcher.mark_done(shot, frame)
        self.wanted[shot] = sorted({*self.wanted[shot], *frames})
        self.dispatcher.set_frames(shot, frames)

    def _fetch(self, shot: str, frame: int) -> bool:
        source, target = self.bucket_frames(shot) / f"{frame:04d}.{self.extension(shot)}", self.frame_path(shot, frame)
        try:
            shutil.copyfile(source, target)
        except OSError:
            return False
        return is_complete(target.read_bytes())

    def request(self, shot: str, frames: list[int]) -> None:
        with self.changed:
            self._want(shot, frames)
            self.changed.notify_all()

    def trial(self, shot: str, frames: list[int]) -> dict:
        """Ask the worker of a probe to render `frames` in several processes at once, and wait for what it measured."""
        with self.changed:
            self.trials[shot], self.trial_order = None, {"shot": shot, "frames": frames}
        return self.wait(lambda: self.trials[shot])

    # ---- waiting, for the finish step

    def wait(self, ready: Callable):
        """Block until `ready()` is truthy and return it. Raises RunFailed when the run failed."""
        with self.changed:
            while not (value := ready()):
                if self.dispatcher.error:
                    raise RunFailed(self.dispatcher.error)
                self.changed.wait(1)
            return value

    # ---- HTTP calls of the workers

    def handle(self, path: str, query: dict, body: bytes) -> dict:
        worker, shot = query["worker"], query.get("shot", "")
        frame = int(query["frame"]) if query.get("frame") else None
        if path == "frame":  # harmless when it comes twice
            return self._store(worker, shot, frame, body)
        with self.changed:
            replies, number = self.replies.setdefault(worker, {}), query.get("call")
            if number in replies:
                return replies[number]
            answer = self._answer(path, worker, shot, frame, query, body)
            if number is not None:
                replies[number] = answer
                if len(replies) > REMEMBERED:
                    del replies[next(iter(replies))]
            if path != "heartbeat":
                self.changed.notify_all()
            return answer

    def _answer(self, path: str, worker: str, shot: str, frame: int | None, query: dict, body: bytes) -> dict:
        if path == "register":
            return self._register(worker, query)
        if worker not in self.dispatcher.workers:
            return {"do": "exit"}
        answer = {}
        if path == "next":
            answer = self.dispatcher.next(worker)
            if answer["do"] == "wait" and self.trial_order:
                answer, self.trial_order = {"do": "trial", **self.trial_order}, None
        elif path == "heartbeat":
            answer = {"do": self.dispatcher.heartbeat(worker)}
            if answer["do"] == "restart":
                shot, frame = self.dispatcher.workers[worker].current
                done = frame in self.dispatcher.done[shot]
                answer |= {"shot": shot, "frame": frame}
                answer["why"] = "was finished by another worker" if done else "takes far too long"
        elif path == "trial":
            self.trials[shot] = json.loads(body)
        elif path == "crowded":
            report = json.loads(body)
            self.log(f"worker {worker} stops, too many processes for the memory: {report['error']}")
            self.dispatcher.worker_left(worker, "not enough memory for one more process", blame=False)
        elif path == "leaving":
            self.dispatcher.worker_left(worker, query.get("note", "its job was cancelled"))
        elif path == "loaded":
            self._loaded(worker, shot, json.loads(body))
        elif path == "rendered":
            self._rendered(worker, shot, frame, json.loads(body))
        elif path in ("frame_failed", "load_failed"):
            self._failed(path, worker, shot, frame, json.loads(body))
        if not self.dispatcher.workers[worker].alive:
            self.workers[worker].setdefault("ended", time.time())
        return answer

    def _register(self, worker: str, query: dict) -> dict:
        now = time.time()
        self.workers[worker] = {"job": query["job"], "flavor": query["flavor"], "joined": now}
        self.dispatcher.register(worker, query["flavor"], query["job"])
        self.times.setdefault("first_worker", now)
        self.log(f"worker {worker} ({query['flavor']}) joined")
        if self.dispatcher.finished and not self.dispatcher.hold:
            self.dispatcher.worker_left(worker, "came after the last frame")
            self.workers[worker]["ended"] = now
            return {"do": "exit"}
        return self.job | {"known": list(self.info)}

    def _loaded(self, worker: str, shot: str, report: dict) -> None:
        info = report["info"]
        load_seconds = round(report["seconds"], 2)
        self.workers[worker].update(device=info.pop("device"), load_seconds=load_seconds)
        place = self.workers[worker]
        self.places[shot] = {"flavor": place["flavor"], "device": place["device"], "load": load_seconds}
        self.dispatcher.loaded(worker, shot, report["seconds"])
        self._learn(shot, info)

    def _learn(self, shot: str, info: dict) -> None:
        """The scene was opened for the first time: keep what it says, for this run and the next ones."""
        self.printed.setdefault(shot, info.pop("printed", []))
        if shot not in self.info:
            self.log(f"{shot}: {info}")
            self.info[shot] = info
            description = {**self.shots[shot], "info": info}
            self._write_json(self.project / "shots" / self.shots[shot]["key"] / "shot.json", description)
        if shot in self.dispatcher.unknown:
            self.set_range(shot, info["frames"])

    def _rendered(self, worker: str, shot: str, frame: int, timing: dict) -> None:
        self.dispatcher.rendered(worker, shot, frame, timing["seconds"])
        self.timings[shot].setdefault(frame, {**timing, "worker": worker})
        self.workers[worker]["vram_mb"] = timing["vram_mb"]
        self.stage = "rendering"

    def _store(self, worker: str, shot: str, frame: int, image: bytes) -> dict:
        """Outside of the lock: many frames may arrive together. Written twice: locally for the finish step, bucket."""
        if not is_complete(image):
            with self.changed:
                self.dispatcher.frame_failed(worker, shot, frame, "the image arrived incomplete")
            return {}
        path = self.frame_path(shot, frame)
        temporary = path.with_suffix(f".{worker}")
        temporary.write_bytes(image)
        temporary.rename(path)
        folder = self.bucket_frames(shot)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / path.name).write_bytes(image)
        with self.changed:
            self.dispatcher.mark_done(shot, frame)
            self.times.setdefault("first_frame", time.time())
            self.times["last_frame"] = time.time()
            self.changed.notify_all()
        return {}

    def _failed(self, what: str, worker: str, shot: str, frame: int | None, report: dict) -> None:
        where = f"{shot}, while opening it" if what == "load_failed" else f"{shot} frame {frame}"
        self.log(f"worker {worker}: {where} failed ({report['kind']}): {report['error']}")
        logs = self.run_folder / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        name = f"error-{shot}-{'load' if what == 'load_failed' else frame}-{worker}.log"
        (logs / name).write_text(f"{where}\n{report['error']}\n\n--- Blender log\n{report['log']}\n")
        if report["kind"] == "scene":
            self.dispatcher.fail(f"{shot} cannot be rendered:\n{report['error']}")
        elif report["kind"] == "crash":
            tail = "\n".join(report["log"].splitlines()[-15:])
            self.dispatcher.load_crashed(worker, shot, frame, f"{report['error']}\n--- Blender log ({name})\n{tail}")
        elif report["kind"] == "gpu":
            self.dispatcher.worker_left(worker, report["error"])
        else:
            tail = "\n".join(report["log"].splitlines()[-15:])
            self.dispatcher.frame_failed(worker, shot, frame, f"{report['error']}\n--- Blender log ({name})\n{tail}")

    # ---- running

    def main(self, solo: bool) -> int:
        signal.signal(signal.SIGTERM, self._cancelled)
        server = Server(("0.0.0.0", PORT), Handler)
        server.coordinator = self
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.log(f"run {self.job['run']}: {len(self.shots)} shot(s), {self.reused} frame(s) already in the bucket")
        if solo and not (self.dispatcher.finished and not self.dispatcher.hold):
            command = [sys.executable, "-m", "hf_scene.remote.worker", f"http://localhost:{server.server_address[1]}"]
            subprocess.Popen([*command, str(self.project), self.run])
        if self.options["check_scenes"]:
            self._check_scenes()
        finishing = threading.Thread(target=self._finish, daemon=True)
        finishing.start()
        self.write_state()
        written = time.monotonic()
        while finishing.is_alive() and not self._over_budget():
            finishing.join(0.5)
            with self.changed:
                self.dispatcher.tick()
                self._check_spend()
                for name, worker in self.workers.items():
                    if not self.dispatcher.workers[name].alive:
                        worker.setdefault("ended", time.time())
            if time.monotonic() - written > STATE_SECONDS:
                self.write_state()
                written = time.monotonic()
        if not self.options["on_request"]:
            try:
                self._keep_times()
            except Exception:  # a convenience must not fail a finished run
                self.log(traceback.format_exc())
        self.status = "failed" if self.error else "done"
        self.stage = self.status
        self.times["ended"] = time.time()
        self.write_state()  # late workers read it and leave
        self._dismiss_workers()
        self.write_state()
        self.log(f"{self.status}. {self.error or json.dumps(self.result)}")
        return 1 if self.error else 0

    def _check_scenes(self) -> None:
        """Open every new scene here, on a cheap CPU: the launcher starts the GPUs only once `checked` is true."""
        self.stage = "checking scenes"
        self.write_state()
        todo = [name for name in self.shots if name not in self.info]

        def check() -> None:
            blender = Blender(Gpu())
            while todo and not self.dispatcher.error:
                try:
                    name = todo.pop(0)
                except IndexError:
                    break
                shot = self.shots[name]
                folder = self.project / "shots" / shot["key"] / "src"
                try:
                    answer = blender.ask(cmd="load", shot=shot, folder=str(folder), allow_cpu=True)
                except BlenderDied as error:
                    answer = {"ok": False, "error": f"{error}\n{blender.tail(15)}"}
                with self.changed:
                    if not answer["ok"]:
                        self.log(answer["error"])
                        self.dispatcher.fail(f"{name} cannot be rendered:\n{answer['error']}")
                        break
                    answer["info"].pop("device")
                    self._learn(name, answer["info"])
            blender.kill()

        with ThreadPoolExecutor(CHECKERS) as pool:
            for checker in [pool.submit(check) for _ in range(min(CHECKERS, len(todo)))]:
                checker.result()
        self.checked, self.stage = True, "waiting for workers"
        self.dispatcher.started = self.dispatcher.clock()

    def _finish(self) -> None:
        """Run the finish function, then copy what it made. Any error ends the run with a readable reason."""
        out = WORK / "out"
        out.mkdir(parents=True, exist_ok=True)
        try:
            module, _, function = self.job["finish"]["function"].partition(":")
            context = FinishContext(self, self.job["finish"]["params"], out)
            result = getattr(importlib.import_module(module), function)(context) or {}
            self.wait(lambda: self.dispatcher.finished)
            self._add_records(out, result)
            if any(out.iterdir()):
                shutil.copytree(out, self.run_folder / "out", copy_function=shutil.copyfile, dirs_exist_ok=True)
                self._publish(out, result)
            self.times["finished"] = time.time()
            self.result = result
        except RunFailed as error:
            self.error = str(error)
        except Exception:
            finish = self.job["finish"]["function"]
            self.error = (
                f"The finish step {finish} failed (rendered frames are safe):\n{traceback.format_exc(limit=-5)}"
            )
        finally:
            with self.changed:
                self.dispatcher.hold = False
                if self.error:
                    self.dispatcher.fail(self.error)

    def _add_records(self, out: Path, result: dict) -> None:
        """What the scenes wrote down (kit.record): made-of.json, and the same in the pictures and the videos."""
        if records := made_of.records(self.shots, self.info, result.get("images")):
            result["made_of"] = records
            try:
                made_of.deliver(out, records)
            except Exception:  # the pictures are good, and result has the records
                self.log(traceback.format_exc())

    def _publish(self, out: Path, result: dict) -> None:
        """What people look at, always at the same place of the project: latest/film.mp4, latest/draft.mp4, latest/stills/,
        latest/images/. Each finished picture stays there until another one of its name comes."""
        name, latest, published = self.job.get("publish"), self.project / "latest", []
        try:
            if name == "stills":
                shutil.rmtree(latest / name, ignore_errors=True)
                published = [(image, f"{name}/{image}") for image in result.get("images", [])]
            elif name == "images":
                published = [(row["file"], f"images/{row['file']}") for row in result["images"]]
                self._add_images(latest / "images", result["images"])
            elif name and result.get("images"):  # a draft of pictures
                published = [(result["contact"], f"{name}.jpg")]
            elif name and result.get("video"):
                stem = Path(result["video"]).stem.split("-")[0]  # film.mp4, and film-9x16.mp4 for another format
                published = [(file.name, name + file.name[len(stem) :]) for file in sorted(out.glob(f"{stem}*.mp4"))]
            if (out / made_of.FILE).is_file() and name in ("images", "film"):
                (latest / name if name == "images" else latest).mkdir(parents=True, exist_ok=True)
                made_of.keep(latest / (f"images/{made_of.FILE}" if name == "images" else f"film-{made_of.FILE}"), result["made_of"], anew=name == "film")
            for source, target in published:
                (latest / target).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(out / source, latest / target)
            result["latest"] = [f"latest/{target}" for _, target in published]
        except OSError as error:  # the run has its files anyway
            self.log(f"cannot write latest/: {error}")

    def _add_images(self, folder: Path, rows: list[dict]) -> None:
        """images.json of latest/images/ says how each picture there was made."""
        folder.mkdir(parents=True, exist_ok=True)
        before = {row["file"]: row for row in self._read_json(folder / "images.json").get("images", [])}
        before |= {row["file"]: {**row, "made_in": self.job["run"]} for row in rows}
        self._write_json(folder / "images.json", {"images": list(before.values())})

    def _keep_times(self) -> None:
        """A shot rendered without an estimate leaves its times for the next one."""
        slower: dict[str, dict[int, float]] = {}  # by flavor, from the shots whose frames say it
        todo = []
        for name, shot in self.shots.items():
            path = self.project / "shots" / shot["key"] / "probe.json"
            by_flavor: dict[str, dict] = {}
            for frame, timing in list(self.timings[name].items()):
                by_flavor.setdefault(self.workers[timing["worker"]]["flavor"], {})[frame] = timing
            for flavor, timings in by_flavor.items():
                shared = self.options.get("procs", {}).get(flavor, 1) > 1  # these frames waited for each other
                if shared or flavor in self._read_json(path).get("flavors", {}):
                    continue
                own = probe.slowdowns(timings)
                slower[flavor] = {**own, **slower.get(flavor, {})}
                todo.append((name, path, flavor, timings, own))
        for name, path, flavor, timings, own in todo:
            span = (self.wanted[name][0], self.wanted[name][-1])
            if measured := probe.from_render(timings, span, slower={**slower[flavor], **own}):
                place = {key: self.places[name][key] for key in ("load", "device")}
                probe.add(path, flavor, {**measured, **place, "run": self.job["run"]})

    def _dismiss_workers(self) -> None:
        """Stay a moment, so that workers hear that they can leave."""
        deadline = time.monotonic() + 12
        while self.dispatcher.alive() and time.monotonic() < deadline:
            time.sleep(0.2)

    def _cancelled(self, *_) -> None:
        self.status = self.stage = "stopped"
        self.write_state()
        os._exit(143)

    # ---- money and state

    def spend(self) -> float:
        """Dollars so far, see budget.py."""
        return self.budget.spend(list(self.workers.values()), time.time())

    def _check_spend(self) -> None:
        """Also while the finish step runs: a frame that is asked for, or `wait`, then raises."""
        if self.dispatcher.error:
            return
        left = 0 if self.dispatcher.finished else self.dispatcher.total - sum(map(len, self.dispatcher.done.values()))
        coming = self.dispatcher.clock() - self.dispatcher.started < self.dispatcher.start_timeout
        if self.budget.must_stop(list(self.workers.values()), time.time(), left, coming):
            what = "render only the rest" if left else "finish from them"
            self.capped = True
            self.dispatcher.fail(
                f"Stopped at ${self.spend():.3f}: one more minute could cross the cap of ${self.budget.cap:.2f}. "
                f"Finished frames are saved: launch it again with a new --max-usd to {what}."
            )

    def _over_budget(self) -> bool:
        """The cap is reached, and the finish step had the time to notice: it does not wait for anything, leave it."""
        if not self.capped:
            return False
        self.capped_since = self.capped_since or time.monotonic()
        if time.monotonic() - self.capped_since < 2:
            return False
        self.error = self.error or self.dispatcher.error
        return True

    def write_state(self) -> None:
        with self.changed:
            done = {name: self.dispatcher.done[name] & set(self.wanted[name]) for name in self.shots}
            workers = [
                {
                    "id": name,
                    **{k: v for k, v in extra.items()},
                    "alive": self.dispatcher.workers[name].alive,
                    "frames": self.dispatcher.workers[name].frames,
                    "note": self.dispatcher.workers[name].note,
                }
                for name, extra in self.workers.items()
            ]
            state = {
                "run": self.job["run"],
                "status": self.status,
                "stage": self.stage,
                "error": self.error or self.dispatcher.error,
                "checked": self.checked,
                "frames": {
                    "done": sum(map(len, done.values())),
                    "total": sum(map(len, self.wanted.values())),
                    "known": not self.dispatcher.unknown,
                    "reused": self.reused,
                    "reissued": self.dispatcher.reissued,
                },
                "spend_usd": round(self.spend(), 5),
                "times": {"started": self.started, "updated": time.time(), **self.times},
                "workers": workers,
                "shots": {
                    name: {
                        "info": self.info.get(name),
                        "place": self.places.get(name),
                        "timings": self.timings[name],
                        "printed": self.printed.get(name, []),
                    }
                    for name in self.shots
                },
                "finish": self.result,
                "missing": self._missing(done) if self.stage in ("failed", "stopped") else {},
            }
            text = json.dumps(state)
        try:
            (self.run_folder / "state.json").write_text(text)
        except OSError as error:
            self.log(f"cannot write state.json: {error}")

    def _missing(self, done: dict[str, set[int]]) -> dict[str, list[int]]:
        return {name: left for name in self.shots if (left := sorted(set(self.wanted[name]) - done[name]))}

    @staticmethod
    def _read_json(path: Path) -> dict:
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _write_json(path: Path, data: dict) -> None:
        path.write_text(json.dumps(data, indent=1))

    @staticmethod
    def log(*parts) -> None:
        print(time.strftime("%H:%M:%S"), *parts, flush=True)


def is_complete(image: bytes) -> bool:
    """Whether a PNG or a JPG has its end marker (EXR: is not empty)."""
    if image.startswith(b"\x89PNG"):
        return image.endswith(b"IEND\xaeB`\x82")
    if image.startswith(b"\xff\xd8"):
        return image.rstrip(b"\0").endswith(b"\xff\xd9")
    return len(image) > 0


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256
    coordinator: Coordinator


class Handler(BaseHTTPRequestHandler):
    server: Server

    def do_POST(self) -> None:
        url = urlsplit(self.path)
        query = dict(parse_qsl(url.query, keep_blank_values=True))
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            answer, code = self.server.coordinator.handle(url.path.strip("/"), query, body), 200
        except Exception:
            traceback.print_exc()
            answer, code = {"error": "see the coordinator log"}, 500
        payload = json.dumps(answer).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_) -> None:
        pass


if __name__ == "__main__":
    sys.exit(Coordinator(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])).main(solo="--solo" in sys.argv))
