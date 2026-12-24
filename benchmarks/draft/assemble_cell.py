"""In a CPU job: how long the finisher of a film takes to turn draft frames (all there), text, transitions and music into the video.
argv: seconds, size, fps, step (one frame in `step` was rendered). Real draft pictures, 12 shots, a title or a caption on each, composed music."""

import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, "/keep/code/src")
from hf_blender.film.post.compose import Folder  # noqa: E402
from hf_blender.film.post.finisher import Finisher  # noqa: E402

SECONDS, SIZE, FPS, STEP = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
CORES = int(os.environ.get("CPU_CORES", "2"))


def film(root):
    each = SECONDS / 12
    lines = ["[film]", 'title = "Bench"', f"fps = {FPS}", 'formats = ["16:9"]', "", "[audio]", 'mood = "ambient"', ""]
    for i in range(12):
        lines += ["[[shot]]", f'id = "s{i}"', f"duration = {each}", 'script = "shots/a.py"']
        if i % 3 == 1:
            lines += ['transition = { type = "crossfade", duration = 0.4 }']
        lines += ["", "[[text]]", f'style = "{"title" if i % 4 == 0 else "caption"}"', f'text = "Shot number {i}"', f'shot = "s{i}"', "at = 0.2", f"duration = {min(each - 0.4, 3)}", ""]
    (root / "shots").mkdir(parents=True)
    (root / "shots/a.py").write_text("def build(ctx):\n    pass\n")
    (root / "film.toml").write_text("\n".join(lines))


def main():
    root, frames = Path("/tmp/film"), Path("/tmp/frames")
    film(root)
    pictures = [p.read_bytes() for p in sorted(Path("/keep/v3").glob(f"*-cycles-s4-{SIZE}-*.png"))]
    per_shot = round(SECONDS / 12 * FPS)
    for i in range(12):
        (frames / f"s{i}/16x9").mkdir(parents=True)
        for n in range(101 - 30, 101 + per_shot + 30, 1):
            if (n - 101) % STEP == 0:
                (frames / f"s{i}/16x9/{n:04d}.png").write_bytes(pictures[(i * 5 + n // 4) % len(pictures)])
    probe = Path("/keep/io")
    names = [f"{n:04d}.png" for n in range(720)]
    io = {}
    if not (probe / names[-1]).exists():  # the first job writes, the next ones read
        probe.mkdir(exist_ok=True)
        t = time.time()
        with ThreadPoolExecutor(16) as pool:
            list(pool.map(lambda n: (probe / n).write_bytes(pictures[hash(n) % len(pictures)]), names))
        io["write_720_s"] = round(time.time() - t, 2)
    else:
        t = time.time()
        with ThreadPoolExecutor(16) as pool:
            size = sum(len(x) for x in pool.map(lambda n: (probe / n).read_bytes(), names))
        io |= {"read_720_s": round(time.time() - t, 2), "read_mb": round(size / 1e6)}
    source = next(p for p in (frames / "s0").iterdir()).name
    began = time.time()
    finisher = Finisher(root, Folder(frames, STEP), Path("/tmp/out"), CORES, resolution=SIZE, outputs=["preview"])
    report = finisher.close()
    out = Path("/tmp/out") / report["files"][0]
    shutil.copy(out, f"/keep/assembled-{SECONDS}-{SIZE}.mp4")
    print("HFB " + json.dumps({"flavor": os.environ.get("HF_JOB_FLAVOR"), "cores": CORES, "seconds": SECONDS, "size": SIZE, "fps": FPS, "step": STEP,
                               "source": source, "wall_s": round(time.time() - began, 1), "mb": round(out.stat().st_size / 1e6, 2), **io, **report["post"], "frames": report["frames"]}), flush=True)  # fmt: skip


if __name__ == "__main__":
    main()
