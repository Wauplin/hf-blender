"""What happens to the frames, in the coordinator job. Write your own: any `module:function` that takes a FinishContext.

The function starts with the run. `context.frame(shot, n)` blocks until that frame exists, so encoding happens while
the GPUs are still rendering. What it writes in `context.out` lands in `runs/<run>/out/`; what it returns (JSON) lands in
`state.json` and `run.json`.

    def my_finish(context):
        for shot in context.shots:
            for path in context.frames(shot):
                ...
        return {"video": "film.mp4"}
"""

import itertools
import json
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CONTACT_IMAGES = 12
DARK = 16  # of 255
PICTURES = (".png", ".jpg", ".jpeg")
MOTION_FPS, MOTION_SHEETS = 6, 20


class RunFailed(Exception):
    """The frame that we wait for will never come."""


class FinishContext:
    """The view of a run given to finish functions. Thread-safe."""

    def __init__(self, coordinator, params: dict, out: Path):
        self._coordinator = coordinator
        self.params = params
        self.out = out  # local folder, copied to runs/<run>/out/ at the end
        self.job: dict = coordinator.job  # the whole job.json
        self.shots: list[str] = [shot["name"] for shot in self.job["shots"]]
        self.run_folder: Path = coordinator.run_folder  # bucket mount: files of the run, `RenderJob.files` included
        self.project_folder: Path = coordinator.project
        self.frames_folder: Path = coordinator.local  # local disk: <shot>/0001.png, each file appears complete

    def info(self, shot: str) -> dict:
        """`frames` [first, last], `width`, `height`, `fps`, `device`... Waits until a worker has loaded the shot."""
        return self._coordinator.wait(lambda: self._coordinator.info.get(shot))

    def frame_numbers(self, shot: str) -> list[int]:
        """The frames this run delivers, in order. Waits until the range is known."""
        return sorted(self._coordinator.wait(lambda: self._coordinator.wanted[shot]))

    def frame(self, shot: str, number: int) -> Path:
        """Local path of a frame. Waits for it, raises RunFailed when it will never come."""
        path = self._coordinator.frame_path(shot, number)
        if number not in self.frame_numbers(shot):
            raise ValueError(f"frame {number} of {shot} is not part of this run: add it to `only`, or request() it")
        self._coordinator.wait(lambda: number in self._coordinator.dispatcher.done[shot])
        return path

    def frames(self, shot: str) -> Iterator[Path]:
        for number in self.frame_numbers(shot):
            yield self.frame(shot, number)

    def wait_for_more(self, seen: int) -> int:
        """Wait until more than `seen` frames are there, whichever they are, and return how many. For finish steps that
        watch `frames_folder` instead of asking for frames one by one."""

        def count() -> int:
            total = sum(map(len, self._coordinator.dispatcher.done.values()))
            return total if total > seen else 0

        return self._coordinator.wait(count)

    def request(self, shot: str, numbers: list[int]) -> None:
        """Ask for more frames. Needs `RenderJob.on_request`, otherwise the workers may be gone."""
        self._coordinator.request(shot, numbers)

    def trial(self, shot: str, numbers: list[int]) -> dict:
        """Probes: render these frames in several Blender processes at once. `{"procs", "seconds"}`, see Worker.trial."""
        return self._coordinator.trial(shot, numbers)

    def timings(self, shot: str) -> dict[int, dict]:
        """`{frame: {"seconds", "first", "first_seconds"?, "vram_mb", "worker"}}` of the frames rendered in this run."""
        return dict(self._coordinator.timings[shot])

    def place(self, shot: str) -> dict:
        """`{"flavor", "device", "load"}`: where a shot was rendered in this run, and how long opening it took."""
        with self._coordinator.changed:
            return dict(self._coordinator.places[shot])

    def log(self, *parts) -> None:
        self._coordinator.log("finish:", *parts)


# ---- the built-in finishes


def none(context: FinishContext) -> dict:
    """Only the frames."""
    for shot in context.shots:
        for _ in context.frames(shot):
            pass
    return {}


def stills(context: FinishContext) -> dict:
    """Each frame as a JPG, small enough to be looked at."""
    images, frames = [], {}
    for shot in context.shots:
        for number in context.frame_numbers(shot):
            frames[f"{shot} frame {number}"] = context.frame(shot, number)
            name = f"{shot}-{number:04d}.jpg"
            save_jpg(context.frame(shot, number), context.out / name, context.params.get("max_size", 1600))
            images.append(name)
    return {"images": images, "warnings": dark(frames)}


def video(context: FinishContext) -> dict:
    """All shots one after the other, see make_video. `audio`: a sound file of the run folder."""

    def frames() -> Iterator[Path]:
        return (path for shot in context.shots for path in context.frames(shot))

    # a draft renders one frame in `step`
    fps = context.params.get("fps") or context.info(context.shots[0])["fps"] / context.params.get("step", 1)
    audio = context.params.get("audio")
    return make_video(frames, context.out, fps, audio and context.run_folder / audio, context.params.get("crf", 16))


