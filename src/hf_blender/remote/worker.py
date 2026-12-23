"""One GPU worker: asks the coordinator for frames, renders them in a Blender process that stays alive.

    python3 -m hf_blender.remote.worker <coordinator url> <project folder> <run>

A job with several GPUs runs one worker, hence one Blender, per GPU: that scales better than one frame on all GPUs.
"""

import collections
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HEARTBEAT_SECONDS = 5
COORDINATOR_LOST_SECONDS = 90
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the coordinator is on our own network


class CoordinatorGone(Exception):
    pass


class BlenderDied(Exception):
    pass


def log(*parts) -> None:
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


class Coordinator:
    """HTTP client. A short network problem is retried; a dead coordinator raises CoordinatorGone."""

    def __init__(self, url: str, worker: str, state_file: Path):
        self.url, self.worker, self.state_file = url, worker, state_file

    def call(self, path: str, body: bytes | None = None, patience: float = COORDINATOR_LOST_SECONDS, **query) -> dict:
        address = f"{self.url}/{path}?" + urllib.parse.urlencode({"worker": self.worker, **query})
        deadline = time.monotonic() + patience
        while True:
            try:
                request = urllib.request.Request(address, data=body or b"", method="POST")
                with OPENER.open(request, timeout=60) as response:
                    return json.load(response)
            except (OSError, urllib.error.URLError, json.JSONDecodeError) as error:
                if time.monotonic() > deadline or self.run_ended():
                    raise CoordinatorGone(f"{path}: {error}") from None
                time.sleep(1)

    def post(self, path: str, data: dict, **query) -> dict:
        return self.call(path, json.dumps(data).encode(), **query)

    def run_ended(self) -> bool:
        """The bucket knows it when this worker starts after the end of the run."""
        try:
            return json.loads(self.state_file.read_text())["status"] in ("done", "failed")
        except (OSError, ValueError, KeyError):
            return False


