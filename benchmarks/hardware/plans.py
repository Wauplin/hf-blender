"""What to measure. Each function returns a list of jobs {"name", "flavor", "blocks", ...}; see job.py and cell.py for the blocks."""

SAMPLES = {"motion_graphics": 16, "isometric_room": 192, "product": 128, "forest_or_city": 128, "glass_caustics": 1024, "interior": 384, "volumetrics": 512}  # fmt: skip
L4 = {"motion_graphics": 0.6, "isometric_room": 3.7, "product": 4.4, "forest_or_city": 22, "glass_caustics": 29, "interior": 72, "volumetrics": 95}  # s/frame, first guess  # fmt: skip
EEVEE = ["motion_graphics", "isometric_room", "product", "forest_or_city", "volumetrics"]  # interior and glass look wrong
HD = [1920, 1080]
# Frames spread over the 120-frame shot, in an order such that any prefix is spread too: all flavors render the same ones.
SPREAD = [1, 60, 90, 30, 120, 45, 105, 15, 75, 68, 98, 38, 8, 113, 53, 23, 83, 64, 94, 34, 4, 109, 49, 19, 79, 72, 102, 42, 12, 117]


def cell(scene, engine="cycles", samples=None, res=HD, frames=None, threshold=0.02, tag="hd", **block):
    count = {"motion_graphics": 24, "isometric_room": 16, "product": 16, "forest_or_city": 9}.get(scene, 8) if engine == "cycles" else 16
    keys = ("budget_s", "min_frames", "rounds")
    step = dict(tag=tag, res=res, samples=samples or (SAMPLES[scene] if engine == "cycles" else 64), threshold=threshold, frames=frames or SPREAD[:count])
    step |= {k: block.pop(k) for k in keys if k in block}
    return dict(block=f"{scene}-{engine}", scene=scene, engine=engine, steps=[step]) | block


def smoke():
    return [dict(name="smoke", flavor="t4-small", timeout="10m", blocks=[cell("motion_graphics", frames=[1, 60]), cell("motion_graphics", "eevee", frames=[1, 60])])]


def matrix():
    jobs = []
    light, forest = ["motion_graphics", "isometric_room", "product"], ["forest_or_city"]
    for flavor in ["t4-small", "l4x1", "a10g-small", "a10g-large", "l40sx1", "rtx-pro-6000"]:
        few = {"t4-small": 4, "l4x1": 6, "a10g-small": 6, "a10g-large": 4}.get(flavor, 10)  # the heavy scenes take minutes per frame on small GPUs
        for name, scenes in dict(light=light, forest=forest, glass=["glass_caustics"], interior=["interior"], volumetrics=["volumetrics"]).items():
            jobs.append(dict(name=f"{flavor}-cycles-{name}", flavor=flavor, timeout="30m", blocks=[cell(s, frames=None if s in light else SPREAD[:few]) for s in scenes]))
        jobs.append(dict(name=f"{flavor}-eevee-light", flavor=flavor, timeout="30m", blocks=[cell(s, "eevee") for s in EEVEE if s != "forest_or_city"]))
        jobs.append(dict(name=f"{flavor}-eevee-forest", flavor=flavor, timeout="30m", blocks=[cell("forest_or_city", "eevee", frames=SPREAD[:9])]))
    # More CPU and RAM on the same T4: only matters where the CPU does
    jobs.append(dict(name="t4-medium-forest", flavor="t4-medium", timeout="30m", blocks=[cell("forest_or_city", frames=SPREAD[:5]), cell("forest_or_city", "eevee", frames=SPREAD[:5]), cell("motion_graphics", "eevee")]))
    # No RT cores: two cells each
    for flavor in ("a100-large", "h200"):
        jobs.append(dict(name=f"{flavor}-light", flavor=flavor, timeout="10m", blocks=[cell("product", frames=SPREAD[:8]), cell("motion_graphics", "eevee")]))
    return jobs