def assemble(context: FinishContext) -> dict:
    """Pictures that were rendered elsewhere, in the order of their names: `frames`: their folders, one after the other."""
    folders = [context.run_folder / name for name in context.params["frames"]]
    pictures = [(number, path) for number, folder in enumerate(folders) for path in pictures_of(folder)]
    if not pictures:
        raise RunFailed(f"No PNG or JPG in {context.params['source']}.")
    audio = context.params.get("audio")
    audio = audio and context.run_folder / audio

    def frames() -> Iterator[Path]:
        """Read ahead: a mounted bucket is 15 times slower one file after the other."""
        with ThreadPoolExecutor(16) as pool:
            for start in range(0, len(pictures), 64):
                yield from pool.map(fetch, pictures[start : start + 64])

    def fetch(picture: tuple[int, Path]) -> Path:
        number, path = picture
        local = context.frames_folder / str(number) / path.name
        if not local.exists():
            temporary = local.with_suffix(f".{threading.get_ident()}")
            shutil.copyfile(path, temporary)
            temporary.rename(local)
        return local

    for number in range(len(folders)):
        (context.frames_folder / str(number)).mkdir(parents=True, exist_ok=True)
    return make_video(frames, context.out, context.params["fps"], audio, context.params.get("crf", 16))


def pictures_of(folder: Path) -> list[Path]:
    """In the order of their numbers: frame_2.png comes before frame_10.png."""
    found = (path for path in folder.iterdir() if path.suffix.lower() in PICTURES)
    return sorted(
        found, key=lambda path: [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path.name)]
    )


