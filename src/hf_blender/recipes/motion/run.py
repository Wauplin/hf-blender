"""The job that moves assets: skeleton, clips, sentences, videos, then pictures of the result. In the runtime image, with the
package on PYTHONPATH and the project in the bucket at /project:

    python3 -m hf_blender.recipes.motion.run /project/runs/<run>/requests.json

requests.json: [{"name": "lamp", "folder": "/project/assets/lamp/takes/2", "motion": "walks and waves", "subject": "a beagle dog",
                 "route": null, "kind": null, "takes": 2}]. Only name, folder and motion are needed.
Reads rigged.glb in the folder, else model.glb. Writes there:
    rigged.glb   a skeleton, and for a biped all the ready clips; new sentences join the clips that are there. Not for things
                 that kit.asset moves without a skeleton
    motion.jpg   twelve moments, rendered from the very lines of `scene`
    motion.json  see route.described; or {"error": "..."}
Everything of one kind runs together, so ten assets cost little more than one. The exit code is 1 when a request failed.
"""

import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
GPU_PACKAGES = ("numpy", "scipy", "onnxruntime-gpu[cuda,cudnn]==1.23.2", "tokenizers==0.22.1", "huggingface_hub")  # animate_any.py
sys.path[:0] = [str(HERE), str(HERE.parents[2])]  # the scripts import each other by name

import animate  # noqa: E402
import numpy as np  # noqa: E402
from glbfile import Glb  # noqa: E402

from hf_blender.recipes.motion import route  # noqa: E402


class Request:
    """One asset and what it should do, with all that is found out on the way."""

    def __init__(self, number: int, asked: dict, work: Path):
        self.number, self.asked, self.warnings, self.error, self.seconds = number, asked, [], "", {}
        self.name, self.motion, self.folder = asked["name"], asked["motion"], Path(asked["folder"])
        self.subject, self.wish, self.takes = asked.get("subject") or "", asked.get("route"), asked.get("takes")
        self.work = work / str(number)  # results are finished here, then copied to the bucket
        self.work.mkdir(parents=True)
        self.file, self.kind, self.made, self.plan = None, asked.get("kind") or "", {}, None

    def say(self, share: float, text: str) -> None:
        print(f"[{self.number}] {share:.0%} {text}", flush=True)

    def fail(self, error: BaseException | str) -> None:
        self.error = str(error) or type(error).__name__
        self.say(1, f"failed: {self.error}")

    def open(self) -> None:
        """Finds the file and chooses the route."""
        rigged, model = self.folder / "rigged.glb", self.folder / "model.glb"
        facts = Glb(rigged).facts() if rigged.exists() else {}
        ready = bool(facts) and facts.get("made_by") != "video"  # a skeleton of a video does nothing else
        ready = ready and self.kind in ("", route.FROM_RIG.get(facts.get("kind"), facts.get("kind")))  # nor one with four legs for a biped
        if not ready and not model.exists():
            raise ValueError(f"no model.glb in {self.folder}")
        self.file = self.work / "model.glb"
        shutil.copyfile(rigged if ready else model, self.file)
        self.choose(self.kind or (facts.get("kind", "") if ready else ""), ready)
        self.say(0.05, self.plan.why)

    def choose(self, kind: str, rigged: bool) -> None:
        self.plan = route.choose(self.motion, kind, self.subject, self.name, self.wish, rigged)
        self.kind = self.plan.kind


def main(path: str) -> int:
    start, work = time.time(), Path(tempfile.mkdtemp())
    todo = []
    for number, asked in enumerate(json.loads(Path(path).read_text()), 1):
        request = Request(number, asked, work)
        todo.append(request)
        each([request], Request.open)
    going = lambda: [r for r in todo if not r.error]  # noqa: E731
    if any(r.plan.rig or r.plan.route in ("video", "any") or sentences(r) for r in going()):
        find_uv()
    with ThreadPoolExecutor(2) as pool:  # both models fit on one GPU
        told = pool.submit(guarded, make_sentences, [r for r in going() if sentences(r)], work)
        guarded(draw_skeletons, [r for r in going() if r.plan.rig], work)
        told.result()
    each([r for r in going() if r.plan.route == "clips"], put_clips)
    each([r for r in going() if r.plan.route == "any"], move_any)
    guarded(film, [r for r in going() if r.plan.route == "video"], work)
    each(going(), write_lines)
    guarded(picture, going(), work)
    for request in todo:
        each([request], deliver)
    print(f"done in {time.time() - start:.0f} s", flush=True)
    return 1 if any(r.error for r in todo) else 0