def cpu():
    """At 1/9 of the pixels (640x360) with the full samples, except the lightest scene: a full frame would take many minutes."""
    jobs = []
    for flavor in ("cpu-upgrade", "cpu-performance", "cpu-xl"):
        small = dict(res=[640, 360], tag="360p", device="CPU", budget_s=150, min_frames=3, kill_s=600)
        for scene in SAMPLES:
            if flavor == "cpu-upgrade" or scene in ("isometric_room", "forest_or_city", "interior"):
                jobs.append(dict(name=f"{flavor}-{scene}", flavor=flavor, timeout="15m", blocks=[cell(scene, frames=SPREAD[:4], **small)]))
        jobs.append(dict(name=f"{flavor}-motion-hd", flavor=flavor, timeout="15m", blocks=[cell("motion_graphics", frames=SPREAD[:4], device="CPU", budget_s=240, min_frames=2, kill_s=600)]))
        jobs.append(dict(name=f"{flavor}-motion-eevee", flavor=flavor, timeout="15m", blocks=[cell("motion_graphics", "eevee", frames=SPREAD[:2], budget_s=100, kill_s=400)]))
    return jobs


RES = {"720p": [1280, 720], "1080p": HD, "1440p": [2560, 1440], "4k": [3840, 2160], "vertical": [1080, 1920], "360p": [640, 360]}
THREE = [1, 60, 90]