def make_video(
    frames: Callable[[], Iterator[Path]], out: Path, fps: float, audio: Path | None = None, crf: int = 16
) -> dict:
    """video.mp4, plus poster.jpg, contact.jpg, motion-01.jpg..., preview.gif and a delivery check. `frames` gives the
    pictures in order, as they arrive."""
    target, silent = out / "video.mp4", out / "silent.mp4"
    paths: list[Path] = []

    def images() -> Iterator[bytes]:
        for path in frames():
            paths.append(path)
            yield path.read_bytes()

    small = threading.Thread(target=preview, args=(frames(), out / "preview.gif", fps), daemon=True)
    small.start()  # with the encoding: it only needs the beginning
    encode(images(), silent if audio else target, fps, crf=crf)
    if audio:
        add_sound(silent, audio, target, len(paths) / fps)
        silent.unlink()
    count = min(CONTACT_IMAGES, len(paths))
    picks = [paths[i * (len(paths) - 1) // max(1, count - 1)] for i in range(count)]
    jobs = [
        threading.Thread(target=save_jpg, args=(paths[len(paths) * 2 // 5], out / "poster.jpg", 1920)),
        threading.Thread(target=contact_sheet, args=(list(dict.fromkeys(picks)), out / "contact.jpg")),
        threading.Thread(target=motion_sheets, args=(target, out)),
    ]
    for job in jobs:
        job.start()
    delivery = check_delivery(target, len(paths), fps)
    for job in [*jobs, small]:
        job.join()
    return {
        "video": target.name,
        "audio": bool(audio),
        "poster": "poster.jpg",
        "contact": "contact.jpg",
        "motion": [path.name for path in sorted(out.glob("motion-*.jpg"))],
        "preview": "preview.gif",
        "check": delivery,
        "warnings": dark(
            {f"{path.parent.name} frame {path.stem.lstrip('0') or 0}": path for path in dict.fromkeys(picks)}
        ),
    }


# ---- building blocks


def dark(frames: dict[str, Path]) -> list[str]:
    """A warning for the pictures that are nearly black: at most 1% of their pixels can be made out."""
    from PIL import Image

    names = []
    for name, path in frames.items():
        try:
            with Image.open(path) as image:
                counts = image.convert("RGB").convert("L").resize((160, 90)).histogram()
        except OSError:  # EXR
            continue
        if sum(counts[DARK:]) < 0.01 * sum(counts):
            names.append(name)
    if not names:
        return []
    more = f" and {len(names) - 5} more" if len(names) > 5 else ""
    return [f"nearly black: {', '.join(names[:5])}{more}. Look at the lights, and at what stands before the camera"]


def encode(images: Iterator[bytes], target: Path, fps: float, crf: int = 16) -> None:
    """Pipe images (PNG or JPG) into an H.264 mp4 that plays everywhere, with correct colors (BT.709)."""
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps), "-i", "-"]
    command += ["-vf", "crop=trunc(iw/2)*2:trunc(ih/2)*2,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"]
    command += [
        "-threads",
        os.environ.get("CPU_CORES", "0"),
        "-c:v",
        "libx264",
        "-crf",
        str(crf),
        "-preset",
        "medium",
        "-movflags",
        "+faststart",
    ]
    command += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(target)]
    pipe_images(images, command)


def pipe_images(images: Iterator[bytes], command: list[str]) -> None:
    """Run ffmpeg with images on its standard input."""
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for image in images:
            process.stdin.write(image)
        process.stdin.close()
    except BrokenPipeError:
        pass
    except BaseException:
        process.kill()
        raise
    errors = process.stderr.read().decode(errors="replace")
    if process.wait():
        raise RuntimeError(f"ffmpeg failed: {errors[-1500:]}")


def save_jpg(source: Path, target: Path, max_size: int) -> None:
    from PIL import Image

    with Image.open(source) as image:
        image = image.convert("RGB")
        image.thumbnail((max_size, max_size))
        image.save(target, quality=88)


def contact_sheet(sources: list[Path], target: Path, columns: int = 4, width: int = 480) -> None:
    """A grid of images, to judge a whole video at a glance."""
    from PIL import Image

    images = []
    for source in sources:
        with Image.open(source) as image:
            images.append(image.convert("RGB").resize((width, round(width * image.height / image.width))))
    columns = min(columns, len(images))
    height = max(image.height for image in images)
    rows = -(-len(images) // columns)
    sheet = Image.new("RGB", (columns * width, rows * height))
    for index, image in enumerate(images):
        sheet.paste(image, (index % columns * width, index // columns * height))
    sheet.save(target, quality=85)


def add_sound(video: Path, audio: Path, target: Path, seconds: float) -> None:
    """The video with its sound: cut at the end of the pictures, or followed by silence."""
    command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a:0"]
    command += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-af", "apad", "-t", f"{seconds:.4f}"]
    run_ffmpeg([*command, "-movflags", "+faststart", str(target)])


def motion_sheets(video: Path, out: Path) -> None:
    """motion-01.jpg, motion-02.jpg...: consecutive pictures of the video, to judge its movements without playing it.
    Six per second, read from left to right; a sheet of 8 x 8 holds 10.7 seconds."""
    look = f"fps={MOTION_FPS},scale=w=240:h=240:force_original_aspect_ratio=decrease,tile=8x8:padding=4"
    limit = ["-frames:v", str(MOTION_SHEETS)]
    run_ffmpeg(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(video),
            "-an",
            "-vf",
            look,
            *limit,
            "-q:v",
            "4",
            str(out / "motion-%02d.jpg"),
        ]
    )


def run_ffmpeg(command: list[str]) -> None:
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(f"ffmpeg failed: {done.stderr[-1500:]}")


def preview(frames: Iterator[Path], target: Path, fps: float, seconds: float = 6) -> None:
    """A small GIF of the beginning, at about 10 images per second."""
    step = max(1, round(fps / 10))
    images = (path.read_bytes() for path in itertools.islice(frames, 0, round(seconds * fps), step))
    look = "scale=360:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer"
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(fps / step), "-i", "-"]
    pipe_images(images, [*command, "-vf", look, str(target)])


def check_delivery(video: Path, expected_frames: int, fps: float) -> dict:
    """Verify the encoded file rather than trust it: frame count, rate, duration, black and repeated frames."""
    import numpy

    probe = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "json", "-show_entries"]
    probe += ["stream=width,height,r_frame_rate:format=duration,size", str(video)]
    found = json.loads(subprocess.check_output(probe))
    stream, container = found["streams"][0], found["format"]
    small = ["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf", "scale=96:54,format=gray"]
    raw = subprocess.check_output([*small, "-f", "rawvideo", "-"])
    images = numpy.frombuffer(raw, numpy.uint8).reshape(-1, 54, 96).astype(numpy.int16)
    numerator, denominator = map(int, stream["r_frame_rate"].split("/"))
    black = [i + 1 for i, image in enumerate(images) if image.max() < 20]
    repeated = [i + 2 for i in range(len(images) - 1) if abs(images[i + 1] - images[i]).max() == 0]
    result = {
        "frames": len(images),
        "expected_frames": expected_frames,
        "fps": round(numerator / denominator, 3),
        "duration": round(float(container["duration"]), 3),
        "size_mb": round(int(container["size"]) / 1e6, 2),
        "width": stream["width"],
        "height": stream["height"],
        "black_frames": black,
        "repeated_frames": repeated,
    }
    problems = []
    if len(images) != expected_frames:
        problems.append(f"{len(images)} frames instead of {expected_frames}")
    if abs(result["fps"] - fps) > 0.01:
        problems.append(f"{result['fps']} fps instead of {fps}")
    if abs(result["duration"] - expected_frames / fps) > 1.5 / fps:
        problems.append(f"{result['duration']}s instead of {expected_frames / fps:.2f}s")
    if black:
        problems.append(f"{len(black)} black frames (positions {ranges(black)})")
    if repeated:
        problems.append(f"{len(repeated)} frames identical to the previous one (positions {ranges(repeated)})")
    return {"ok": not problems, "problems": problems, **result}


def ranges(numbers: list[int], limit: int = 5) -> str:
    """[1, 2, 3, 7] -> "1-3, 7"."""
    groups: list[list[int]] = []
    for number in numbers:
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    text = ", ".join(f"{g[0]}-{g[-1]}" if len(g) > 1 else str(g[0]) for g in groups[:limit])
    return text + (", ..." if len(groups) > limit else "")
