"""One GPU worker: asks the coordinator for frames, renders them in a Blender process that stays alive.

    python3 -m hf_scene.remote.worker <coordinator url> <project folder> <run>

A job with several GPUs runs one worker, hence one Blender, per GPU: that scales better than one frame on all GPUs. On a
light scene, one Blender keeps a GPU busy for a small part of the time: then several workers share each GPU
(`options.procs` of the job, or as many as help, see ramp.py). Workers of a job are independent: when one crashes, the others go on.
"""

import collections
import itertools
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
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from statistics import mean

from ..planner import MAX_PROCS, fits_memory
from .ramp import Ramp

HEARTBEAT_SECONDS = 5
COORDINATOR_LOST_SECONDS = 90
LEAD_SECONDS = 90
SILENT_SECONDS = 180  # state.json is written every 3 s, and reaches other machines within about 30 s
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the coordinator is on our own network
# errors after which a Blender process never renders again
GPU_LOST = re.compile(r"CUDA error code: 700|OPTIX_ERROR_(UNKNOWN|INVALID_DEVICE_CONTEXT)|Illegal address in cu")


class CoordinatorGone(Exception):
    pass


class BlenderDied(Exception):
    pass


class Dismissed(Exception):
    """This worker has to stop, while the others of the job may go on."""


def log(*parts) -> None:
    print(time.strftime("%H:%M:%S"), *parts, flush=True)


class Coordinator:
    """HTTP client. A short network problem is retried; a dead coordinator raises CoordinatorGone. Each call has a number:
    when only the reply was lost, the coordinator gives the same one again instead of doing the thing twice."""

    def __init__(self, url: str, worker: str, state_file: Path):
        self.url, self.worker, self.state_file = url, worker, state_file
        self.numbers = itertools.count()

    def call(self, path: str, body: bytes | None = None, patience: float = COORDINATOR_LOST_SECONDS, **query) -> dict:
        query = {"worker": self.worker, "call": next(self.numbers), **query}
        address = f"{self.url}/{path}?" + urllib.parse.urlencode(query)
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
        """The bucket knows it when this worker starts after the end of the run. A coordinator that was killed could not
        say so: then its last words are old."""
        try:
            state = json.loads(self.state_file.read_text())
            return state["status"] != "running" or time.time() - state["times"]["updated"] > SILENT_SECONDS
        except (OSError, ValueError, KeyError):
            return False


class Gpu:
    """One GPU, shared by the Blender processes that render on it. `index` None: no GPU, render on the CPU."""

    def __init__(self, index: str | None = None, several: bool = False):
        self.index = index
        self.environment = {"CUDA_VISIBLE_DEVICES": index} if index is not None else {}
        if several:  # Vulkan, hence EEVEE, ignores CUDA_VISIBLE_DEVICES
            self.environment["BLENDER_USER_CONFIG"] = vulkan_config(index)
        self.vram_mb, self.vram_total_mb = 0, 0  # highest use so far, all processes together
        self.processes = 0  # started
        self.rendering = 0  # those past their first frame
        self.lock = threading.Lock()

    def watch(self) -> None:
        query = ["nvidia-smi", f"--id={self.index}", "--query-gpu=memory.used,memory.total"]
        while True:
            try:
                answer = subprocess.check_output([*query, "--format=csv,noheader,nounits"], text=True)
                used, self.vram_total_mb = map(int, answer.split(","))
            except (OSError, ValueError, subprocess.SubprocessError):
                return
            self.vram_mb = max(self.vram_mb, used)
            time.sleep(1)

    def count(self, change: int) -> None:
        with self.lock:
            self.rendering += change

    def give_up_one(self) -> bool:
        """Memory ran out: may the process that asks stop for good? The last one must not."""
        with self.lock:
            if self.processes <= 1:
                return False
            self.processes -= 1
            return True