class Blender:
    """A Blender process running blender_host.py, spoken to through two pipes. Its output is kept for error reports."""

    def __init__(self, gpu: str | None):
        self.gpu = gpu
        self.process: subprocess.Popen | None = None
        self.log: collections.deque[str] = collections.deque(maxlen=400)

    def start(self) -> None:
        commands_read, commands_write = os.pipe()
        answers_read, answers_write = os.pipe()
        env = dict(os.environ)
        if self.gpu is not None:
            env["CUDA_VISIBLE_DEVICES"] = self.gpu
        host = Path(__file__).with_name("blender_host.py")
        threads = os.environ.get("CPU_CORES", "0")  # Blender sees the CPUs of the whole machine, not ours
        self.process = subprocess.Popen(
            [
                "blender",
                "-b",
                "-t",
                threads,
                "--factory-startup",
                "--enable-autoexec",
                "-noaudio",
                "--python-use-system-env",
            ]
            + ["--gpu-backend", "vulkan"]  # EEVEE without a display
            + [
                "--disable-crash-handler"
            ]  # it can hang: a crash must end the process, faulthandler prints the traceback
            + ["--python", str(host), "--", str(commands_read), str(answers_write)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            pass_fds=(commands_read, answers_write),
            env=env,
            text=True,
            errors="replace",
        )
        os.close(commands_read)
        os.close(answers_write)
        self.commands, self.answers = os.fdopen(commands_write, "w"), os.fdopen(answers_read)
        threading.Thread(target=self._keep_output, args=(self.process.stdout,), daemon=True).start()

    def _keep_output(self, stream) -> None:
        for line in stream:
            if not re.match(r"\s*$|Fra:\d+|.*\| (Rendering|Sample|Synchronizing|Updating)|.*\| Saved: ", line):
                self.log.append(line.rstrip())
                if line.startswith("Fatal Python error"):
                    # Blender crashed, but the process can take minutes to end (core dump of a GPU program)
                    threading.Timer(2, self.kill).start()
                if "Timeout (" in line:
                    log("Blender is stuck or slow, see the traceback:")
                if line.startswith(("Timeout (", "  File ")):
                    print(line.rstrip(), flush=True)

    def ask(self, **command) -> dict:
        if not self.process or self.process.poll() is not None:
            self.start()
        try:
            self.commands.write(json.dumps(command) + "\n")
            self.commands.flush()
            answer = self.answers.readline()
        except OSError:
            answer = ""
        if not answer:
            code = self.process.wait()
            raise BlenderDied(f"Blender crashed or was stopped (code {code}) during {command['cmd']}.")
        return json.loads(answer)

    def kill(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.kill()

    def tail(self, lines: int = 40) -> str:
        return "\n".join(list(self.log)[-lines:])


class Uploader:
    """Sends finished frames in the background, while the GPU renders the next one."""

    def __init__(self, coordinator: Coordinator):
        self.coordinator = coordinator
        self.error: Exception | None = None
        self.queue: queue.Queue = queue.Queue(maxsize=8)  # a slow network slows rendering down instead of filling disk
        for _ in range(2):
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        while True:
            path, query = self.queue.get()
            try:
                self.coordinator.call("frame", path.read_bytes(), **query)
                path.unlink()
            except Exception as error:
                self.error = error
            finally:
                self.queue.task_done()

    def send(self, path: Path, **query) -> None:
        if self.error:
            raise CoordinatorGone(f"upload failed: {self.error}")
        self.queue.put((path, query))


class Worker:
    def __init__(self, url: str, project: Path, run: str, name: str, gpu: str | None):
        self.name, self.gpu, self.project = name, gpu, project
        self.coordinator = Coordinator(url, name, project / "runs" / run / "state.json")
        self.blender = Blender(gpu)
        self.uploader = Uploader(self.coordinator)
        self.work = Path(os.environ.get("HFB_WORK", "/tmp/hfb")) / "workers" / name
        self.work.mkdir(parents=True, exist_ok=True)
        self.loaded: str | None = None
        self.warm: set[str] = set()
        self.vram_mb = 0
        self.stopping = False
        self.restarted = False

    def run(self) -> None:
        self.blender.start()  # Blender starts while we wait for the coordinator
        job = self.coordinator.call(
            "register", patience=600, flavor=os.environ.get("HF_JOB_FLAVOR", "local"), job=os.environ.get("JOB_ID", "")
        )
        if job.get("do") == "exit":
            return log("nothing left to do")
        self.options, self.shots = job["options"], {shot["name"]: shot for shot in job["shots"]}
        threading.Thread(target=self._heartbeat, daemon=True).start()
        if self.gpu is not None:
            threading.Thread(target=self._watch_vram, daemon=True).start()
        try:
            while (order := self.coordinator.call("next"))["do"] != "exit":
                if order["do"] == "wait":
                    time.sleep(order["seconds"])
                elif order["do"] == "load":
                    self.load(order["shot"])
                else:
                    self.render(order["shot"], order["frame"])
        finally:
            self.stopping = True
            self.blender.kill()

    def load(self, name: str) -> bool:
        """Bring the shot in memory. False: it failed and the coordinator knows."""
        if self.loaded == name:
            return True
        shot, started = self.shots[name], time.monotonic()
        folder = self.work / shot["key"]
        if not folder.exists():  # local copy: Blender reads files at random, the bucket mount is remote
            shutil.copytree(self.project / "shots" / shot["key"] / "src", folder)
        copied = time.monotonic() - started
        self.loaded = None
        try:
            answer = self.blender.ask(cmd="load", shot=shot, folder=str(folder), allow_cpu=self.options["allow_cpu"])
        except BlenderDied as error:
            answer = {"ok": False, "kind": "scene", "error": str(error)}
        if not answer["ok"]:
            log(f"{name}: {answer['error']}")
            self.report("load_failed", name, None, answer)
            return False
        self.loaded = name
        info = answer["info"]
        log(f"{name}: loaded in {copied:.1f}s copy + {answer['seconds']:.1f}s, {info['device']}, {info}")
        seconds = time.monotonic() - started
        self.coordinator.post("loaded", {"seconds": seconds, "copy_seconds": copied, "info": info}, shot=name)
        return True

    def render(self, name: str, frame: int) -> None:
        if not self.load(name):
            return
        shot = self.shots[name]
        path = self.work / f"{name}-{frame}.{shot['settings'].get('format', 'png')}"
        first = name not in self.warm
        try:
            extra = self.explore(frame, path) if first and self.options["on_request"] else {}
            answer = {**self.blender.ask(cmd="render", frame=frame, path=str(path)), **extra}
        except BlenderDied as error:
            answer = {"ok": False, "kind": "render", "error": str(error)}
            self.loaded = None
        if not answer["ok"]:
            if self.restarted:
                self.restarted = False
                answer["error"] = "Took too long: Blender was restarted. " + answer["error"]
            log(f"{name} frame {frame} failed: {answer['error']}")
            self.report("frame_failed", name, frame, answer)
            return
        self.warm.add(name)
        log(f"{name} frame {frame}: {answer['seconds']:.2f}s")
        timing = {"seconds": answer["seconds"], "first": int(first), "vram_mb": self.vram_mb}
        timing |= {key: value for key, value in answer.items() if key.endswith("_seconds")}
        self.coordinator.post("rendered", timing, shot=name, frame=frame)
        self.uploader.send(path, shot=name, frame=frame)

    def explore(self, frame: int, path: Path) -> dict:
        """Probes only: render the first frame three more times, to tell warm-up from steady speed and to see what half
        of the resolution or half of the samples would save. Failures show up in the real render that follows."""
        times = {}
        for key, change in (("first", {}), ("half_size", {"scale": 0.5}), ("half_samples", {"samples": 0.5})):
            answer = self.blender.ask(cmd="render", frame=frame, path=str(path), **change)
            times[f"{key}_seconds"] = answer.get("seconds")
        return times

    def report(self, what: str, shot: str, frame: int | None, answer: dict) -> None:
        data = {"kind": answer["kind"], "error": answer["error"], "log": self.blender.tail()}
        self.coordinator.post(what, data, shot=shot, frame="" if frame is None else frame)

    def leave(self) -> None:
        """Stop now and give the frames back, without waiting for the coordinator to notice."""
        self.blender.kill()
        try:
            self.coordinator.call("leaving", patience=0)
        except CoordinatorGone:
            pass

    def _heartbeat(self) -> None:
        while not self.stopping:
            time.sleep(HEARTBEAT_SECONDS)
            try:
                order = self.coordinator.call("heartbeat")["do"]
            except Exception as error:
                log(f"coordinator lost ({error}): stopping")
                order = "exit"
            if order == "restart":
                log("this frame is hopeless: restarting Blender")
                self.restarted = True
                self.blender.kill()
            elif order == "exit" and not self.stopping:
                log("the run is over")
                self.blender.kill()
                os._exit(0)

    def _watch_vram(self) -> None:
        query = ["nvidia-smi", f"--id={self.gpu}", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]
        while not self.stopping:
            try:
                self.vram_mb = max(self.vram_mb, int(subprocess.check_output(query, text=True)))
            except (OSError, ValueError, subprocess.SubprocessError):
                return
            time.sleep(1)


def list_gpus() -> list[str]:
    try:
        output = subprocess.check_output(["nvidia-smi", "--query-gpu=index", "--format=csv,noheader"], text=True)
        return output.split()
    except (OSError, subprocess.SubprocessError):
        return []


def main(url: str, project: str, run: str) -> int:
    gpus = list_gpus()
    job = os.environ.get("JOB_ID", str(os.getpid()))[-6:]
    log(f"worker {job}: {os.environ.get('HF_JOB_FLAVOR')}, {len(gpus)} GPU")
    codes, workers = [], []

    def cancelled(*_) -> None:
        """Without a handler, the main process of a container ignores SIGTERM: a cancelled job would go on for a minute,
        and be billed for it."""
        log("cancelled")
        for worker in workers:
            worker.leave()
        os._exit(143)

    signal.signal(signal.SIGTERM, cancelled)

    def one(name: str, gpu: str | None) -> None:
        try:
            workers.append(Worker(url, Path(project), run, name, gpu))
            workers[-1].run()
            codes.append(0)
        except CoordinatorGone as error:
            over = workers[-1].coordinator.run_ended()
            log("the run is over" if over else f"coordinator gone: {error}")
            codes.append(0 if over else 1)
        except Exception:
            traceback.print_exc()
            codes.append(1)

    names = [(f"{job}-{gpu}" if len(gpus) > 1 else job, gpu) for gpu in gpus] or [(job, None)]
    threads = [threading.Thread(target=one, args=item) for item in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return max(codes, default=1)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