def scaling():
    """Same three frames at several sizes, then several sample counts, in one Blender per scene."""
    jobs = []
    for flavor in ("rtx-pro-6000", "l4x1"):
        for scene, full in SAMPLES.items():
            heavy = scene in ("interior", "volumetrics", "glass_caustics", "forest_or_city")
            if flavor == "l4x1" and scene in ("interior", "volumetrics"):
                continue
            frames = THREE[:2] if heavy and flavor == "l4x1" else THREE
            step = lambda tag, res=HD, samples=full, threshold=0.02: cell(scene, tag=tag, res=res, samples=samples, threshold=threshold, frames=frames)["steps"][0]
            steps = [step(f"res-{k}", RES[k]) for k in ("1080p", "360p", "720p", "vertical", "1440p", "4k")]
            steps += [step(f"spp-{n}", samples=n) for n in sorted({max(4, full // 16), full // 4, full // 2, full * 2})]
            if flavor == "rtx-pro-6000":
                steps += [step(f"thr-{t}", threshold=t) for t in (0, 0.01, 0.05, 0.1)]
                steps += [step(f"fix-{n}", samples=n, threshold=0) for n in sorted({max(4, full // 16), full // 4})]
            jobs.append(dict(name=f"{flavor}-{scene}", flavor=flavor, timeout="30m", blocks=[cell(scene) | {"steps": steps}]))
        blocks = []
        for scene in EEVEE[:3] + EEVEE[4:]:
            step = lambda tag, res=HD, samples=64: cell(scene, "eevee", tag=tag, res=res, samples=samples, frames=THREE)["steps"][0]
            steps = [step(f"res-{k}", RES[k]) for k in ("1080p", "360p", "720p", "vertical", "1440p", "4k")]
            blocks.append(cell(scene, "eevee") | {"steps": steps + [step(f"spp-{n}", samples=n) for n in (4, 16, 32, 128)]})
        jobs.append(dict(name=f"{flavor}-eevee", flavor=flavor, timeout="30m", blocks=blocks))
    return jobs


def shots():
    """Every frame of the 120-frame shots, each job a contiguous part, as a fleet does."""
    jobs = []
    parts = {"motion_graphics": 1, "isometric_room": 1, "product": 1, "forest_or_city": 3, "glass_caustics": 4, "interior": 8, "volumetrics": 10}
    for scene, n in parts.items():
        size = 120 // n
        for i in range(n):
            jobs.append(dict(name=f"{scene}-{i}", flavor="rtx-pro-6000", timeout="20m", blocks=[cell(scene, frames=list(range(i * size + 1, i * size + size + 1)), tag="shot")]))
    jobs.append(dict(name="eevee", flavor="rtx-pro-6000", timeout="20m", blocks=[cell(s, "eevee", frames=list(range(1, 121)), tag="shot") for s in EEVEE if s != "forest_or_city"]))
    return jobs


def processes():
    """1 to 4 Blender processes on one GPU, all rendering the same frames at the same time."""
    jobs = []
    for flavor in ("t4-small", "a10g-small", "l40sx1", "rtx-pro-6000"):
        for scene, engine, count in (("motion_graphics", "cycles", 12), ("motion_graphics", "eevee", 12), ("isometric_room", "eevee", 12), ("isometric_room", "cycles", 6), ("forest_or_city", "cycles", 4)):
            slow = scene == "forest_or_city" or engine == "cycles" and scene == "isometric_room"
            blocks = []
            for n in ((1, 2, 3) if slow and flavor != "rtx-pro-6000" and flavor != "l40sx1" else (1, 2, 3, 4)):
                blocks.append(cell(scene, engine, frames=SPREAD[:count], rounds=1 if slow else 3, procs=n) | {"block": f"{scene}-{engine}-x{n}"})
            jobs.append(dict(name=f"{flavor}-{scene}-{engine}", flavor=flavor, timeout="20m", blocks=blocks))
    return jobs


def multigpu():
    """One process per GPU, against one process that uses all GPUs for each frame."""
    jobs = []
    for flavor, gpus in (("a10g-largex2", 2), ("a10g-largex4", 4), ("l40sx4", 4), ("rtx-pro-6000x2", 2)):
        blocks = []
        for scene, engine, count in (("motion_graphics", "eevee", 12), ("motion_graphics", "cycles", 12), ("isometric_room", "cycles", 8), ("glass_caustics", "cycles", 4)):
            blocks.append(cell(scene, engine, frames=SPREAD[:count], procs=gpus, pin=True) | {"block": f"{scene}-{engine}-pinned"})
            if engine == "cycles":
                blocks.append(cell(scene, engine, frames=SPREAD[:count]) | {"block": f"{scene}-{engine}-together"})
        jobs.append(dict(name=flavor, flavor=flavor, timeout="12m", queue="20m", blocks=blocks))
    return jobs


def sweep():
    """Shots whose frame time varies on purpose: the camera shifts until the subject is out of the picture, and comes back."""
    every = list(range(1, 121))
    jobs = [dict(name=f"{s}", flavor="rtx-pro-6000", timeout="20m", blocks=[cell(s, frames=every, tag="sweep", sweep=True)]) for s in ("isometric_room", "product")]
    for i in range(4):
        jobs.append(dict(name=f"glass_caustics-{i}", flavor="rtx-pro-6000", timeout="20m", blocks=[cell("glass_caustics", frames=every[i * 30 : i * 30 + 30], tag="sweep", sweep=True)]))
    # EEVEE on several GPUs without choosing the Vulkan device: does every process land on GPU 0?
    jobs.append(dict(name="eevee-unpinned", flavor="rtx-pro-6000x2", timeout="10m", blocks=[cell("volumetrics", "eevee", frames=SPREAD[:12], procs=2) | {"block": "volumetrics-eevee-unpinned"}, cell("volumetrics", "eevee", frames=SPREAD[:12], procs=2, pin=True) | {"block": "volumetrics-eevee-pinned"}]))
    return jobs


def tiles():
    """4K with Blender's default tiles (2048 px) and without."""
    jobs = []
    for flavor in ("rtx-pro-6000", "l4x1", "t4-small"):
        scenes = ("motion_graphics", "isometric_room", "glass_caustics") if flavor == "rtx-pro-6000" else ("motion_graphics", "isometric_room")
        blocks = []
        for tile in (0, 2048):
            for scene in scenes:
                b = cell(scene, res=RES["4k"], frames=THREE, tag=f"4k-tile-{tile}")
                b["steps"][0]["tile"] = tile
                blocks.append(b | {"block": f"{scene}-cycles-tile{tile}"})
        jobs.append(dict(name=flavor, flavor=flavor, timeout="20m", blocks=blocks))
    return jobs


def denoise():
    """Why is 4K so slow on light scenes? Same frames with each denoiser and at sizes in between."""
    blocks = []
    for scene in ("motion_graphics", "isometric_room"):
        steps = []
        for size in (HD, [2560, 1440], [3200, 1800], RES["4k"]):
            for denoiser in ("none", "optix", "oidn"):
                steps.append(cell(scene, res=size, frames=THREE, tag=f"{size[1]}p-{denoiser}")["steps"][0] | {"denoiser": denoiser})
        blocks.append(cell(scene) | {"steps": steps})
    return [dict(name="rtx-pro-6000", flavor="rtx-pro-6000", timeout="20m", blocks=blocks)]


def tiles2():
    """Blender splits pictures above 2048 x 2048 pixels (4.2 MP), even with use_auto_tile off: does a larger tile size avoid it?"""
    jobs = []
    for flavor in ("rtx-pro-6000", "t4-small"):
        blocks = []
        for scene in ("motion_graphics", "isometric_room"):
            for tile in (2048, 4096):
                b = cell(scene, res=RES["4k"], frames=THREE, tag=f"4k-tile-{tile}")
                b["steps"][0]["tile"] = tile
                blocks.append(b | {"block": f"{scene}-cycles-tile{tile}"})
        jobs.append(dict(name=flavor, flavor=flavor, timeout="20m", blocks=blocks))
    return jobs


# ---- 480p, 720p, 1080p and 4K at our presets (2026-12-24): docs/hardware.md, "Small and large pictures"

SIZES = {"480p": [854, 480], "720p": [1280, 720], "1080p": HD, "4k": RES["4k"], "720p-vertical": [720, 1280], "1080p-vertical": [1080, 1920]}
FIVE = ("t4-small", "l4x1", "a10g-small", "l40sx1", "rtx-pro-6000")


def sizes():
    """The same frames at each size, `social` and `standard`, in one Blender per scene."""
    jobs = []
    groups = {"light": ["motion_graphics", "isometric_room", "product", "glass_caustics"], "forest": ["forest_or_city"], "interior": ["interior"], "volumetrics": ["volumetrics"]}
    for flavor in FIVE:
        big = flavor in ("l4x1", "l40sx1", "rtx-pro-6000")
        for name, scenes in (*groups.items(), ("eevee", EEVEE[:3] + EEVEE[4:])):
            blocks = []
            for scene in scenes:
                light = name in ("light", "eevee")
                names = [n for n in SIZES if (n != "4k" or big or light) and ("vertical" not in n or light)]
                steps = []
                for preset in ("social", "standard"):
                    for n in names:
                        count = (8 if scene == "motion_graphics" or name == "eevee" else 4) if light and n != "4k" else 2
                        step = dict(tag=f"{preset}-{n}", preset=preset, res=SIZES[n], samples=0, threshold=0, frames=SPREAD[:count])
                        steps.append(step | ({"caustics": True} if scene == "glass_caustics" else {}))
                engine = "eevee" if name == "eevee" else "cycles"
                blocks.append(cell(scene, engine) | {"steps": steps})
            jobs.append(dict(name=f"{flavor}-{name}", flavor=flavor, timeout="40m", blocks=blocks))
    return jobs


def small_processes():
    """Several Blenders on one GPU, by size: a small frame leaves the GPU idle for longer."""
    jobs, counts = [], {"t4-small": (1, 2, 3, 4), "l4x1": (1, 2, 3, 4), "a10g-small": (1, 2, 3), "l40sx1": (1, 2, 4, 6), "rtx-pro-6000": (1, 2, 4, 6, 8)}
    for flavor, tried in counts.items():
        for scene, engine in (("motion_graphics", "eevee"), ("isometric_room", "eevee"), ("product", "eevee"), ("motion_graphics", "cycles"), ("product", "cycles"), ("isometric_room", "cycles")):
            blocks = []
            for n in ("480p", "720p", "1080p"):
                for procs in tried:
                    step = dict(tag=f"social-{n}", preset="social", res=SIZES[n], samples=0, threshold=0, frames=SPREAD[:8], rounds=2, budget_s=25, min_frames=5)
                    blocks.append(cell(scene, engine, procs=procs) | {"block": f"{scene}-{engine}-{n}-x{procs}", "steps": [step]})
            jobs.append(dict(name=f"{flavor}-{scene}-{engine}", flavor=flavor, timeout="25m", blocks=blocks))
    return jobs


# ---- Can CPU jobs be cheaper than GPUs? (2026-12-24): docs/hardware.md, "Rendering on CPUs". Tables: cpu.py

CPUS = {"cpu-basic": 2, "cpu-upgrade": 8, "cpu-xl": 16, "cpu-performance": 32}  # vCPU
SLOW = ("cpu-basic", "cpu-upgrade")  # and cheap: cents per hour


def patient(flavor):
    """At least one frame, others while the budget lasts. A block that lasts longer than `kill_s` "did not finish"."""
    return dict(device="CPU", once=True, budget_s=420 if flavor in SLOW else 100, min_frames=1, kill_s=6000 if flavor in SLOW else 900)


def cpu_hd():
    """Real 1080p and 720p frames at the settings of the GPU table, on every CPU machine."""
    jobs = []
    for flavor in CPUS:
        for scene in SAMPLES:
            for size in ("1080p", "720p"):
                block = cell(scene, res=RES[size], tag=f"full-{size}", frames=SPREAD[:4], **patient(flavor))
                jobs.append(dict(name=f"{flavor}-{scene}-{size}", flavor=flavor, timeout="110m" if flavor in SLOW else "20m", blocks=[block]))
    return jobs


def _presets(scene, sizes, frames):
    more = {"caustics": True} if scene == "glass_caustics" else {}
    return [dict(tag=f"{name}-{n}", preset="social", res=RES[n], samples=samples, threshold=0, frames=frames) | more for n in sizes for name, samples in (("social", 0), ("spp32", 32))]


def cpu_presets():
    """Our `social` preset (64 samples, OpenImageDenoise), and the same with 32 samples."""
    jobs = []
    for flavor in CPUS:
        for scene in SAMPLES:
            for size in ("1080p", "720p"):
                rules = patient(flavor)
                budget = dict(budget_s=rules.pop("budget_s") // 2, min_frames=rules.pop("min_frames"))
                steps = [step | budget for step in _presets(scene, [size], SPREAD[:4])]
                jobs.append(dict(name=f"{flavor}-{scene}-{size}", flavor=flavor, timeout="110m" if flavor in SLOW else "20m", blocks=[cell(scene, **rules) | {"steps": steps}]))
    return jobs


def gpu_presets():
    """32 samples on GPUs: `sizes` has the 64."""
    jobs = []
    for flavor in ("t4-small", "l4x1", "l40sx1", "rtx-pro-6000"):
        for name, scenes in (("light", ["motion_graphics", "isometric_room", "product", "glass_caustics"]), ("heavy", ["forest_or_city", "interior", "volumetrics"])):
            blocks = [cell(s) | {"steps": _presets(s, ("1080p", "720p"), SPREAD[:4] if name == "light" else SPREAD[:2])} for s in scenes]
            jobs.append(dict(name=f"{flavor}-{name}", flavor=flavor, timeout="20m", blocks=blocks))
    return jobs


def cpu_levers():
    """Threads, several Blenders on one machine, tiles and the cost of the denoiser."""
    jobs = []
    split = {"cpu-basic": [(1, 1), (1, 2), (1, 4), (1, 16)], "cpu-upgrade": [(1, 4), (1, 8), (1, 16), (2, 4), (2, 8), (4, 2)],
             "cpu-xl": [(1, 8), (1, 16), (2, 8), (4, 4)], "cpu-performance": [(1, 16), (1, 32), (2, 16), (4, 8), (8, 4)]}  # fmt: skip
    for flavor, tried in split.items():
        for scene in ("motion_graphics", "product"):
            blocks = []
            for procs, threads in tried:
                step = _presets(scene, ["720p"], SPREAD[:4])[0] | dict(budget_s=300 if flavor in SLOW else 60, min_frames=2)
                blocks.append(cell(scene, procs=procs, threads=threads, device="CPU") | {"block": f"{scene}-p{procs}-t{threads}", "steps": [step]})
            jobs.append(dict(name=f"{flavor}-{scene}", flavor=flavor, timeout="60m" if flavor in SLOW else "15m", blocks=blocks))
    for flavor in ("cpu-upgrade", "cpu-performance"):
        steps = []
        for n in ("1080p", "720p"):
            base = _presets("motion_graphics", [n], SPREAD[:2])[1]
            steps += [base | dict(tag=f"{n}-oidn"), base | dict(tag=f"{n}-none", denoiser="none"), base | dict(tag=f"{n}-tile512", tile=512)]
        jobs.append(dict(name=f"{flavor}-denoise", flavor=flavor, timeout="30m", blocks=[cell("motion_graphics", device="CPU") | {"steps": steps}]))
    return jobs


def gpu_720p():
    """The GPU table at 720p, where `scaling` has only rtx-pro-6000 and l4x1."""
    jobs = []
    for flavor in ("t4-small", "l40sx1"):
        for scenes in (("motion_graphics", "isometric_room", "product", "glass_caustics"), ("forest_or_city", "interior", "volumetrics")):
            blocks = [cell(s, res=RES["720p"], tag="full-720p", frames=THREE[:2] if s in ("interior", "volumetrics") else THREE) for s in scenes]
            jobs.append(dict(name=f"{flavor}-{scenes[0]}", flavor=flavor, timeout="20m", blocks=blocks))
    return jobs


def gpu_several():
    """Several Blenders on one GPU for the light scene and the forest, at the settings where `processes` and `small_processes` did not try them."""
    jobs = []
    for flavor, tried in {"t4-small": (2,), "l4x1": (2, 3), "rtx-pro-6000": (4,)}.items():
        blocks = []
        for size in ("1080p", "720p"):
            for n in tried:
                step = dict(rounds=2, min_frames=8)
                full = cell("motion_graphics", res=RES[size], tag=f"full-{size}", frames=SPREAD[:8], procs=n)
                full["steps"][0] |= step
                spp32 = _presets("motion_graphics", [size], SPREAD[:8])[1] | step
                blocks += [full | {"block": f"full-{size}-x{n}"}, cell("motion_graphics", procs=n) | {"block": f"spp32-{size}-x{n}", "steps": [spp32]}]
        jobs.append(dict(name=flavor, flavor=flavor, timeout="15m", blocks=blocks))
    for flavor, n in {"l4x1": 2, "l40sx1": 2, "rtx-pro-6000": 4}.items():  # many instances: the CPU of the machine is the limit, so sharing helps
        blocks = [cell("forest_or_city", procs=n) | {"block": f"{s['tag']}-x{n}", "steps": [s]} for size in ("1080p", "720p") for s in _presets("forest_or_city", [size], SPREAD[:4])]
        jobs.append(dict(name=f"{flavor}-forest", flavor=flavor, timeout="25m", blocks=blocks))
    return jobs