def vulkan_config(gpu: str) -> str:
    """A configuration folder of Blender whose preferences choose one Vulkan device."""
    folder = Path(os.environ.get("HFS_WORK", "/tmp/hfs")) / f"config-{gpu}"
    folder.mkdir(parents=True, exist_ok=True)
    code = (
        "import bpy, gpu; gpu.init(); system = bpy.context.preferences.system;"
        f"device = [d for d in gpu.platform.devices_get() if 'llvmpipe' not in d.name][{gpu}];"
        "system.gpu_backend = 'VULKAN'; system.gpu_preferred_device = device.identifier; bpy.ops.wm.save_userpref();"
        f"print('GPU {gpu} is Vulkan device', device.identifier, device.name)"
    )
    command = ["blender", "-b", "--gpu-backend", "vulkan", "--python-exit-code", "1", "--python-expr", code]
    environment = {**os.environ, "BLENDER_USER_CONFIG": str(folder)}
    done = subprocess.run(command, capture_output=True, text=True, env=environment, timeout=120)
    log(next((line for line in done.stdout.splitlines() if line.startswith("GPU ")), done.stdout + done.stderr))
    return str(folder)


class Blender:
    """A Blender process running blender_host.py, spoken to through two pipes. Its output is kept for error reports."""

    def __init__(self, gpu: Gpu):
        self.gpu = gpu
        self.process: subprocess.Popen | None = None
        self.killed = False
        self.gpu_lost = False
        self.log: collections.deque[str] = collections.deque(maxlen=400)

    def start(self) -> None:
        commands_read, commands_write = os.pipe()
        answers_read, answers_write = os.pipe()
        env = {**os.environ, **self.gpu.environment}
        # a chosen configuration has the default preferences, plus the Vulkan device
        preferences = [] if "BLENDER_USER_CONFIG" in self.gpu.environment else ["--factory-startup"]
        host = Path(__file__).with_name("blender_host.py")
        threads = os.environ.get("CPU_CORES", "0")  # Blender sees the CPUs of the whole machine, not ours
        self.process = subprocess.Popen(
            ["blender", "-b", "-t", threads, *preferences, "--enable-autoexec", "-noaudio", "--python-use-system-env"]
            + ["--gpu-backend", "vulkan"]  # EEVEE without a display
            # the crash handler can hang: a crash must end the process, faulthandler prints the traceback
            + ["--disable-crash-handler", "--python", str(host), "--", str(commands_read), str(answers_write)],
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
        self.killed = self.gpu_lost = False
        self.commands, self.answers = os.fdopen(commands_write, "w"), os.fdopen(answers_read)
        self.reader = threading.Thread(target=self._keep_output, args=(self.process.stdout,), daemon=True)
        self.reader.start()

    def _keep_output(self, stream) -> None:
        for line in stream:
            if not re.match(r"\s*$|Fra:\d+|.*\| (Rendering|Sample|Synchronizing|Updating)|.*\| Saved: ", line):
                self.log.append(line.rstrip())
                self.gpu_lost |= bool(GPU_LOST.search(line))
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
            self.reader.join(2)  # its last words say why
            raise BlenderDied(f"Blender crashed or was stopped (code {code}) during {command['cmd']}.")
        return json.loads(answer)

    def usage(self) -> tuple[float, float]:
        """(CPU seconds so far, highest resident memory in MB) of the process. Zeros where /proc does not exist."""
        try:
            process = Path(f"/proc/{self.process.pid}")
            fields = (process / "stat").read_text().rsplit(")", 1)[1].split()
            peak = re.search(r"VmHWM:\s+(\d+)", (process / "status").read_text())
            return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), int(peak[1]) / 1024 if peak else 0.0
        except (OSError, IndexError):
            return 0.0, 0.0

    def kill(self) -> None:
        self.killed = True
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
                self._failed(path, query, error)
            finally:
                self.queue.task_done()

    def _failed(self, path: Path, query: dict, error: Exception) -> None:
        """Somebody has to render this frame again."""
        log(f"upload of {path.name} failed: {error!r}")
        path.unlink(missing_ok=True)
        report = {"kind": "render", "error": f"its upload failed: {error}", "log": ""}
        try:
            self.coordinator.post("frame_failed", report, **query)
        except Exception as error:
            self.error = error

    def check(self) -> None:
        if self.error:
            raise CoordinatorGone(f"upload failed: {self.error}")

    def flush(self, seconds: float) -> None:
        """Let the frames that are ready reach the bucket before this process ends: they are paid."""
        deadline = time.monotonic() + seconds
        while self.queue.unfinished_tasks and not self.error and time.monotonic() < deadline:
            time.sleep(0.05)

    def send(self, path: Path, **query) -> None:
        self.check()
        self.queue.put((path, query))


