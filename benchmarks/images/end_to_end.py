"""What somebody waits and pays for 1, 4, 12 or 50 finished pictures: `hf blender image`, from the command to the files on disk.

uv run benchmarks/images/end_to_end.py product:1,4,12,50 interior:1,4,12 --command "hf blender" --out runs.jsonl

Each line is one command, on scenes of benchmarks/scenes, 4K with 256 samples (the defaults), after one draft: the draft
gives the planner its times, like it does for everybody. Each scene and number has a project of its own, so nothing is reused.
"""

import argparse
import json
import shlex
import subprocess
import tempfile
import time
from pathlib import Path

SCENES = Path(__file__).parent.parent / "scenes"


def run(command: list[str], *options: str) -> dict:
    began = time.time()
    done = subprocess.run([*command, "image", *options, "--json"], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(done.stderr[-2000:])
    said = json.loads(done.stdout)
    return said | {"wall_s": round(time.time() - began, 1)}


def row_of(scene: str, count: int, kind: str, said: dict) -> dict:
    seconds = [image["seconds"] for image in said["images"] if image.get("seconds")]
    return {
        "scene": scene,
        "pictures": count,
        "kind": kind,
        "date": time.strftime("%Y-%m-%d"),
        "wall_s": said["wall_s"],
        "job_s": said["time_s"],
        "cost_usd": said["cost_usd"],
        "said": said["estimate"],
        "seconds_per_picture": round(sum(seconds) / len(seconds), 2) if seconds else None,
        "gpus": sorted({image["flavor"] for image in said["images"]}),
        "megabytes": round(sum(image["bytes"] for image in said["images"]) / 1e6, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("wanted", nargs="+", help="scene:numbers, like product:1,4")
    parser.add_argument("--command", default="hf blender")
    parser.add_argument("--out", required=True)
    parser.add_argument("--options", default="", help="more options of `hf blender image`")
    args = parser.parse_args()
    command = shlex.split(args.command)
    for one in args.wanted:
        scene, _, counts = one.partition(":")
        for count in map(int, counts.split(",")):
            project = f"wait-{scene.replace('_', '-')}-{count}-{int(time.time()) % 100000}"
            with tempfile.TemporaryDirectory() as folder:
                common = [
                    str(SCENES / f"{scene}.py"),
                    "--assets",
                    str(SCENES / "_common.py"),
                    "--project",
                    project,
                    "--out",
                    folder,
                    *shlex.split(args.options),
                ]
                moments = ",".join(str(1 + n) for n in range(count))
                draft = run(command, *common, "--at", "1", "--draft")
                final = run(command, *common, "--at", moments, "--max-usd", "6")
            with open(args.out, "a") as rows:
                rows.write(json.dumps(row_of(scene, 1, "draft", draft)) + "\n")
                rows.write(json.dumps(row_of(scene, count, "finished", final)) + "\n")


if __name__ == "__main__":
    main()
