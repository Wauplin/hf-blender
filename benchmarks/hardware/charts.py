"""../data/hardware_summary.json -> docs/img/hardware-*-light.png and -dark.png. `python3 charts.py` (needs matplotlib)"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, NullFormatter, NullLocator  # noqa: E402

HERE = Path(__file__).parent
OUT = HERE.parents[1] / "docs/img"
D = json.loads((HERE.parent / "data/hardware_summary.json").read_text())
THEMES = {
    "light": dict(surface="#ffffff", text="#191919", muted="#666666", grid="#e4e4e4", c=["#257de0", "#f47230", "#00b894", "#f2a600"]),
    "dark": dict(surface="#191919", text="#efefef", muted="#9c9c9c", grid="#333333", c=["#338ced", "#e76624", "#00a888", "#d28e05"]),
}
MARK = ["o", "s", "^", "D"]
FOOT = "Measured 2026-12-23, Blender 5.2.6, Hugging Face Jobs."


def figure(t, n, title, note, height=4.3):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": t["text"], "axes.labelcolor": t["muted"], "xtick.color": t["muted"], "ytick.color": t["muted"]})
    fig, axes = plt.subplots(1, n, figsize=(10, height), facecolor=t["surface"], squeeze=False)
    fig.text(0.015, 0.965, title, fontsize=13, fontweight="bold", va="top")
    fig.text(0.015, 0.02, f"{note} {FOOT}", fontsize=8.5, color=t["muted"])
    for ax in axes[0]:
        ax.set_facecolor(t["surface"])
        ax.grid(color=t["grid"], linewidth=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        for side in ax.spines:
            ax.spines[side].set_visible(False)
    return fig, axes[0]


def plain(ax, x=None, y=None, fx="{:g}", fy="{:g}"):
    for axis, ticks, f in ((ax.xaxis, x, fx), (ax.yaxis, y, fy)):
        if ticks:
            axis.set_ticks(ticks)
            axis.set_major_formatter(FuncFormatter(lambda v, _, f=f: f.format(v)))
            axis.set_minor_formatter(NullFormatter())
            axis.set_minor_locator(NullLocator())


def draw(ax, t, i, x, y, label):
    ax.plot(x, y, color=t["c"][i], linewidth=2, marker=MARK[i], markersize=8, markeredgecolor=t["surface"], markeredgewidth=1.5, label=label, solid_capstyle="round")


def legend(ax, t, **k):
    ax.legend(frameon=False, labelcolor=t["text"], fontsize=9, **k)


def choice(t):
    """Price of 1000 frames against seconds per frame."""
    fig, axes = figure(t, 3, "Slow GPUs are the bargain on simple scenes, not on heavy ones", "1920x1080, one GPU, list price without start time or minute rounding. Lower left is better.")
    near = {}  # label offsets where dots are close
    near["simple"] = {"t4-small": (0, 9, "center"), "l4x1": (0, -16, "center"), "a10g-small": (8, 4, "left"), "a10g-large": (0, 9, "center"), "l40sx1": (0, -16, "center"), "rtx-pro-6000": (0, 9, "center")}
    near["medium"] = {"l4x1": (0, -16, "center"), "a10g-small": (-8, 2, "right"), "a10g-large": (0, 9, "center"), "l40sx1": (0, -16, "center")}
    near["heavy"] = {"l40sx1": (0, -16, "center"), "a10g-small": (0, -16, "center")}
    for ax, (kind, scene, engine, name, xs, ys) in zip(axes, [
        ("simple", "isometric_room", "eevee", "Simple: EEVEE room", [0.4, 0.6, 1, 1.5], [0.15, 0.2, 0.3, 0.4]),
        ("medium", "product", "cycles", "Medium: Cycles product shot", [1, 2, 5, 10], [0.75, 1, 1.5, 2]),
        ("heavy", "interior", "cycles", "Heavy: Cycles interior", [20, 50, 100, 200], [10, 15, 20, 25]),
    ]):  # fmt: skip
        ax.set_xscale("log"), ax.set_yscale("log")
        for r in D["matrix"]:
            if (r["scene"], r["engine"]) == (scene, engine) and r.get("size") == "1080p" and r["flavor"][:3] in ("t4-", "l4x", "a10", "l40", "rtx"):
                ax.plot(r["median_s"], r["usd_1000"], "o", color=t["c"][0], markersize=10, markeredgecolor=t["surface"], markeredgewidth=1.5)
                dx, dy, ha = near[kind].get(r["flavor"], (0, 9, "center"))
                ax.annotate(r["flavor"], (r["median_s"], r["usd_1000"]), (dx, dy), textcoords="offset points", ha=ha, fontsize=9, color=t["text"])
        plain(ax, xs, ys, fy="${:g}")
        ax.set_xlim(xs[0] * 0.75, xs[-1] * 1.45), ax.set_ylim(ys[0] * 0.88, ys[-1] * 1.15)
        ax.set_title(name, fontsize=10.5, loc="left", color=t["text"])
        ax.set_xlabel("seconds per frame (log)")
    axes[0].set_ylabel("dollars per 1000 frames (log)")
    fig.subplots_adjust(left=0.075, right=0.985, top=0.82, bottom=0.2, wspace=0.24)
    return fig


def scaling(t):
    """Time against size and samples."""
    fig, axes = figure(t, 2, "In Cycles, time follows the pixels; samples cost less, since easy pixels stop early", "rtx-pro-6000, 3 frames, noise threshold 0.02. Cycles at 4K: with Blender's default tiles.")
    size = {"360p": 0.23, "720p": 0.92, "1080p": 2.07, "1440p": 3.69, "4k": 8.29}
    rows = {(r["scene"], r["engine"]): r for r in D["laws"] if r["flavor"] == "rtx-pro-6000"}
    for i, (key, name) in enumerate([(("interior", "cycles"), "Cycles interior"), (("product", "cycles"), "Cycles product"), (("forest_or_city", "cycles"), "Cycles, 48,000 instances"), (("product", "eevee"), "EEVEE product")]):
        r = rows[key]
        draw(axes[0], t, i, [size[k] for k in r["seconds"]], [v / r["seconds"]["1080p"] for v in r["seconds"].values()], name)
        full = {"interior": 384, "product": 128, "forest_or_city": 128}[key[0]] if key[1] == "cycles" else 64
        draw(axes[1], t, i, [int(n) / full for n in r["samples"]], list(r["samples"].values()), name)
    for ax in axes:
        ax.set_xscale("log"), ax.set_yscale("log")
    plain(axes[0], list(size.values()), [0.1, 0.2, 0.5, 1, 2, 5])
    axes[0].set_xticklabels(["640x360", "720p", "1080p", "1440p", "4K"])
    axes[0].set_title("Picture size, against 1080p", fontsize=10.5, loc="left", color=t["text"])
    axes[0].set_ylabel("time of a frame, relative (log)")
    plain(axes[1], [1 / 16, 1 / 4, 1 / 2, 1, 2], [0.1, 0.2, 0.5, 1, 2])
    axes[1].set_xticklabels(["1/16", "1/4", "1/2", "1", "x2"])
    axes[1].set_title("Samples, against the setting of the scene", fontsize=10.5, loc="left", color=t["text"])
    legend(axes[0], t, loc="upper left")
    fig.subplots_adjust(left=0.07, right=0.985, top=0.82, bottom=0.16, wspace=0.14)
    return fig


def sampling(t):
    fig, (ax,) = figure(t, 1, "Five sampled frames predict a shot within 2%, within 6% when frame times vary a lot", "Error of the mean frame time, 90th percentile over random parts of 14 complete 120-frame shots.", 4.0)
    e = {int(k): v for k, v in D["sampling"]["error_by_k"].items() if int(k) >= 2}
    for i, (group, name) in enumerate((("plain", "Ordinary shots (frame times vary by 1 to 7%)"), ("sweep", "Shots where the subject leaves the picture (up to 7 times)"))):
        draw(ax, t, i, list(e), [100 * v[group]["even_p90"] for v in e.values()], name)
    ax.set_yscale("log")
    plain(ax, [2, 3, 4, 5, 6, 8, 10, 15, 20], [0.5, 1, 2, 5, 10, 20, 50], fy="{:g}%")
    ax.set_xlabel("sampled frames, evenly spaced"), ax.set_ylabel("error, p90 (log)")
    legend(ax, t, loc="upper right")
    fig.subplots_adjust(left=0.08, right=0.985, top=0.86, bottom=0.2)
    return fig


def processes(t):
    fig, axes = figure(t, 3, "Several Blenders on one GPU: up to 3.4 times the frames, but only for light scenes", "1920x1080. Frames per second of the whole GPU, one process = 1.")
    for ax, (scene, engine, name) in zip(axes, [("motion_graphics", "eevee", "EEVEE motion graphics, 0.3 to 0.8 s"), ("isometric_room", "eevee", "EEVEE room, 0.4 to 1.4 s"), ("isometric_room", "cycles", "Cycles room, 1.2 to 8.4 s")]):
        for i, flavor in enumerate(("rtx-pro-6000", "l40sx1", "a10g-small", "t4-small")):
            rows = [r for r in D["processes"] if r["kind"] == "processes" and (r["flavor"], r["scene"], r["engine"]) == (flavor, scene, engine)]
            rows.sort(key=lambda r: r["setup"])
            draw(ax, t, i, [int(r["setup"][1:]) for r in rows], [r["gain"] for r in rows], flavor)
        ax.set_ylim(0, 4), plain(ax, [1, 2, 3, 4], [0, 1, 2, 3, 4], fy="x{:g}")
        ax.set_title(name, fontsize=10.5, loc="left", color=t["text"])
        ax.set_xlabel("processes on the GPU")
    legend(axes[0], t, loc="upper left")
    fig.subplots_adjust(left=0.055, right=0.985, top=0.82, bottom=0.2, wspace=0.16)
    return fig


OUT.mkdir(exist_ok=True)
for theme, t in THEMES.items():
    for name, f in (("choice", choice), ("scaling", scaling), ("sampling", sampling), ("processes", processes)):
        fig = f(t)
        fig.savefig(OUT / f"hardware-{name}-{theme}.png", dpi=150, facecolor=t["surface"])
        plt.close(fig)