class Worker:
    copying = threading.Lock()  # one copy of a scene serves all the workers of the job

    def __init__(self, url: str, project: Path, run: str, name: str, gpu: Gpu):
        self.name, self.gpu, self.project = name, gpu, project
        self.coordinator = Coordinator(url, name, project / "runs" / run / "state.json")
        self.blender = Blender(gpu)
        self.uploader = Uploader(self.coordinator)
        self.work = Path(os.environ.get("HFS_WORK", "/tmp/hfs")) / "workers" / name
        self.work.mkdir(parents=True, exist_ok=True)
        self.scenes = self.work.parent.parent / "scenes"
        self.loaded: str | None = None
        self.warm: set[str] = set()
        self.stopping = self.dismissed = False
        self.doing: tuple[str, int] | None = None  # the frame at work, loading included
        self.lock = threading.Lock()  # for `doing`, and to stop Blender only while it still does that
        self.restarted = False
        self.lost = 0  # times that Blender lost its GPU
        self.surplus = False  # set by Ramp: leave after this frame
        self.steady: list[tuple[str, float, int]] = []  # (shot, seconds, processes on the GPU), without first frames

    def run(self) -> None:
        self.blender.start()  # Blender starts while we wait for the coordinator
        job = self.coordinator.call(
            "register", patience=600, flavor=os.environ.get("HF_JOB_FLAVOR", "local"), job=os.environ.get("JOB_ID", "")
        )
        if job.get("do") == "exit":
            return log("nothing left to do")
        self.options, self.shots = job["options"], {shot["name"]: shot for shot in job["shots"]}
        self.following = job["finish"]["params"].get("follow", {})  # see probe.py
        self.known = set(job.get("known", []))  # scenes that somebody opened before
        threading.Thread(target=self._heartbeat, daemon=True).start()
        try:
            while not self.surplus and (order := self.coordinator.call("next"))["do"] != "exit":
                self.uploader.check()
                if order["do"] == "wait":
                    time.sleep(order["seconds"])
                elif order["do"] == "load":
                    self.load(order["shot"])
                elif order["do"] == "trial":
                    self.coordinator.post("trial", self.trial(order["shot"], order["frames"]), shot=order["shot"])
                else:
                    self.render(order["shot"], order["frame"])
            if self.surplus:
                self.uploader.queue.join()
                self.leave("one process less is faster")
        finally:
            self.stopping = True
            if self.warm:
                self.gpu.count(-1)
            self.blender.kill()
            self.uploader.flush(10)

    def load(self, name: str, frame: int | None = None) -> bool:
        """Bring the shot in memory, for this frame. False: it failed and the coordinator knows."""
        if self.loaded == name:
            return True
        shot, started = self.shots[name], time.monotonic()
        folder = self.scenes / shot["key"]
        with self.copying:
            if not folder.exists():  # local copy: Blender reads files at random, the bucket mount is remote
                shutil.copytree(self.project / "shots" / shot["key"] / "src", folder)
        copied = time.monotonic() - started
        self.loaded = None
        try:
            known = name in self.known  # its record is measured already
            answer = self.blender.ask(cmd="load", shot=shot, folder=str(folder), allow_cpu=self.options["allow_cpu"], measured=known)
        except BlenderDied as error:
            answer = {"ok": False, "kind": "crash", "error": str(error)}  # maybe this machine: others will try
            self.cool_down()
        if not answer["ok"]:
            self.leave_if_crowded(name, None, answer)
            self.explain_restart(answer)
            log(f"{name}: {answer['error']}")
            self.report("load_failed", name, frame, answer)
            return False
        self.loaded = name
        if self.options["on_request"]:  # a probe opens shot after shot: each has its own peak
            self.gpu.vram_mb = 0
        info = answer["info"]
        log(f"{name}: loaded in {copied:.1f}s copy + {answer['seconds']:.1f}s, {info['device']}, {info}")
        seconds = time.monotonic() - started
        self.coordinator.post("loaded", {"seconds": seconds, "copy_seconds": copied, "info": info}, shot=name)
        return True

    def render(self, name: str, frame: int) -> None:
        with self.lock:
            self.doing = name, frame
        if self.load(name, frame):
            self.render_loaded(name, frame)
        self.work_ended()

    def work_ended(self) -> None:
        with self.lock:
            self.doing = None
        if self.restarted:  # stopped at the very moment it was ready
            self.restarted, self.loaded = False, None
        if self.blender.killed:
            self.blender.process.wait()  # the next command must start a new one
            self.cool_down()

    def cool_down(self) -> None:
        """The next Blender process starts from nothing."""
        if self.warm:
            self.gpu.count(-1)
            self.warm.clear()

    def explain_restart(self, answer: dict) -> None:
        if self.restarted:
            self.restarted = False
            answer["error"] = "Took too long: Blender was restarted. " + answer["error"]

    def render_loaded(self, name: str, frame: int) -> None:
        shot = self.shots[name]
        path = self.work / f"{name}-{frame}.{shot['settings'].get('format', 'png')}"
        first = name not in self.warm
        try:
            explored = first and self.options["on_request"] and name not in self.following
            extra = self.explore(frame, path) if explored else {}
            cpu_before, _ = self.blender.usage()
            sharing = self.gpu.rendering or 1
            answer = {**self.blender.ask(cmd="render", frame=frame, path=str(path)), **extra}
        except BlenderDied as error:
            answer = {"ok": False, "kind": "render", "error": str(error)}
            self.loaded = None
            self.cool_down()
        lost = self.blender.gpu_lost or bool(GPU_LOST.search(answer.get("error", "")))
        if lost and answer["ok"]:
            answer = {"ok": False, "kind": "render", "error": "Blender lost its GPU: the picture would be black."}
        if not answer["ok"]:
            self.leave_if_crowded(name, frame, answer)
            self.explain_restart(answer)
            log(f"{name} frame {frame} failed: {answer['error']}")
            self.report("frame_failed", name, frame, answer)
            if lost:
                self.replace_lost_gpu()
            return
        if not self.warm:
            self.gpu.count(1)
        self.warm.add(name)
        if not first:
            self.steady.append((name, answer["seconds"], sharing))
        log(f"{name} frame {frame}: {answer['seconds']:.2f}s")
        cpu, ram_mb = self.blender.usage()
        timing = {
            "seconds": answer["seconds"],
            "first": int(first),
            "procs": sharing,
            "vram_mb": self.gpu.vram_mb,
            "ram_mb": round(ram_mb),
        }
        timing["cpu_seconds"] = round(cpu - cpu_before, 2)
        timing |= {key: value for key, value in answer.items() if key.endswith("_seconds")}
        self.coordinator.post("rendered", timing, shot=name, frame=frame)
        self.uploader.send(path, shot=name, frame=frame)

    def replace_lost_gpu(self) -> None:
        """After such an error, the same Blender process returns black pictures at once and calls them good."""
        self.lost += 1
        if self.lost > 1:
            self.leave("its GPU failed twice")
            raise Dismissed
        log("Blender lost its GPU: starting it again")
        self.blender.kill()
        self.loaded = None

    def explore(self, frame: int, path: Path) -> dict:
        """Probes only: render the first frame three more times, to tell warm-up from steady speed and to see what half
        of the resolution or half of the samples would save. Failures show up in the real render that follows."""
        times = {}
        for key, change in (("first", {}), ("half_size", {"scale": 0.5}), ("half_samples", {"samples": 0.5})):
            answer = self.blender.ask(cmd="render", frame=frame, path=str(path), **change)
            times[f"{key}_seconds"] = answer.get("seconds")
        return times

    def trial(self, name: str, frames: list[int]) -> dict:
        """Probes only: render `frames` in as many Blender processes as reasonable, all at the same time. Returns their
        number and the mean seconds per frame, to be compared with the time of the same frames in a single process."""
        _, ram_mb = self.blender.usage()
        cores, ram_total_mb = int(os.environ.get("CPU_CORES", 0)), machine_ram_mb()
        procs = min(MAX_PROCS, (cores + 1) // 2)  # 3 cores for the 4 vCPU of a t4-small
        while procs > 1 and not fits_memory(procs, self.gpu.vram_mb, self.gpu.vram_total_mb, ram_mb, ram_total_mb):
            procs -= 1
        if procs < 2:
            return {"procs": 1}
        shot, together, alone_mb = self.shots[name], threading.Barrier(procs), self.gpu.vram_mb

        def one(index: int) -> list[float]:
            blender = Blender(self.gpu) if index else self.blender
            turn = index * len(frames) // procs  # each process starts elsewhere
            path = str(self.work / f"trial-{index}.{shot['settings'].get('format', 'png')}")
            try:
                if index:
                    options = {"folder": str(self.scenes / shot["key"]), "allow_cpu": self.options["allow_cpu"]}
                    blender.ask(cmd="load", shot=shot, measured=True, **options)
                    blender.ask(cmd="render", frame=frames[0], path=path)  # warm-up
                together.wait(120)
                order = frames[turn:] + frames[:turn]
                return [blender.ask(cmd="render", frame=frame, path=path)["seconds"] for frame in order]
            except Exception:
                together.abort()
                raise
            finally:
                if index:
                    blender.kill()

        try:
            with ThreadPoolExecutor(procs) as pool:
                seconds = [value for times in pool.map(one, range(procs)) for value in times]
        except Exception as error:  # for example not enough memory: then one process it is
            log(f"trial with {procs} processes failed: {error!r}")
            return {"procs": 1, "error": repr(error)[:300]}
        finally:  # what the scenes measured after this one need, is what one process uses
            time.sleep(1.5)  # one more look at the memory by Gpu.watch, now that the others have left
            self.gpu.vram_mb = alone_mb
        log(f"{procs} processes at the same time: {mean(seconds):.2f}s per frame each")
        return {"procs": procs, "seconds": mean(seconds)}

    def leave_if_crowded(self, shot: str, frame: int | None, answer: dict) -> None:
        """When a failure looks like missing memory and other processes share this GPU, there is one too many."""
        if self.dismissed:
            raise Dismissed
        # code -9: killed by the system, unless we did it ourselves
        killed = "(code -9)" in answer["error"] and not self.restarted and not self.blender.killed
        if (killed or re.search("out of (gpu )?memory", answer["error"], re.IGNORECASE)) and self.gpu.give_up_one():
            log(f"not enough memory for so many processes, this one stops: {answer['error']}")
            self.report("crowded", shot, frame, answer)
            raise Dismissed

    def report(self, what: str, shot: str, frame: int | None, answer: dict) -> None:
        data = {"kind": answer["kind"], "error": answer["error"], "log": self.blender.tail()}
        self.coordinator.post(what, data, shot=shot, frame="" if frame is None else frame)

    def leave(self, note: str = "its job was cancelled") -> None:
        """Stop now and give the frames back, without waiting for the coordinator to notice."""
        self.blender.kill()
        try:
            self.coordinator.call("leaving", patience=0, note=note)
        except CoordinatorGone:
            pass

    def _heartbeat(self) -> None:
        while not self.stopping:
            time.sleep(HEARTBEAT_SECONDS)
            try:
                answer = self.coordinator.call("heartbeat")
                order = answer["do"]
            except Exception as error:
                if self.stopping:  # it left while this call was on its way
                    return
                log(f"coordinator lost ({error}): stopping")
                self.blender.kill()
                os._exit(0)
            if order == "restart":
                with self.lock:
                    if self.doing != (answer["shot"], answer["frame"]):
                        continue  # it was done in between
                    log(f"{answer['shot']} frame {answer['frame']} {answer['why']}: restarting Blender")
                    self.restarted = True
                    self.blender.kill()
            elif order == "exit" and not self.stopping:
                log(f"{self.name}: the run is over")
                self.dismissed = True
                self.blender.kill()
                return


def machine_ram_mb() -> float:
    """Memory that this container may use."""
    total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    try:
        total = min(total, int(Path("/sys/fs/cgroup/memory.max").read_text()))
    except (OSError, ValueError):  # no limit, or an older system
        pass
    return total / 1e6


def list_gpus() -> list[str]:
    try:
        output = subprocess.check_output(["nvidia-smi", "--query-gpu=index", "--format=csv,noheader"], text=True)
        return output.split()
    except (OSError, subprocess.SubprocessError):
        return []


def wait_for_lead(state: Path) -> None:
    """This job may be there before its coordinator: a name that does not resolve yet would stay unknown for 30 s. The
    coordinator writes its state once it listens."""
    deadline = time.monotonic() + LEAD_SECONDS
    while not state.exists() and time.monotonic() < deadline:
        time.sleep(0.3)


def main(url: str, project: str, run: str) -> int:
    indexes = list_gpus()
    job = os.environ.get("JOB_ID", str(os.getpid()))[-6:]
    flavor = os.environ.get("HF_JOB_FLAVOR", "local")
    description = json.loads((Path(project) / "runs" / run / "job.json").read_text())
    procs = description["options"].get("procs", {}).get(flavor, 1)
    cores = int(os.environ.get("CPU_CORES", 0))
    limit = min(description["options"].get("ramp", 1), (cores + 1) // 2)  # 3 cores for the 4 vCPU of a t4-small
    log(f"worker {job}: {flavor}, {len(indexes)} GPU, {procs} Blender process(es) on each")
    codes, workers = [], []
    if description["options"].get("early"):
        wait_for_lead(Path(project) / "runs" / run / "state.json")

    def cancelled(*_) -> None:
        """Without a handler, the main process of a container ignores SIGTERM: a cancelled job would go on for a minute,
        and be billed for it."""
        log("cancelled")
        for worker in workers:
            worker.leave()
        for worker in workers:
            worker.uploader.flush(1)  # the system leaves us about 2 seconds
        os._exit(143)

    signal.signal(signal.SIGTERM, cancelled)

    def one(worker: Worker) -> None:
        try:
            worker.run()
            codes.append(0)
        except Dismissed:
            codes.append(0)
        except CoordinatorGone as error:
            over = worker.coordinator.run_ended()
            log("the run is over" if over else f"coordinator gone: {error}")
            codes.append(0 if over else 1)
        except Exception:
            traceback.print_exc()
            codes.append(1)

    threads: list[threading.Thread] = []

    def start(name: str, gpu: Gpu) -> tuple[Worker, threading.Thread]:
        worker = Worker(url, Path(project), run, name, gpu)
        thread = threading.Thread(target=one, args=(worker,))
        workers.append(worker)
        threads.append(thread)
        thread.start()
        return worker, thread

    def another(name: str, gpu: Gpu, letters: Iterator[str]) -> tuple[Worker, threading.Thread]:
        with gpu.lock:
            gpu.processes += 1
        return start(f"{name}-{next(letters)}", gpu)

    gpus = [Gpu(index, several=len(indexes) > 1) for index in indexes] or [Gpu()]
    for gpu in gpus:
        gpu.processes = procs
        if gpu.index is not None:
            threading.Thread(target=gpu.watch, daemon=True).start()
        for process in range(procs):
            parts = [job] + [gpu.index] * (len(gpus) > 1) + ["abcdefghijklmnop"[process]] * (procs > 1)
            worker, _ = start("-".join(parts), gpu)
        if procs == 1 and limit > 1:
            hire = partial(another, worker.name, gpu, iter("bcdefghijklmnop"))
            threading.Thread(target=Ramp(worker, gpu, limit, machine_ram_mb(), hire, log).run, daemon=True).start()
    while threads:  # some may start later
        threads.pop(0).join()
    return max(codes, default=1)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
