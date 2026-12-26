"""Delivery files. Each preset is an H.264 variant that plays everywhere, listed by what it is for."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    summary: str
    crf: int
    speed: str  # x264 preset
    max_short_side: int | None  # downscales larger pictures; None keeps the size of the film
    audio: str  # AAC bitrate


PRESETS: dict[str, Preset] = {
    "youtube": Preset("Master for upload: high bitrate, full size.", 18, "medium", None, "320k"),
    "social": Preset("For feeds which recompress: at most 1080p.", 20, "medium", 1080, "192k"),
    "web": Preset("For a web page: small file, at most 1080p.", 24, "medium", 1080, "128k"),
    "preview": Preset("To check quickly: 480p.", 27, "veryfast", 480, "96k"),
}
