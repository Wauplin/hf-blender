"""What to measure: {job name: (flavor, timeout, cell)}. A cell is the JSON argument of cell.py."""

SCENES = ("motion_graphics", "product", "isometric_room", "interior", "glass_caustics", "forest_or_city", "volumetrics")
HD, UHD, UHD8 = [1920, 1080], [3840, 2160], [7680, 4320]
SIZES = {"1080p": HD, "4k": UHD, "8k": UHD8}


def quality():
    """Samples against what is seen at 100%, on the middle of a 4K picture (1920x1080 of its pixels). ref: twice the samples, another seed."""
    jobs = {}
    for scene in SCENES:
        steps = [{"tag": f"c{n:04d}", "samples": n} for n in (16, 32, 64, 128, 256, 512, 1024, 2048, 4096)]
        steps += [
            {"tag": f"a{int(noise * 1000):03d}", "samples": 4096, "noise": noise} for noise in (0.02, 0.01, 0.005)
        ]
        steps += [{"tag": "ref", "samples": 8192, "seed": 7}]
        steps += [{"tag": f"e{n:04d}", "samples": n, "engine": "eevee"} for n in (32, 128)]
        steps = [{"size": UHD, "crop": 0.5, **step} for step in steps]
        jobs[f"quality-{scene}"] = ("rtx-pro-6000", "45m", {"scene": scene, "steps": steps})
    return jobs


def times():
    """Seconds of one whole picture, by GPU, size and samples."""
    jobs = {}
    for flavor in ("t4-small", "l4x1", "a10g-small", "l40sx1", "rtx-pro-6000"):
        for scene in ("motion_graphics", "product", "interior", "forest_or_city", "volumetrics"):
            slow = flavor in ("t4-small",) and scene in ("interior", "volumetrics", "forest_or_city")
            steps = [("1080p", 64), ("1080p", 256), ("4k", 64), ("4k", 256)] + ([] if slow else [("8k", 64)])
            steps += [("8k", 256)] if flavor in ("l40sx1", "rtx-pro-6000") else []
            steps = [{"tag": f"{size}-{n}", "size": SIZES[size], "samples": n} for size, n in steps]
            if flavor in ("t4-small", "l4x1", "rtx-pro-6000") and scene in ("motion_graphics", "product"):
                steps += [{"tag": "4k-eevee", "size": UHD, "samples": 128, "engine": "eevee"}]
            jobs[f"times-{flavor}-{scene}"] = (flavor, "50m", {"scene": scene, "steps": steps})
    for flavor in ("cpu-upgrade", "cpu-xl", "cpu-performance"):
        for scene in ("product", "interior"):
            steps = [{"tag": "1080p-64", "size": HD, "samples": 64}]
            jobs[f"times-{flavor}-{scene}"] = (flavor, "50m", {"scene": scene, "steps": steps, "cpu": True})
    return jobs


def judge():
    return {"judge": ("cpu-upgrade", "20m", ["python3", "/bench/code/judge.py"])}


def split(parts=4):
    """One heavy picture (4K, 2048 samples) on one GPU, and shared between four."""
    base = {"script": "split.py", "scene": "interior", "size": UHD, "samples": 2048, "out": "/bench/out/split"}
    jobs = {"split-one": ("rtx-pro-6000", "30m", {**base, "part": 0, "parts": 1})}
    return jobs | {
        f"split-{parts}-{n}": ("rtx-pro-6000", "30m", {**base, "part": n, "parts": parts}) for n in range(parts)
    }


def merge(parts=4):
    base = {"script": "split.py", "scene": "interior", "size": UHD, "samples": 2048, "out": "/bench/out/split"}
    return {"split-merge": ("rtx-pro-6000", "15m", {**base, "parts": parts, "merge": True})}
