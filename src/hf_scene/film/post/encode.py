"""ffmpeg: chunks of H.264, joining them, sound, animated previews."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from ..encode_presets import PRESETS
from ..formats import Format

# sRGB pictures to standard HD video. Said explicitly: ffmpeg would pick the older BT.601 matrix and shift the colours.
TO_VIDEO = "scale={size}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p"
TAGS = "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv".split()


def run(command: list, **options) -> None:
    result = subprocess.run([str(c) for c in command], capture_output=True, text=True, **options)
    if result.returncode:
        raise RuntimeError(f"ffmpeg failed:\n{result.stderr[-1500:]}")


def output_size(fmt: Format, preset: str) -> tuple[int, int]:
    limit, short = PRESETS[preset].max_short_side, min(fmt.width, fmt.height)
    if not limit or short <= limit:
        return fmt.width, fmt.height
    return tuple(round(side * limit / short / 2) * 2 for side in (fmt.width, fmt.height))


class ChunkWriter:
    """Encodes one chunk of the film in every wanted preset with a single ffmpeg, fed with raw pictures."""

    def __init__(self, fmt: Format, fps: int, outputs: dict[str, Path], threads: int = 1):
        command = f"ffmpeg -y -v error -f rawvideo -pix_fmt bgr24 -s {fmt.width}x{fmt.height} -r {fps} -i -".split()
        for name, path in outputs.items():
            preset = PRESETS[name]
            size = ":".join(map(str, output_size(fmt, name)))
            command += ["-map", "0:v", "-vf", TO_VIDEO.format(size=size), "-c:v", "libx264", "-profile:v", "high"]
            command += ["-preset", preset.speed, "-crf", str(preset.crf), "-g", str(fps), "-bf", "2"]
            command += ["-x264-params", "open-gop=0", "-threads", str(threads), *TAGS]
            command += ["-video_track_timescale", str(fps * 512), str(path)]
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    def write(self, picture: np.ndarray) -> None:
        try:
            self.process.stdin.write(memoryview(np.ascontiguousarray(picture)).cast("B"))
        except BrokenPipeError:
            raise RuntimeError(f"ffmpeg stopped: {self.process.stderr.read().decode()[-1500:]}") from None

    def close(self) -> None:
        self.process.stdin.close()
        errors = self.process.stderr.read().decode()
        if self.process.wait():
            raise RuntimeError(f"ffmpeg failed: {errors[-1500:]}")


def join(chunks: list[Path], out: Path, seconds: float, audio: Path | None, bitrate: str) -> None:
    """Puts the chunks end to end without encoding again, and adds the sound cut to the length of the film."""
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{chunk.resolve()}'\n" for chunk in chunks))
    command = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing]
    if audio:
        command += ["-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", bitrate, "-ar", "48000"]
        command += ["-af", f"apad,atrim=0:{seconds:.6f}"]
    run([*command, "-c:v", "copy", "-movflags", "+faststart", out])
    listing.unlink()


def highlights(cuts: list[float], seconds: float, limit: float = 6.0) -> list[tuple[float, float]]:
    """Time ranges of a short loop: the whole film when it is short, else the middle of (at most 6) of its shots."""
    if seconds <= limit:
        return [(0.0, seconds)]
    edges = [0.0, *cuts, seconds]
    shots = [(a, b) for a, b in zip(edges, edges[1:]) if b - a > 0.6] or [(0.0, seconds)]
    if len(shots) > 6:
        shots = [shots[round(i * (len(shots) - 1) / 5)] for i in range(6)]
    part = limit / len(shots)
    ranges = []
    for a, b in shots:
        half = min(part, b - a) / 2
        ranges.append(((a + b) / 2 - half, (a + b) / 2 + half))
    return ranges


def loop(video: Path, out: Path, ranges: list[tuple[float, float]], width: int = 560, fps: int = 12) -> None:
    """A small animated GIF or WebP for a README, which plays without a player."""
    keep = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges)
    base = f"select='{keep}',setpts=N/FRAME_RATE/TB,fps={fps},scale={width}:-2:flags=lanczos"
    if out.suffix == ".webp":
        codec = ["-c:v", "libwebp", "-quality", "62", "-compression_level", "5", "-loop", "0"]
        run(["ffmpeg", "-y", "-v", "error", "-i", video, "-an", "-vf", base, *codec, out])
    else:
        palette = (
            "split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4"
        )
        run(["ffmpeg", "-y", "-v", "error", "-i", video, "-an", "-vf", f"{base},{palette}", "-loop", "0", out])
