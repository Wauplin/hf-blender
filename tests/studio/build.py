"""Sample data to work on the studio (serve.mjs), from public data only: benchmarks/data, docs, examples, and the public bucket hf-blender-media.

    python tests/studio/build.py            # writes tests/studio/data.json
    python tests/studio/build.py --shots DIR   # also the thumbnails of the shots, from the public videos in DIR (needs ffmpeg)

Prices, times, fleets and frame counts of the renders are measured, see each source below. Invented:
file sizes (a typical PNG of that size), how a total of many small runs is split between them, the drafts, the prices and times of the pictures
(their scene, a lamp, was rendered for this folder), and the run that is "live". Assets and songs: see made.py.
"""

import argparse
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
DATA = ROOT / "benchmarks" / "data"
MEDIA = "https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/"
MADE = json.loads((HERE / "made.json").read_text())
PNG = {"1080p": 2_600_000, "480p": 420_000, "4k": 8_900_000}


def load(name):
    return json.loads((DATA / name).read_text())


def epoch(run):
    return datetime.strptime(run[:13], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc).timestamp()


class Project:
    def __init__(self, name, title, text, engine="CYCLES", size=(1920, 1080), fps=24, samples=64):
        self.name, self.engine, self.size, self.fps, self.samples = name, engine, size, fps, samples
        self.rows, self.runs, self.states, self.bakes, self.media, self.records, self.last = [], {}, {}, {}, {}, {}, 0
        self.texts = {"PROJECT.md": f"# {title}\n\n{text}\n\n## Notes\nSample data of the studio.\n"}
        self.row("PROJECT.md", 1, 1400, 0)

    def row(self, path, count, size, at):
        self.rows.append([path, count, size, at])
        self.last = max(self.last, at)

    def frames(self, key, count, at, kind="1080p", thumb=None):
        folder = f"shots/{key}"
        self.row(f"{folder}/frames/{{n}}.png", count, PNG[kind], at)
        self.row(f"{folder}/shot.json", 1, 3000, at)
        self.row(f"{folder}/src/shot.py", 1, 14000, at)
        if thumb:
            self.media[f"{folder}/frames/"] = f"./sample/shots/{thumb}.webp"

    def run(
        self,
        name,
        kind,
        shots,
        usd,
        time=None,
        fleet=(),
        out=(),
        video=None,
        rendered=0,
        reused=0,
        estimate=None,
        timings=None,
        seconds=None,
        status="done",
        engine=None,
        gpu=None,
        source=60_000,
        command=None,
        size=None,
    ):
        at, prefix = epoch(name), f"runs/{name}"
        width, height = size or self.size
        result = {"images": len(out)} if kind != "render" else {}
        if video:
            result = {
                "video": video,
                "seconds": seconds,
                "check": {
                    "ok": True,
                    "problems": [],
                    "fps": self.fps,
                    "duration": seconds,
                    "width": width,
                    "height": height,
                },
            }
        self.runs[name] = {
            "run": name, "project": self.name, "kind": kind, "launched": at, "fleet": [list(f) for f in fleet], "shots": shots,
            "command": command, "max_usd": None, "estimate": estimate,
            "actual": {"status": status, "error": None, "time_s": time, "cost_usd": usd, "frames_rendered": rendered,
                       "frames_reused": reused, "result": result},
        }  # fmt: skip
        info = {
            "engine": engine or self.engine,
            "width": width,
            "height": height,
            "fps": self.fps,
            "samples": self.samples,
        }
        self.states[name] = {"status": status, "stage": "done", "shots": {
            shot: {"info": info, "place": {"flavor": gpu or (fleet[0][0] if fleet else None)}, "timings": (timings or {}).get(shot, [0, 0])}
            for shot in shots}}  # fmt: skip
        self.row(f"{prefix}/run.json", 1, 3000, at)
        self.row(f"{prefix}/state.json", 1, 60_000, at)
        self.row(f"{prefix}/code/hf_blender/part{{n}}.py", 86, 34_000, at)
        self.row(f"{prefix}/source/scene.py", 1, source, at)
        for file, bytes_, url in out:
            self.row(f"{prefix}/out/{file}", 1, bytes_, at)
            if url:
                self.media[f"{prefix}/out/{file}"] = url if url.startswith("./") else MEDIA + url

    def draft(self, name, shots, usd, time, seconds, video, poster):
        """`hf blender film draft`: the whole film, small and rough. Its price and time are invented."""
        out = [("film.mp4", 2_900_000, video), ("poster.jpg", 60_000, poster)]
        self.run(name, "draft", {shot: f"{shot}-{0xDA:08x}" for shot in shots}, usd, time, [("rtx-pro-6000", 4)], out, "film.mp4", rendered=sum(shots.values()), seconds=seconds, size=(854, 480), engine="BLENDER_EEVEE")  # fmt: skip
        self.row("latest/draft.mp4", 1, 2_900_000, epoch(name))
        self.media["latest/draft.mp4"] = MEDIA + video
        self.row("source/film.toml", 1, 2_000, epoch(name))
        for shot, count in shots.items():
            self.frames(f"{shot}-{0xDA:08x}", count, epoch(name), "480p")

    def images(self, name, scene, rows, usd, time, fleet, kind="image", version=1, samples=512, command=None):
        """`hf blender image`. rows: (name, size, width, height, thumbnail, what else is not as usual)."""
        ext, dpi = "jpg" if kind == "draft" else "png", {"a3": 300}
        shots = {row[0]: f"{row[0]}-{version:08x}" for row in rows}
        pace = {row[0]: round(5 + 2.0e-6 * row[2] * row[3] * samples / 512, 1) for row in rows}
        self.run(name, kind, shots, usd, time, [fleet], rendered=len(rows), command=command,
                 timings={shot: [1, seconds] for shot, seconds in pace.items()})  # fmt: skip
        found = []
        for picture, size, width, height, thumb, more in rows:
            weight = round(width * height * (0.12 if ext == "jpg" else 1.25))
            for path, bytes_ in ((f"{picture}.{ext}", weight), (f"previews/{picture}.webp", 90_000)):
                self.row(f"runs/{name}/out/{path}", 1, bytes_, epoch(name))
                self.media[f"runs/{name}/out/{path}"] = f"./sample/shots/{thumb}.webp"
            key = shots[picture]
            self.row(f"shots/{key}/frames/{{n}}.png", 1, weight if ext == "png" else weight * 8, epoch(name))
            self.row(f"shots/{key}/image.json", 1, 700, epoch(name))
            found.append({"name": picture, "file": f"{picture}.{ext}", "preview": f"previews/{picture}.webp", "width": width, "height": height,
                          "size": size, "dpi": dpi.get(size), "bytes": weight, "format": ext, "color_depth": 8, "transparent": False, "camera": "Front",
                          "frame": 1, "params": {}, "engine": self.engine, "samples": samples, "seconds": pace[picture], "flavor": fleet[0],
                          "reused": False, "shot": key, "source": scene, "blender": "5.2.6", "seed": 0, **more})  # fmt: skip
            if kind == "image":
                self.row(f"latest/images/{picture}.png", 1, weight, epoch(name))
        self.runs[name]["actual"]["result"] = {"images": found, "contact": "contact.jpg", "latest": [], "warnings": []}
        self.states[name]["shots"] |= {
            row[0]: {**self.states[name]["shots"][row[0]], "info": {"engine": self.engine, "width": row[2], "height": row[3], "samples": samples}}
            for row in rows
        }  # fmt: skip

    # ---- assets and songs, as `hf blender asset` and `hf blender song` leave them

    def make(self, kind, name, chosen, takes, files, **more):
        """takes: {number: (what of its record, epoch)}. files(number): {name in the take: (bytes, sample or None, name when chosen or None, record or None)}."""
        folder = f"{'assets' if kind == 'asset' else 'audio'}/{name}"
        for number, (_, at) in takes.items():
            for file, (size, sample, above, record) in files(number).items():
                for path in [f"takes/{number}/{file}"] + ([above] if above and number == chosen else []):
                    self.row(f"{folder}/{path}", 1, size, at)
                    if sample:
                        self.media[f"{folder}/{path}"] = f"./sample/made/{sample}"
                    if record:
                        self.records[f"{folder}/{path}"] = record
        record = {"kind": kind, "name": name, "file": f"{name}.glb" if kind == "asset" else "song.flac", "take": chosen, "made": iso(max(at for _, at in takes.values())),
                  "takes": [{"take": number, "made": iso(at), **take} for number, (take, at) in takes.items()], "note": "Check the licence of each model for your use.", **more}  # fmt: skip
        self.row(f"{folder}/{kind}.json", 1, len(json.dumps(record)), self.last)
        self.records[f"{folder}/{kind}.json"] = record

    def asset(self, name, sample, takes, chosen=1, motion=None, warnings=()):
        """takes: {number: (file of made.json, run or None, price, epoch)}"""
        results = {number: MADE[f"{file}.result"] for number, (file, *_) in takes.items()}

        def files(number):
            shape = f"{sample}.glb" if sample == "boy" else None
            found = {"model.glb": (results[number]["bytes"], shape, None if motion else f"{name}.glb", None), "preview.jpg": (240_000, f"{takes[number][0]}-sides.webp", "preview.jpg", None),
                     "input.png": (540_000, f"{sample}-input.webp", "input.png", None)}  # fmt: skip
            if motion and number == chosen:
                found |= {"rigged.glb": (10_508_044, shape, f"{name}.glb", None), "motion.jpg": (324_331, f"{sample}-motion.webp", "motion.jpg", None)}
            return found

        def said(result, number):
            _, run, usd, _ = takes[number]
            facts = {key: result[key] for key in ("faces", "bytes", "size", "front")} | {"warnings": list(warnings) or result["warnings"]}
            return {**origin(result, run, usd), "seed": result["settings"]["seed"], "from": f"{name}.jpg", "facts": facts}

        self.make("asset", name, chosen, {n: (said(results[n], n), take[3]) for n, take in takes.items()}, files, **({"motion": motion} if motion else {}))  # fmt: skip

    def song(self, name, takes, chosen, style, run, usd, at, result=None):
        """takes: {number: facts}"""
        def files(number):
            found = {"song.flac": (5_161_398, f"{name}-{number}.ogg", "song.flac", None)}
            for kind in ("beats", "captions"):
                if record := MADE.get(f"{name}.{number}.{kind}"):
                    found[f"{kind}.json"] = (len(json.dumps(record)), None, f"{kind}.json", record)
            return found

        self.make("song", name, chosen, {n: ({**origin(result, run, usd), "seed": 6 + n, "from": style, "settings": {"style": style}, "facts": facts}, at) for n, facts in takes.items()}, files)  # fmt: skip

    def text(self, path, file):
        content = (ROOT / file).read_text()
        self.texts[path] = content
        self.row(path, 1, len(content), self.last)

    def dump(self):
        return {key: getattr(self, key) for key in ("name", "rows", "runs", "states", "bakes", "media", "texts", "records")}


