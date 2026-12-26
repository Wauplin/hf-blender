"""Colour grade on display-referred pictures (after Blender's view transform)."""

from __future__ import annotations

import cv2
import numpy as np

STRIP = 48  # rows


def _curve(exposure: float, contrast: float, gain: float) -> np.ndarray:
    """One channel as a 256-entry table: exposure in linear light, contrast around middle grey with soft ends."""
    x = np.linspace(0, 1, 256)
    linear = x**2.2 * 2.0**exposure * gain
    if exposure > 0 or gain > 1:  # roll the highlights off instead of clipping them
        knee = 0.6
        linear = np.where(linear > knee, knee + (1 - knee) * np.tanh((linear - knee) / (1 - knee)), linear)
    y = np.clip(linear, 0, 1) ** (1 / 2.2)
    if contrast != 1:
        pivot = 0.435
        below, above = y < pivot, y >= pivot
        curved = np.empty_like(y)
        curved[below] = pivot * (y[below] / pivot) ** contrast
        curved[above] = 1 - (1 - pivot) * ((1 - y[above]) / (1 - pivot)) ** contrast
        y = curved
    return y


class Grade:
    """Applies the settings of [grade]; prepares everything that does not change from frame to frame."""

    def __init__(self, settings: dict[str, float], width: int, height: int, seed: int = 0):
        self.width, self.height = width, height
        get = settings.get
        warm = get("temperature", 0.0)
        gains = (1 - 0.28 * warm, 1.0, 1 + 0.28 * warm)  # B, G, R
        tone = [_curve(get("exposure", 0.0), get("contrast", 1.0), g) for g in gains]
        self.table = np.stack(tone, axis=-1).reshape(256, 1, 3).astype(np.float32) * 255
        self.toned = any(get(k, d) != d for k, d in (("exposure", 0.0), ("contrast", 1.0), ("temperature", 0.0)))
        self.saturation = get("saturation", 1.0)
        self.vignette = _vignette(width, height, get("vignette", 0.0)) if get("vignette", 0.0) else None
        self.bloom = get("bloom", 0.0)
        self.grain = get("grain", 0.0) * 15.0
        self.seed = seed
        self.noise = _noise(width, height, seed) if self.grain else None

    @property
    def neutral(self) -> bool:
        return not (self.toned or self.saturation != 1 or self.vignette is not None or self.bloom or self.grain)

    def apply(self, picture: np.ndarray, frame: int) -> np.ndarray:
        """Works on strips that fit in the cache of a core: on whole 4K pictures, cores wait for the memory instead."""
        if self.neutral:
            return picture
        glow = self._glow(picture) if self.bloom else None
        grain = self._grain_at(picture, frame) if self.grain else None
        out = np.empty_like(picture)
        for top in range(0, len(picture), STRIP):
            rows = slice(top, min(top + STRIP, len(picture)))
            out[rows] = self._strip(picture[rows], rows, glow, None if grain is None else grain[rows])
        return out

    def _strip(self, picture, rows, glow, grain):
        if self.toned:
            image = cv2.LUT(picture, self.table)
        else:
            image = picture.astype(np.float32)
        if self.saturation != 1:
            luma = np.float32([0.0722, 0.7152, 0.2126])
            image = cv2.transform(image, np.eye(3, dtype=np.float32) * self.saturation + (1 - self.saturation) * luma)
        if glow is not None:
            image = cv2.add(image, self._enlarge(glow, rows), dst=image)
        if self.vignette is not None:
            image = cv2.multiply(image, self.vignette[rows], dst=image)
        if grain is not None:  # it fades in the deepest blacks and the brightest whites
            grain = cv2.multiply(grain, cv2.LUT(picture[:, :, 1], _GRAIN_BY_LEVEL), scale=self.grain)
            image = cv2.add(image, cv2.merge([grain, grain, grain]), dst=image)
        return cv2.convertScaleAbs(cv2.max(image, 0.0, dst=image))

    def _glow(self, picture):
        """The light that spreads around bright areas, 240 pixels wide."""
        scale = 240 / max(picture.shape)
        small = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA).astype(np.float32)
        bright = np.clip(small.max(axis=2, keepdims=True) - 150, 0, None) / 105
        small *= bright
        return (cv2.GaussianBlur(small, (0, 0), 3) * 0.5 + cv2.GaussianBlur(small, (0, 0), 11) * 0.7) * self.bloom

    def _enlarge(self, glow, rows):
        """The given rows of the glow at full size."""
        sx, sy = glow.shape[1] / self.width, glow.shape[0] / self.height
        back = np.float32([[sx, 0, sx / 2 - 0.5], [0, sy, (rows.start + 0.5) * sy - 0.5]])
        size = (self.width, rows.stop - rows.start)
        return cv2.warpAffine(glow, back, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)

    def _grain_at(self, picture, frame):
        """Moves one large noise plate at random."""
        rng = np.random.default_rng((self.seed, frame))
        height, width = picture.shape[:2]
        top = int(rng.integers(0, self.noise.shape[0] - height + 1))
        left = int(rng.integers(0, self.noise.shape[1] - width + 1))
        return self.noise[top : top + height, left : left + width]


_LEVEL = np.linspace(0, 1, 256)
_GRAIN_BY_LEVEL = (0.25 + 0.75 * np.sin(np.pi * np.clip(_LEVEL, 0, 1)) ** 0.8).astype(np.float32)


def _vignette(width: int, height: int, amount: float) -> np.ndarray:
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    x, y = (x / width - 0.5) * 2, (y / height - 0.5) * 2
    distance = np.clip((np.hypot(x, y) - 0.45) / 0.97, 0, 1)
    shade = 1 - amount * 0.75 * distance * distance * (3 - 2 * distance)
    return cv2.merge([shade.astype(np.float32)] * 3)


def _noise(width: int, height: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal((height * 5 // 4, width * 5 // 4), dtype=np.float32)
    size = min(width, height) / 1080
    if size > 0.6:  # grain has a size of its own, about 1.5 px at 1080p
        noise = cv2.GaussianBlur(noise, (0, 0), 0.55 * size)
        noise /= noise.std()
    return noise