def each(requests, step) -> None:
    """One bad request must not lose the others."""
    for request in requests:
        try:
            step(request)
        except (Exception, SystemExit) as error:  # the scripts leave with SystemExit
            traceback.print_exc()
            request.fail(error)


def guarded(step, requests, work) -> None:
    """The same for what is done for all of them at once."""
    if not requests:
        return
    start = time.time()
    try:
        step(requests, work)
    except (Exception, SystemExit) as error:
        traceback.print_exc()
        for request in requests:
            if not request.error:
                request.fail(f"{step.__name__}: {error}")
    print(f"{step.__name__}: {time.time() - start:.0f} s for {len(requests)}", flush=True)


def find_uv() -> None:
    """The scripts of the models bring their own packages, with uv, which the image does not have."""
    if not shutil.which("uv"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--break-system-packages", "uv"], check=True)
        os.environ["PATH"] = f"{sysconfig.get_path('scripts')}{os.pathsep}{os.environ['PATH']}"


def script(name: str, *args) -> None:
    subprocess.run(["uv", "run", "--script", str(HERE / name), *map(str, args)], check=True)


def on_gpu(name: str, *args) -> None:
    """The same script with the packages of a GPU: its own header asks for those of a CPU, which take 10 times longer."""
    subprocess.run(["uv", "run", "--no-project", "--python", "3.12", *(w for p in GPU_PACKAGES for w in ("--with", p)), "python", str(HERE / name),
                    *map(str, args), "--device", "cuda", "--precision", "fp16"], check=True)  # fmt: skip


# ---------------------------------------------------------------- skeletons


def draw_skeletons(requests, work) -> None:
    folder = work / "bare"
    folder.mkdir()
    for r in requests:
        r.say(0.1, "a model draws the skeleton")
        shutil.copyfile(r.file, folder / f"{r.number}.glb")
    takes = [r.takes or (2 if r.kind == "biped" else 4) for r in requests]
    files = [folder / f"{r.number}.glb" for r in requests]
    stiff = [int(route.is_stiff(r.subject, r.name)) for r in requests]
    out = work / "bones"
    script("rig.py", "--asset", *files, "--out", out / files[0].stem if len(files) == 1 else out, "--takes", *takes, "--stiff", *stiff, "--want", *(r.kind or "any" for r in requests))
    each(requests, lambda r: use_skeleton(r, out / str(r.number)))


def use_skeleton(r, folder) -> None:
    """The skeleton knows better than the words how many legs there are."""
    drawn = folder / "rigged.glb"
    record = json.loads((folder / "rig.json").read_text())
    if not drawn.exists():
        raise ValueError(f"no usable skeleton in {len(record['takes'])} takes ({record['takes'][-1].get('error')}): ask for more, or for --route video")
    found = route.FROM_RIG.get(record["kind"], record["kind"])
    r.say(0.5, f"skeleton: {record['kind']}, {len(Glb(drawn).json['skins'][0]['joints'])} joints")
    if record["notes"]:
        r.warnings.append("skeleton: " + "; ".join(record["notes"]))
    before = r.kind
    if found != before and (not before or before == "biped"):
        r.choose(found, True)
        if before:
            r.warnings.append(f"no skeleton with two arms and two legs was found in it: moved as {route.a_kind(found)}. --takes 6 tries more")
        if r.plan.route == "video":  # needs a larger machine: what code can do is there now, the rest is said
            r.plan = route.choose(r.motion, found, r.subject, r.name, "code", True)
            r.warnings.append("for the rest: --route video, which costs several times more")
    if r.plan.kind in ("biped", "quadruped") or r.plan.route == "any":
        shutil.copyfile(drawn, r.file)
        r.made["skeleton"] = True


# ---------------------------------------------------------------- clips


def sentences(r) -> dict:
    """What the model of motion must make: {name of the clip: (sentence, seconds, does it loop)}."""
    return {s.do: (s.text, 5, s.loop) for s in r.plan.steps if s.text} if r.plan.route == "clips" else {}


def make_sentences(requests, work) -> None:
    wanted = {f"{r.number}_{name}": ask for r in requests for name, ask in sentences(r).items()}
    for r in requests:
        r.say(0.1, f"a model makes: {'; '.join(text for text, *_ in sentences(r).values())}")
    takes, _ = animate.generate(wanted, 4, 50, 1)
    for r in requests:
        r.made["clips"] = {name: animate.choose(name, takes[f"{r.number}_{name}"], loop)[0] for name, (_, _, loop) in sentences(r).items()}


def put_clips(r) -> None:
    """All the ready clips the first time, so that the next wish needs no machine at all; and the new ones."""
    rig = animate.Rig(r.file)
    there = rig.extras.get("clips", {})
    wanted = {name: clip for name, clip in animate.load_clips(HERE / "clips.npz").items() if name not in there}
    r.say(0.6, f"puts {len(wanted) + len(r.made.get('clips', {}))} clips on it")
    for name, clip in {**wanted, **r.made.get("clips", {})}.items():
        animate.put(rig, name, clip)
    rig.glb.save(r.file)
    r.made["file"] = True


def move_any(r) -> None:
    r.say(0.6, "a small model moves the skeleton")
    step = r.plan.steps[0]
    start = on_gpu if shutil.which("nvidia-smi") else script
    start("animate_any.py", "--asset", r.file, "--motion", step.text, "--names", step.do, "--takes", max(6, r.takes or 6), "--out", r.work / "any")
    shutil.copyfile(r.work / "any" / r.file.name, r.file)


# ---------------------------------------------------------------- a video that drives the mesh


def film(requests, work) -> None:
    items = []
    for r in requests:
        r.say(0.1, "a video of the motion, then the mesh follows it")
        if not r.subject:
            r.warnings.append("nobody said what it is: the video follows a vague subject less well, give --subject")
        items.append({"name": str(r.number), "asset": str(r.file), "motion": r.motion, "subject": r.subject or r.name, "clip": r.plan.steps[0].do,
                      "loop": "auto" if r.plan.steps[0].loop else "off", "seeds": list(range(1, 1 + (r.takes or 2)))})  # fmt: skip
    (work / "items.json").write_text(json.dumps(items))
    out = work / "film"
    subprocess.run([sys.executable, str(HERE / "animate_video.py"), "--here", "--items", str(work / "items.json"), "--out", str(out)], check=True)
    each(requests, lambda r: use_film(r, out / str(r.number)))


def use_film(r, folder) -> None:
    """The steadiest take that moves; the others stay next to it."""
    takes = {p.parent: json.loads(p.read_text()) for p in sorted(folder.glob("s*/numbers.json"))}
    if not takes:
        raise ValueError("the video route gave no take")
    lively = max(n["motion"] for n in takes.values())
    best = min(takes, key=lambda t: takes[t]["jitter"] + 2 * max(0, 0.4 * lively - takes[t]["motion"]) / max(lively, 1e-9))
    glb = Glb(best / "animated.glb")
    root = glb.json["nodes"][glb.json["scenes"][glb.json.get("scene", 0)]["nodes"][0]]
    seconds = round((takes[best]["loop_frames"] - 1) / takes[best]["fps"], 2)
    loop = r.plan.steps[0].loop  # a dog that sits down stays there: no way back
    root.setdefault("extras", {}).update(made_by="video", kind=r.kind, front=glb.facts().get("front", 0.0), clips={r.plan.steps[0].do: {"seconds": seconds, "loop": loop, "speed": 0.0}})
    glb.save(r.file)
    for number, take in enumerate((t for t in takes if t != best), 2):
        shutil.copyfile(take / "animated.glb", r.folder / f"rigged-{number}.glb")
    r.warnings.append("this file holds this motion only: for a walk or another clip, animate the asset under another name")


# ---------------------------------------------------------------- lines and pictures


def clips_of(r) -> dict:
    """What the file says of its clips, with speeds that mean something at any size: heights of the model per second."""
    glb = Glb(r.file)
    points = np.concatenate([p[2][:, 1] for p in glb.parts()])
    return {name: {"seconds": round(c["seconds"], 2), "loop": c["loop"], "speed": round(c["speed"] / np.ptp(points), 3)} for name, c in glb.facts().get("clips", {}).items()}


def write_lines(r) -> None:
    r.clips = clips_of(r)
    r.lines = route.scene(r.name, r.plan, r.clips)


def picture(requests, work) -> None:
    left = requests
    for r in left:
        r.say(0.8, "renders the strip")
    for _ in range(2):  # twice when wheels are not found: the toy then slides
        items = [{"name": str(r.number), "file": str(r.file), "lines": r.lines, "title": f"{r.name}: {r.motion}   ({r.plan.route}: {', '.join(s.do for s in r.plan.steps)})",
                  "seconds": lasts(r), "out": str(r.work / "motion.jpg")} for r in left]  # fmt: skip
        (work / "strips.json").write_text(json.dumps(items))
        done = subprocess.run(["blender", "-b", "--factory-startup", "-P", str(HERE / "strip.py"), "--", str(work / "strips.json")], stdout=subprocess.PIPE, text=True)
        said = {s["name"]: s for line in done.stdout.splitlines() if line.startswith("STRIP ") for s in [json.loads(line[6:])]}
        again = []
        for r in left:
            answer = said.get(str(r.number), {"error": f"Blender stopped: {done.stdout[-300:]}"})
            r.warnings += answer.get("warnings", [])
            if "no wheels" in answer.get("error", ""):
                r.lines = [line for line in r.lines if ".rig(" not in line]
                r.warnings.append("no four wheels found: it slides like a toy")
                again.append(r)
            elif "error" in answer:
                r.fail(f"the strip: {answer['error']}")
        left = again
        if not left:
            break


def lasts(r) -> float:
    """Seconds to show after it arrived, or from the start when it goes nowhere."""
    if any(".sing(" in line for line in r.lines):
        return 5.3
    clips = [r.clips[s.do] for s in r.plan.steps if s.do in r.clips and r.plan.route != "code" and not r.clips[s.do]["speed"]]
    if clips:
        return round(min(10, sum(c["seconds"] if not c["loop"] else max(4, c["seconds"]) for c in clips) + 0.4), 1)
    return 1 if any(line.startswith("there") for line in r.lines) else 4


def deliver(r) -> None:
    """Into the folder of the asset. motion.json comes last: who finds it finds the rest."""
    run = {"run": r.asked.get("run"), "asked": {key: value for key, value in r.asked.items() if key != "run"}}  # whose answer this is: an older one may lie there
    if r.error:
        (r.folder / "motion.json").write_text(json.dumps({"error": r.error, "warnings": r.warnings} | run, indent=1))
        return
    needs = r.plan.kind in ("biped", "quadruped") or r.plan.route != "code"
    if needs:
        shutil.copyfile(r.file, r.folder / "rigged.glb")
    shutil.copyfile(r.work / "motion.jpg", r.folder / "motion.jpg")
    clips = [{"name": name, **clip} for name, clip in r.clips.items()]
    block = route.described(r.plan, clips, r.lines, r.warnings, "rigged.glb" if needs else "model.glb")
    (r.folder / "motion.json").write_text(json.dumps(block | run, indent=1, ensure_ascii=False))
    r.say(1, "done")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