def iso(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def origin(result, run, usd):
    return {"preset": "best", "place": "job" if run else "space", "hardware": "rtx-pro-6000" if run else "ZeroGPU", "gpu_seconds": result["seconds"]["gpu"], "cost_usd": usd, "run": run, "models": result["models"]}  # fmt: skip


def guess(row):
    return row and {
        "time_p50": row["p50_s"],
        "time_p90": row["p90_s"],
        "cost_p50": row["p50_usd"],
        "cost_p90": row["p90_usd"],
    }


def paper_plane():
    """film_paper_plane.json: three renders in full, and the total of everything else."""
    data = load("film_paper_plane.json")
    p = Project(
        "paper-plane",
        "Paper Plane",
        "One sheet of paper flies through seven worlds. 40 seconds, path traced, made only of Python.",
    )
    names = ["desk", "city", "canyon", "clockwork", "reef", "aurora", "home"]
    versions = {"20261224-0134-film-b577": "1a", "20261224-0150-film-ade3": "2b", "20261224-0210-film-944f": "2b"}
    looks = 34
    for index in range(looks):  # "look stills (34 runs)"
        shot, at = (
            names[index % 7],
            f"2026122{3 if index < 24 else 4}-{'23' if index < 24 else '00'}{(index * 2) % 58:02d}",
        )
        key = f"{shot}-{index:08x}"
        p.run(f"{at}-still-{index + 4096:04x}", "still", {shot: key}, round(data["spend_usd"]["look stills (34 runs)"] / looks, 4),
              fleet=[("rtx-pro-6000", 1)], rendered=1, out=[(f"{shot}-0060.jpg", 240_000, f"./sample/shots/paper-plane-{shot}.webp")])  # fmt: skip
        p.frames(key, 1, epoch(f"{at}-x"), thumb=f"paper-plane-{shot}")
    tests = {name: f"{name}-{7:08x}" for name in names}
    for index, at in enumerate(("20261223-2347", "20261223-2356", "20261223-2358")):  # "motion tests (3 runs)"
        p.run(f"{at}-preview-{index + 8192:04x}", "render", tests, round(data["spend_usd"]["motion tests (3 runs)"] / 3, 4), rendered=320,
              fleet=[("rtx-pro-6000", 4)], video="film.mp4", seconds=40, size=(854, 480), out=[("film.mp4", 5_471_407, "films/paper-plane/paper-plane-v1-small.mp4")])  # fmt: skip
    for key in tests.values():
        p.frames(key, 137, epoch("20261223-2358-x"), "480p")
    for index in range(5):  # "estimates (5 runs)"
        p.run(f"20261224-0{105 + index * 4}-estimate-rtx-pro-6000-{index + 12288:04x}", "estimate", {n: f"{n}-{0x2B:08x}" for n in names},
              round(data["spend_usd"]["estimates (5 runs)"] / 5, 4), fleet=[("rtx-pro-6000", 1)], rendered=35)  # fmt: skip
    kept = {}
    for name, row in data["runs"].items():
        measured = row["shots"]
        for shot in names:
            if shot in measured or shot not in kept:
                kept[shot] = f"{shot}-{int(versions[name], 16) if name[9:13] != '0210' else 0x3C:08x}"
        timings = {}
        for shot, gpus in measured.items():
            count = sum(gpu["frames"] for gpu in gpus.values())
            timings[shot] = [count, round(sum(gpu["frames"] * gpu["mean_s"] for gpu in gpus.values()) / count, 3)]
            p.frames(kept[shot], count, epoch(name) + row["actual"]["s"], thumb=f"paper-plane-{shot}")
        final = name.endswith("944f")
        out = [("film.mp4", 58_274_236, final and "films/paper-plane/paper-plane-v1.mp4"), ("poster.jpg", 300_950, "films/paper-plane/paper-plane-v1-poster.jpg"),
               ("contact.jpg", 680_694, "films/paper-plane/paper-plane-v1-contact.jpg"), ("preview.mp4", 5_471_407, final and "films/paper-plane/paper-plane-v1-small.mp4")]  # fmt: skip
        fleet = {
            "b577": [("rtx-pro-6000", 12)],
            "ade3": [("rtx-pro-6000", 12), ("l40sx1", 3)],
            "944f": [("rtx-pro-6000", 10)],
        }[name[-4:]]
        p.run(name, "render", dict(kept), row["actual"]["usd"], row["actual"]["s"], fleet, out, "film.mp4", row["frames"], 984 - row["frames"] if final else 0,
              guess(row["estimate"]), timings, 40, command="hf blender film render paper-plane --max-usd 9")  # fmt: skip
        p.text(f"runs/{name}/film/film.toml", "examples/films/paper-plane/film.toml")
        p.text(f"runs/{name}/film/shots/aurora.py", "examples/films/paper-plane/shots/aurora.py")
    return p


def how_it_works():
    """how_it_works_runs.json: each run, from the billing records."""
    p = Project(
        "how-it-works",
        "How it works",
        "A paper boat explains hf-blender in 39 seconds, with a voice.",
        "BLENDER_EEVEE",
        fps=30,
        samples=32,
    )
    frames = {
        "write": 162,
        "price": 162,
        "fleet": 162,
        "film": 144,
        "bill": 198,
        "change": 144,
        "loop": 198,
    }  # its film.toml
    # what each run rendered: the README of the film, and the counts of its records
    made = {
        "2d0a": {"write": 162, "price": 162, "fleet": 123, "film": 55, "bill": 198, "loop": 198},
        "bdd6": {"fleet": 39, "film": 89, "change": 144},
        "b23e": frames,
        "5328": {"change": 144},
        "e8ff": {"write": 162, "price": 162, "loop": 198},
        "1394": {},
    }
    kept = {}
    for row in load("how_it_works_runs.json")["runs"]:
        name, kind, slug = row["run"], row["kind"], row["run"][14:-5]
        at = epoch(name)
        film = kind == "render" and slug == "film"
        some = list(frames)[: min(7, row["frames_rendered"])] or list(frames)
        if film:
            rendered = made[name[-4:]]
            new = 1 if name[-4:] in ("2d0a", "bdd6") else 2 if name[-4:] == "b23e" else 3
            for shot in rendered:
                kept[shot] = f"{shot}-{new:08x}"
            kept.setdefault("change", f"change-{1:08x}")
            shots = {shot: kept[shot] for shot in frames}
        else:
            digit = 0x99 if slug == "preview" else 0x55 if kind == "estimate" else 0x66
            shots = {shot: f"{shot}-{digit:08x}" for shot in (frames if kind != "still" else some)}
        out, extra = [], {}
        if kind == "still":
            out = [
                (f"{i}.0s-{shot}-16x9.jpg", 210_000, f"./sample/shots/how-it-works-{shot}.webp")
                for i, shot in enumerate(some)
            ]
        if kind == "render" and row["status"] == "done":
            last = name.endswith("1394")
            out = [("film.mp4", 28_442_056 if film else 3_100_000, last and "films/how-it-works/how-it-works-v1.mp4"), ("poster.jpg", 322_776, "films/how-it-works/how-it-works-poster-v1.jpg"),
                   ("contact.jpg", 620_174, "films/how-it-works/how-it-works-contact-v1.jpg"), *([("social.mp4", 21_721_559, last and "films/how-it-works/how-it-works-social-v1.mp4"), ("preview.webp", 1_530_392, "films/how-it-works/how-it-works-highlight-v1.webp")] if film else [])]  # fmt: skip
            extra = {"video": "film.mp4", "seconds": 39.0, **({} if film else {"size": (854, 480)})}
        if film and row["frames_rendered"]:
            mean = round(row["time_s"] / row["frames_rendered"], 3) if row["time_s"] else 0.4
            extra["timings"] = {shot: [count, mean] for shot, count in rendered.items()}
        estimate = row["estimate_s"] and {
            "time_p50": row["estimate_s"],
            "time_p90": None,
            "cost_p50": row["estimate_usd"],
            "cost_p90": row["estimate_p90_usd"],
        }
        p.run(name, kind, shots, row["billed_usd"], row["time_s"], [tuple(f) for f in row["fleet"]], out, rendered=row["frames_rendered"], reused=row["frames_reused"], estimate=estimate, status=row["status"], **extra)  # fmt: skip
        if film and name[-4:] != "2d0a":  # its frames were finished by the next run
            for shot in rendered:
                p.frames(shots[shot], frames[shot], at, thumb=f"how-it-works-{shot}")
            if name[-4:] == "bdd6":
                for shot in ("write", "price", "bill", "loop"):
                    p.frames(shots[shot], frames[shot], at, thumb=f"how-it-works-{shot}")
    for shot in frames:
        p.frames(f"{shot}-{0x99:08x}", 34, epoch("20261224-0129-x"), "480p")
    p.text("runs/20261224-0200-film-1394/film/film.toml", "examples/films/how-it-works/film.toml")
    return p


def social_ad():
    """spend_social_ad.json: the price of each run. Its README: times, frames and seconds per frame of the renders."""
    p = Project(
        "social-ad",
        "SOLZU",
        "A drink that does not exist, in 14 seconds, for three formats: a fast EEVEE version and a path traced one.",
        size=(1080, 1920),
        fps=30,
        samples=96,
    )
    beats = {
        "slam": 45,
        "frost": 45,
        "crack": 45,
        "layers": 90,
        "yuzu": 15,
        "lime": 15,
        "mandarin": 15,
        "pomelo": 15,
        "swirl": 45,
        "family": 90,
    }
    shots = {**beats, **{f"{name}-16x9": count for name, count in beats.items()}}
    facts = {  # README of the example: seconds, frames rendered, fleet, estimate
        "259d": (186, 832, [("t4-small", 14)], (178, 256, 0.280, 0.347), 2), "d080": (None, 620, [("t4-small", 10)], None, 3), "9100": (None, 840, [("t4-small", 14)], None, 4),
        "4f3a": (404, 832, [("t4-small", 9)], None, 5), "59e3": (218, 840, [("rtx-pro-6000", 8)], (204, 253, 1.329, 1.512), 6), "6e0f": (213, 620, [("rtx-pro-6000", 8)], None, 7), "83f2": (327, 840, [("rtx-pro-6000", 8)], None, 8),
    }  # fmt: skip
    for index, (name, row) in enumerate(sorted(load("spend_social_ad.json")["runs"].items())):
        kind, slug = name[14:].split("-")[0], name[-4:]
        if slug in facts:
            time, rendered, fleet, estimate, version = facts[slug]
            cycles, last = "rtx" in fleet[0][0], slug in ("4f3a", "83f2")
            engine, look = ("CYCLES", "cycles") if cycles else ("BLENDER_EEVEE", "eevee")
            keys = {shot: f"{shot}-{version:08x}" for shot in shots}
            pace = {"": 1.39, "-16x9": 1.28} if cycles else {"": 2.03, "-16x9": 1.87}
            out = [("film.mp4", 12_398_894, last and f"films/social-ad/solzu-{look}-9x16-v2.mp4"), ("film-1x1.mp4", 8_672_409, last and f"films/social-ad/solzu-{look}-1x1-v2.mp4"),
                   ("film-16x9.mp4", 10_433_741, last and f"films/social-ad/solzu-{look}-16x9-v2.mp4"), ("poster.jpg", 200_624, "films/social-ad/solzu-cycles-poster-v2.jpg" if cycles else "films/social-ad/solzu-eevee-poster-v2.jpg"),
                   ("contact.jpg", 489_948, f"films/social-ad/solzu-{look}-contact-v2.jpg"), ("preview.webp", 1_832_346, "films/social-ad/solzu-highlight-v2.webp")]  # fmt: skip
            p.run(name, "render", keys, row["usd"], time, fleet, out, "film.mp4", rendered, 840 - rendered, estimate and dict(zip(("time_p50", "time_p90", "cost_p50", "cost_p90"), estimate)),
                  {shot: [count, pace["-16x9" if shot.endswith("16x9") else ""]] for shot, count in shots.items()}, 14.0, engine=engine, command=f"hf blender film render social-ad --engine {look}")  # fmt: skip
            for shot, count in shots.items():
                p.frames(keys[shot], count, epoch(name) + 200, thumb=f"social-ad-{shot}")
            continue
        shot = list(beats)[index % len(beats)]
        shown = [(f"1.0s-{shot}-9x16.jpg", 260_000, f"./sample/shots/social-ad-{shot}.webp")] if kind == "still" else []
        p.run(name, {"still": "still", "estimate": "estimate"}.get(kind, "render"), {shot: f"{shot}-{index + 256:08x}"}, row["usd"], fleet=[("t4-small" if "t4" in name else "rtx-pro-6000", max(1, row["gpu_jobs"]))], rendered=3, out=shown or [("film.mp4", 2_400_000, None)] if kind != "estimate" else [], **({"video": "film.mp4", "seconds": 14.0} if kind == "preview" else {}))  # fmt: skip
        p.frames(
            f"{shot}-{index + 256:08x}",
            442 if kind == "preview" else 3,
            epoch(name),
            "480p" if kind == "preview" else "1080p",
            thumb=f"social-ad-{shot}",
        )
    p.text("runs/20261224-0103-film-83f2/film/film.toml", "examples/films/social-ad/film.toml")
    p.row("assets/label.json", 1, 900, p.last)
    return p


def small(
    name,
    title,
    text,
    media,
    frames,
    usd,
    time,
    estimate,
    total,
    thumbs,
    fps,
    seconds,
    fleet,
    engine="CYCLES",
    at="20261224-0304",
):
    """The renders whose price and time are in the README of the repository."""
    p = Project(name, title, text, engine, fps=fps)
    keys = {shot: f"{shot}-{1:08x}" for shot in frames}
    rest = max(0, total - usd)
    if rest:
        p.run(f"{at[:9]}0251-still-{len(name):04x}", "still", {shot: f"{shot}-{9:08x}" for shot in frames}, round(rest * 0.55, 4), fleet=[("t4-small", 3)], rendered=len(frames),
              out=[(f"{i}.0s-{shot}-16x9.jpg", 230_000, f"./sample/shots/{name}-{shot}.webp") for i, shot in enumerate(frames)])  # fmt: skip
        p.run(
            f"{at[:9]}0259-estimate-t4-small-{len(name) + 16:04x}",
            "estimate",
            keys,
            round(rest * 0.45, 4),
            fleet=[("t4-small", 2)],
            rendered=15,
        )
        for shot in frames:
            p.frames(f"{shot}-{9:08x}", 2, epoch(f"{at[:9]}0251-x"), thumb=f"{name}-{shot}")
    count = sum(frames.values())
    p.run(f"{at}-film-16f3", "render", keys, usd, time, fleet, [("film.mp4", media[1], media[0]), ("poster.jpg", 280_000, media[2]), ("preview.webp", 749_116, media[3])], "film.mp4", count, 0, estimate,
          {shot: [n, round(time * 0.6 * sum(f[1] for f in fleet) / count, 3)] for shot, n in frames.items()} if thumbs else {}, seconds)  # fmt: skip
    for shot, n in frames.items():
        p.frames(keys[shot], n, epoch(f"{at}-x") + time, thumb=f"{name}-{shot}" if thumbs else None)
    return p


def loops():
    """spend_loops.json: the price of each run. Times: README and docs."""
    p = Project(
        "loops",
        "Loops",
        "Five things that never end: light, marbles, silk, flowers and an island.",
        size=(1080, 1080),
        fps=30,
        samples=96,
    )
    films = {"bloom-1a72": ("bloom", 150, 288, 1, 0), "marbles-b64c": ("marbles", 144, 250, 1, 0), "islet-dd3f": ("islet", 180, 171, 1, 0), "marbles-adb3": ("marbles", 144, 179, 2, 1), "bloom-eeb3": ("bloom", 150, 490, 2, 1),
             "daylight-f545": ("daylight", 150, 551, 1, 1), "islet-d3e8": ("islet", 180, 93, 2, 1), "twirl-aac1": ("twirl", 150, 102, 1, 1)}  # fmt: skip
    for index, (name, row) in enumerate(sorted(load("spend_loops.json")["runs"].items())):
        if name[14:] in films:
            shot, count, time, version, last = films[name[14:]]
            key = f"{shot}-{version:08x}"
            size = (1920, 1080) if shot == "daylight" else None
            p.run(name, "render", {shot: key}, row["usd"], time, [("rtx-pro-6000" if shot == "twirl" else "t4-small", row["gpu_jobs"])],
                  [("video.mp4", 3_000_000, last and f"loops/{shot}-1.mp4"), ("poster.jpg", 90_000, f"loops/{shot}-1.jpg"), ("preview.webp", 1_400_000, f"loops/{shot}-1.webp")], "video.mp4", count, 0, None,
                  {shot: [count, round(time * 0.5 * row["gpu_jobs"] / count, 2)]}, count / 30, size=size)  # fmt: skip
            p.frames(key, count, epoch(name) + time)
        elif "-still-" in name or "-estimate-" in name:
            shot = ["bloom", "marbles", "islet"][index % 3]
            p.run(name, "still" if "-still-" in name else "estimate", {shot: f"{shot}-{index + 64:08x}"}, row["usd"], fleet=[("t4-small", 1)], rendered=1,
                  out=[(f"{shot}-0001.jpg", 90_000, f"loops/{shot}-1.jpg")] if "-still-" in name else [])  # fmt: skip
            p.frames(f"{shot}-{index + 64:08x}", 1, epoch(name))
    at = epoch("20261223-2330-x")
    for name, size in (("cloth", 151_000_000), ("bounces", 4_500)):
        p.row(f"bakes/{name}-{1:08x}/bake.json", 1, 900, at)
        p.row(f"bakes/{name}-{1:08x}/out/cache.pc2", 1, size, at)
        p.bakes[f"{name}-{1:08x}"] = {"ok": True, "cost_usd": 0.0715, "time_s": 40}
    return p


def museum_live():
    """A 4K render in progress. Its estimate and its final price are measured (docs/costs.md), its progress is simulated."""
    p = Project(
        "space-museum-4k", "Space museum in 4K", "The same film in 4K, after the yes.", size=(3840, 2160), fps=30
    )
    p.last = epoch("20261224-0330-x")
    p.rows[0][3] = p.last
    p.draft("20261224-0312-draft-d4a7", {"arrival": 120, "hall": 110, "helmet": 105, "orrery": 115}, 0.12, 75, 15.0, "films/space-museum/space-museum-v1.mp4", "./sample/shots/space-museum-poster.webp")  # fmt: skip
    for shot in ("arrival", "hall", "helmet", "orrery"):
        p.media[f"shots/{shot}-{4:08x}/frames/"] = f"./sample/shots/space-museum-{shot}.webp"
    p.clip = MEDIA + "films/space-museum/space-museum-v1.mp4"  # stands for each shot of the run in progress
    p.live = {"slug": "film-4k", "frames": 450, "seconds": 494, "usd": 2.94, "stage_s": 60, "fleet": [["rtx-pro-6000", 8]], "shots": {shot: f"{shot}-{4:08x}" for shot in ("arrival", "hall", "helmet", "orrery")},
              "estimate": {"time_p50": 422, "time_p90": 500, "cost_p50": 2.80, "cost_p90": 3.21}}  # fmt: skip
    return p


def table_lamp():
    """Finished pictures: one scene, three glazes, four sizes, a cut-out and a detail, two pictures made again, and a draft."""
    p = Project(
        "table-lamp", "Table lamp", "A ceramic lamp in three glazes, for a shop, a poster and the feeds.", samples=512
    )
    sizes = {"16:9": (3840, 2160), "square": (2160, 2160), "a3": (3508, 4961), "story": (2160, 3840)}
    glazes, gpu = ("coral", "moss", "ink"), "rtx-pro-6000"

    def rows(glazes, sizes_, after="", folder=""):
        return [(f"lamp-{glaze}-{size.replace(':', 'x')}", size, *sizes[size], f"table-lamp-{folder}{glaze}{'' if folder else '-' + size.replace(':', 'x')}{after}", {"params": {"glaze": glaze}})
                for glaze in glazes for size in sizes_]  # fmt: skip

    small = [
        (name, size, 960, 540, thumb.replace("-before", ""), more)
        for name, size, _, _, thumb, more in rows(glazes, ["16:9"])
    ]
    p.images(
        "20261224-2104-draft-51aa",
        "lamp.py",
        small,
        0.021,
        48,
        (gpu, 1),
        "draft",
        1,
        64,
        "hf blender image lamp.py --vary glaze=coral,moss,ink --draft",
    )
    first = [
        (*row[:4], f"{row[4]}-before" if row[0] in ("lamp-coral-16x9", "lamp-coral-a3") else row[4], row[5])
        for row in rows(glazes, sizes)
    ]
    p.images(
        "20261224-2112-lamp-7c0e",
        "lamp.py",
        first,
        0.36,
        118,
        (gpu, 4),
        version=2,
        command="hf blender image lamp.py --vary glaze=coral,moss,ink --size 16:9,square,a3,story",
    )
    p.images("20261224-2121-lamp-b3d4", "lamp.py", [("lamp-coral-cutout", None, 3000, 3000, "table-lamp-cutout", {"params": {"glaze": "coral"}, "transparent": True}),
             ("lamp-detail-coral", None, 3240, 2160, "table-lamp-detail", {"params": {"glaze": "coral"}, "camera": "Detail"})], 0.064, 61, (gpu, 1), version=3, command="hf blender image lamp.py --transparent")  # fmt: skip
    p.images(
        "20261224-2136-lamp-19fe",
        "lamp.py",
        rows(["coral"], ["16:9", "a3"]),
        0.071,
        64,
        (gpu, 1),
        version=4,
        command="hf blender image lamp.py --vary glaze=coral --size 16:9,a3",
    )
    new = [
        (name, size, 960, 540, thumb, more)
        for name, size, _, _, thumb, more in rows(["butter", "plum", "bone"], ["16:9"], folder="draft-")
    ]
    p.images(
        "20261224-2150-draft-e208",
        "lamp.py",
        new,
        0.02,
        46,
        (gpu, 1),
        "draft",
        5,
        64,
        "hf blender image lamp.py --vary glaze=butter,plum,bone --draft",
    )
    return p


def little_parade():
    """Only assets, and a tune without words."""
    p = Project("little-parade", "Little parade", "A boy, a fox and a train, ready for a scene, and the tune they walk to.")
    make, move, tune = "20261225-0510-boy-41c2", "20261225-0522-boy-7be0", "20261225-0531-march-c203"
    p.run(make, "asset", {}, 0.05, 118, [("rtx-pro-6000", 1)], command="hf blender asset make boy.jpg --takes 3 --project little-parade")
    p.run(move, "motion", {}, 0.04, 164, [("l4x1", 1)], command="hf blender asset animate boy --motion 'kicks a ball and then sings' --project little-parade")
    p.run(tune, "song", {}, 0.02, 71, [("a10g-large", 1)], command="hf blender song --style 'toy march' --takes 2 --project little-parade")
    at = epoch(make)
    motion = MADE["boy.motion"]
    motion = motion | {"scene": [line.replace("hero", "boy") for line in motion["scene"]]}
    p.asset("boy", "boy", {1: ("boy-1", make, 0.0167, at), 2: ("boy", make, 0.0167, at), 3: ("boy-3", make, 0.0167, at)}, 2, motion)
    p.asset("fox", "fox", {1: ("fox", None, 0.0, at + 200)}, warnings=["The object is only 380 pixels large in the photo: its texture is coarse.", "4% of the object in the photo is not in the asset: look at its thin parts."])  # fmt: skip
    p.asset("train", "train", {1: ("train", None, 0.0, at + 260)})
    clear = "no clear beat: check beats.json before you cut on it"
    takes = {n: {"seconds": MADE[f"march.{n}.beats"]["duration"], "bpm": MADE[f"march.{n}.beats"]["bpm"], "asked_bpm": 118, "words": 0, "sung": None, "missing": [], "warnings": [clear] if n == 2 else []} for n in (1, 2)}  # fmt: skip
    p.song("march", takes, 1, "toy march, snare drum, glockenspiel, instrumental", tune, 0.01, epoch(tune), {**MADE["toaster.result"], "seconds": {"gpu": 11}})  # fmt: skip
    return p


def toaster_jingle():
    """Only a song, sung, in two takes: one word of the second is not heard."""
    p = Project("toaster-jingle", "Toaster jingle", "Twenty seconds about breakfast.")
    run, result = "20261225-0540-toaster-9e0d", MADE["toaster.result"]
    p.run(run, "song", {}, 0.04, 141, [("rtx-pro-6000", 1)], command="hf blender song --lyrics toaster.txt --style 'funny kids jingle' --takes 2 --project toaster-jingle")  # fmt: skip
    keep = ("seconds", "bpm", "asked_bpm", "bpm_confidence", "words", "sung", "missing", "score", "warnings")
    takes = {take["take"]: {key: take[key] for key in keep} for take in result["takes"]}
    p.song("toaster", takes, 1, "funny kids jingle, bouncy ukulele, toy piano, hand claps, playful female voice", run, 0.02, epoch(run), result)  # fmt: skip
    p.row("audio/toaster/lyrics.txt", 1, 159, epoch(run))
    return p


SOLZU = {"slam": 0.9, "frost": 2.25, "crack": 3.75, "layers": 6, "yuzu": 7.75, "lime": 8.25, "mandarin": 8.75, "pomelo": 9.25, "swirl": 10.3, "family": 12.8}  # fmt: skip
SHOTS = {
    "paper-plane": ("paper-plane-v1.mp4", {"desk": 5.5, "city": 10.7, "canyon": 16, "clockwork": 21.3, "reef": 26.7, "aurora": 32, "home": 37.3}),
    "how-it-works": ("how-it-works-v1.mp4", {"write": 3.4, "price": 8.4, "fleet": 13.8, "film": 18.8, "bill": 24.6, "change": 30.2, "loop": 35.8}),
    "social-ad": ("solzu-cycles-9x16-v2.mp4", SOLZU),
    "social-ad 16x9": ("solzu-cycles-16x9-v2.mp4", {f"{shot}-16x9": second for shot, second in SOLZU.items()}),
    "space-museum": ("space-museum-v1.mp4", {"arrival": 2.2, "hall": 5.6, "helmet": 9.4, "orrery": 13}),
    "first-film": ("first-film-1.mp4", {"stack": 1.9, "detail": 5, "garden": 8.6}),
}  # fmt: skip


def thumbnails(videos):
    for project, (video, times) in SHOTS.items():
        project = project.split()[0]
        for shot, second in times.items():
            target = HERE / "shots" / f"{project}-{shot}.webp"
            command = [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                str(second),
                "-i",
                str(videos / video),
                "-frames:v",
                "1",
            ]
            subprocess.run(
                [*command, "-vf", "scale='if(gt(iw,ih),560,-2)':'if(gt(iw,ih),-2,560)'", "-quality", "74", str(target)],
                check=True,
            )
        if "16x9" in video:
            continue
        first = next(iter(times.values()))
        poster = HERE / "shots" / f"{project}-poster.webp"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(first), "-i", str(videos / video), "-frames:v", "1", "-vf", "scale=1280:-2", "-quality", "80", str(poster)], check=True)  # fmt: skip


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    if args.shots:
        thumbnails(args.shots)
    museum = small("space-museum", "Space museum", "A museum of space at night. Made by an agent that had read only the README.", ("films/space-museum/space-museum-v1.mp4", 10_851_193, "./sample/shots/space-museum-poster.webp", "films/space-museum/space-museum-v1.webp"),
                   {"arrival": 120, "hall": 110, "helmet": 105, "orrery": 115}, 0.92, 192, {"time_p50": 172, "time_p90": 220, "cost_p50": 0.93, "cost_p90": 1.1}, 1.10, True, 30, 15.0, [("rtx-pro-6000", 6)])  # fmt: skip
    museum.images("20261224-0342-posters-c5d1", "museum.blend", [(f"museum-{camera.lower()}", None, 3840, 2160, f"space-museum-{thumb}", {"camera": camera}) for camera, thumb in (("Hall", "poster"), ("Helmet", "helmet"))],
                  0.052, 57, ("rtx-pro-6000", 1), version=6, command="hf blender image museum.blend --camera Hall,Helmet")  # fmt: skip
    museum.asset("guide", "robot", {1: ("robot", None, 0.0, epoch("20261224-0246-x")), 2: ("robot", None, 0.0, epoch("20261224-0246-x"))})  # fmt: skip
    first = small("first-film", "The film of film init", "What `hf blender film init` gives: a small totem builds itself, then a garden of them.", ("readme/first-film-1.mp4", 8_748_228, "./sample/shots/first-film-poster.webp", "readme/first-film-1.webp"),
                  {"stack": 95, "detail": 92, "garden": 138}, 0.37, 110, None, 0.39, True, 30, 10.2, [("rtx-pro-6000", 4)], at="20261224-0220")  # fmt: skip
    first.draft("20261224-0310-draft-9c1e", {"stack": 95, "detail": 92, "garden": 138}, 0.05, 60, 10.2, "readme/first-film-1.mp4", "./sample/shots/first-film-poster.webp")  # fmt: skip
    moves = small("transitions", "Every transition", "Twelve ways to go from one shot to the next.", ("film/v2/transitions.mp4", 18_871_762, "film/v2/transitions-poster.jpg", "film/v2/transitions-preview.webp"),
                  {"a": 270, "b": 270, "c": 270}, 0.92, 281, None, 0.92, False, 30, 25.5, [("rtx-pro-6000", 4)], at="20261224-0030")  # fmt: skip
    projects = [little_parade(), toaster_jingle(), table_lamp(), paper_plane(), how_it_works(), social_ad(), museum, museum_live(), first, moves, loops()]
    data = [{**p.dump(), "live": getattr(p, "live", None), "clip": getattr(p, "clip", None)} for p in projects]
    (HERE / "data.json").write_text(
        json.dumps({"about": __doc__.split("\n\n")[-1].strip(), "projects": data}, separators=(",", ":"))
    )


if __name__ == "__main__":
    main()
