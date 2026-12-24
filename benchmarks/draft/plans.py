"""What each plan measures. A job has blocks, a block is one or several Blenders on one scene in one look."""

SCENES = ("motion_graphics", "isometric_room", "product", "glass_caustics", "interior", "volumetrics", "forest_or_city")
LOOKS = ("workbench", "eevee", "eevee-flat", "cycles", "cycles-noisy")
SPREAD = [1, 18, 35, 52, 69, 86, 103, 120]
KEEP = [1, 52, 103]


def block(scene, look, sizes=("360p", "480p"), frames=SPREAD, procs=1, budget_s=8, kill_s=90, keep=None, samples=None, **more):
    name = f"{scene}-{look}" + (f"-s{samples}" if samples else "") + (f"-x{procs}" if procs > 1 else "")
    out = dict(block=name, scene=scene, look=look, engine="cycles", procs=procs, kill_s=kill_s,
               steps=[dict(size=s, frames=list(frames), budget_s=budget_s) for s in sizes], **more)  # fmt: skip
    if samples:
        out["samples"] = samples
    if keep:
        out |= dict(keep=KEEP, keep_as=f"{keep}/{scene}-{look}" + (f"-s{samples}" if samples else ""))
    return out


def first_look():
    """Every look of every scene, to open the pictures."""
    return [dict(name=look, flavor="l4x1", timeout="8m", blocks=[block(s, look, ("480p",), KEEP, budget_s=30, kill_s=100, keep="v1") for s in SCENES]) for look in LOOKS]


def reference():
    """The same frames with a normal final: Cycles, preset social."""
    light = [block(s, "final", ("360p", "480p"), KEEP, budget_s=60, kill_s=200, keep="v1") for s in SCENES]
    return [dict(name="final", flavor="l40sx1", timeout="12m", blocks=light)]


def second_look():
    """After the corrections of glass and sky; Cycles with fewer samples."""
    cells = [("workbench", 0), ("eevee", 0), ("eevee", 2), ("cycles", 2), ("cycles", 4)]
    return [dict(name=f"{look}-{n}", flavor="l4x1", timeout="8m", blocks=[block(s, look, ("480p",), KEEP, budget_s=30, kill_s=100, keep="v2", samples=n) for s in SCENES]) for look, n in cells]


# ---- the matrix: every look, two sizes, every machine

GPUS = ("t4-small", "t4-medium", "l4x1", "a10g-small", "a10g-large", "l40sx1", "rtx-pro-6000")
CPUS = ("cpu-basic", "cpu-upgrade", "cpu-xl", "cpu-performance")
FEW = ("motion_graphics", "isometric_room", "interior", "forest_or_city")  # on the machines that cost dollars per hour for a CPU


def matrix_gpu():
    return [
        dict(name=f"{flavor}-{look}", flavor=flavor, timeout="10m", queue="20m", blocks=[block(s, look, budget_s=2.5, kill_s=60) for s in SCENES])
        for flavor in GPUS for look in LOOKS
    ]  # fmt: skip


def matrix_cpu():
    """A job per cell on the machines that cost cents per hour. EEVEE and Workbench draw with Mesa's llvmpipe."""
    jobs = [
        dict(name=f"{flavor}-{s}-{look}", flavor=flavor, timeout="8m", blocks=[block(s, look, budget_s=60, kill_s=330)])
        for flavor in CPUS[:2] for s in SCENES for look in LOOKS if look != "eevee-flat"
    ]  # fmt: skip
    for flavor in CPUS[2:]:
        for look in ("workbench", "eevee", "cycles", "cycles-noisy"):
            jobs.append(dict(name=f"{flavor}-{look}", flavor=flavor, timeout="6m", blocks=[block(s, look, budget_s=6, kill_s=70) for s in FEW]))
    return jobs


def several():
    """Several Blenders on one machine."""
    jobs = []
    tried = {"t4-small": (2, 3), "l4x1": (2, 4), "a10g-small": (2, 3), "l40sx1": (4, 6), "rtx-pro-6000": (4, 8, 12), "cpu-upgrade": (2, 4), "cpu-xl": (4, 8), "cpu-performance": (4, 8, 16)}  # fmt: skip
    for flavor, counts in tried.items():
        for look in ("cycles", "eevee") if flavor in GPUS else ("cycles",):
            blocks = [block(s, look, ("480p",), SPREAD * 3, procs=n, budget_s=60 if flavor == "cpu-upgrade" else 6, kill_s=200 if flavor == "cpu-upgrade" else 60)
                      for s in FEW for n in counts]  # fmt: skip
            jobs.append(dict(name=f"{flavor}-{look}", flavor=flavor, timeout="25m" if flavor == "cpu-upgrade" else "12m", queue="20m", blocks=blocks))
    return jobs


def cpu_samples():
    """One and two samples instead of four, where a CPU is slow; the default again, with its pictures."""
    return [dict(name=f"{s}-{n}", flavor="cpu-upgrade", timeout="8m", blocks=[block(s, "cycles", ("360p", "480p"), KEEP + [18, 86], budget_s=60, kill_s=300, keep="v3", samples=n)])
            for s in SCENES for n in (1, 2, 4)]  # fmt: skip


def last_look():
    """EEVEE again, for its glass."""
    return [dict(name="eevee", flavor="l4x1", timeout="8m", blocks=[block(s, "eevee", ("480p",), KEEP, budget_s=30, kill_s=100, keep="v4") for s in SCENES[:5]])]
