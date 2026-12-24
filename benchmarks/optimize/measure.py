"""python benchmarks/optimize/measure.py metrics|neural <scene,scene> [args]: jobs which compare frames, or run upscaling and interpolation models."""

import sys

import fleet

TORCH = "pytorch/pytorch:2.11.0-cuda12.8-cudnn9-runtime"
TASKS = [f"{k}:r50_n{n}" for n in (64, 256) for k in ("x2plus", "general", "swinir")] + ["x2plus:r67_n128", "swinir:r67_n128", "rife:n128:2", "rife:n128:3", "rife:e64:2", "swinir:r50_a01"]


def main():
    kind, scenes, *rest = sys.argv[1:]
    code, jobs = fleet.push_code(), {}
    for s in scenes.split(","):
        if kind == "metrics":
            tag = rest[rest.index("--tag") + 1] if "--tag" in rest else "all"
            cmd = f"python3 {code}/optimize/metrics.py {s} /b/frames /b/metrics/{s}-{tag}.json {' '.join(rest)}"
            jobs[f"metrics-{s}"] = fleet.start(f"metrics-{s}", cmd, "cpu-upgrade", "40m")
        else:
            size = "OUT_SIZE=3840x2160 " if s.endswith("_4k") else ""
            cmd = f"apt-get -qq update; apt-get -qq install -y libgl1 libglib2.0-0 >/dev/null; pip install -q opencv-python-headless; {size}python {code}/optimize/neural.py /b/frames {s} {' '.join(rest or TASKS)}"
            jobs[f"neural-{s}"] = fleet.start(f"neural-{s}", cmd, "rtx-pro-6000", "20m", TORCH)
    fleet.wait(jobs)


main()
