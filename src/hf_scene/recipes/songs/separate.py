"""The voice of a song without its music: Mel-Band RoFormer, the weights of KimberleyJSN. Only what is needed to run it."""

import numpy as np
import torch
import torch.nn.functional as F
import torchaudio.functional as AF
from torch import nn

MODEL = {"id": "KimberleyJSN/melbandroformer", "revision": "ac9b0614ab3cd7f77219e18ba494dfd93956c348"}
FILE = "MelBandRoformer.ckpt"
RATE, WINDOW, HOP = 44100, 2048, 441
CHUNK = 352800  # 8 seconds, with half of it shared with the next one
BINS, BANDS = WINDOW // 2 + 1, 60
net = None


def mel_bands() -> list[np.ndarray]:
    """The frequency bins of each band: the triangles of a Slaney mel scale, which overlap."""

    def to_mel(hz):
        return np.where(hz >= 1000, 15 + np.log(np.maximum(hz, 1e-9) / 1000) * 27 / np.log(6.4), hz * 3 / 200)

    def to_hz(mel):
        return np.where(mel >= 15, 1000 * np.exp(np.log(6.4) / 27 * (mel - 15)), mel * 200 / 3)

    hz = np.fft.rfftfreq(WINDOW, 1 / RATE)
    edges = to_hz(np.linspace(0, to_mel(np.array(RATE / 2)), BANDS + 2))
    inside = (hz > edges[:-2, None]) & (hz < edges[2:, None])
    inside[0, 0] = inside[-1, -1] = True
    return [np.flatnonzero(band) for band in inside]


class Norm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.scale, self.gamma = dim**0.5, nn.Parameter(torch.ones(dim))

    def forward(self, x):
        return F.normalize(x, dim=-1) * self.scale * self.gamma


class Rotary(nn.Module):
    def __init__(self, half):
        super().__init__()
        self.freqs = nn.Parameter(torch.zeros(half))

    def forward(self, x):
        angle = torch.arange(x.shape[-2], device=x.device, dtype=torch.float32)[:, None] * self.freqs.float()[None]
        cos, sin = angle.cos().to(x.dtype), angle.sin().to(x.dtype)
        a, b = x[..., 0::2], x[..., 1::2]
        return torch.stack((a * cos - b * sin, a * sin + b * cos), -1).flatten(-2)


class Attention(nn.Module):
    def __init__(self, dim, heads, inner):
        super().__init__()
        self.heads = heads
        self.rotary_embed = Rotary(inner // heads // 2)
        self.norm, self.to_qkv = Norm(dim), nn.Linear(dim, inner * 3, bias=False)
        self.to_gates, self.to_out = nn.Linear(dim, heads), nn.Sequential(nn.Linear(inner, dim, bias=False))

    def forward(self, x):
        x = self.norm(x)
        batch, length, _ = x.shape
        q, k, v = self.to_qkv(x).view(batch, length, 3, self.heads, -1).permute(2, 0, 3, 1, 4)
        y = F.scaled_dot_product_attention(self.rotary_embed(q), self.rotary_embed(k), v)
        y = y * self.to_gates(x).permute(0, 2, 1)[..., None].sigmoid()
        return self.to_out(y.transpose(1, 2).reshape(batch, length, -1))


class Feed(nn.Module):
    def __init__(self, dim, inner):
        super().__init__()
        self.net = nn.Sequential(Norm(dim), nn.Linear(dim, inner), nn.GELU(), nn.Identity(), nn.Linear(inner, dim))

    def forward(self, x):
        return self.net(x)


class Block(nn.Module):
    def __init__(self, dim, heads, inner, feed):
        super().__init__()
        self.layers = nn.ModuleList([nn.ModuleList([Attention(dim, heads, inner), Feed(dim, feed)])])
        self.norm = Norm(dim)

    def forward(self, x):
        attention, feed = self.layers[0]
        x = attention(x) + x
        return self.norm(feed(x) + x)


class Split(nn.Module):
    """The spectrum to one vector per band."""

    def __init__(self, sizes, dim):
        super().__init__()
        self.sizes = sizes
        self.to_features = nn.ModuleList(nn.Sequential(Norm(size), nn.Linear(size, dim)) for size in sizes)

    def forward(self, x):
        return torch.stack([band(part) for band, part in zip(self.to_features, x.split(self.sizes, -1))], -2)


class Masks(nn.Module):
    """One vector per band back to what each bin is multiplied by."""

    def __init__(self, sizes, dim, hidden):
        super().__init__()

        def layers(size):
            dims, net = (dim, *hidden, size * 2), []
            for a, b in zip(dims, dims[1:]):
                net += [nn.Linear(a, b), nn.Tanh()]
            return nn.Sequential(nn.Sequential(*net[:-1]), nn.GLU(-1))

        self.to_freqs = nn.ModuleList(layers(size) for size in sizes)

    def forward(self, x):
        return torch.cat([band(part) for band, part in zip(self.to_freqs, x.unbind(-2))], -1)


class Roformer(nn.Module):
    """Its names are those of the weights, its sizes are read from them."""

    def __init__(self, state: dict):
        super().__init__()
        bands = mel_bands()
        sizes = [4 * len(band) for band in bands]  # two channels, real and imaginary
        depth = 1 + max(int(name.split(".")[1]) for name in state if name.startswith("layers."))
        first = "layers.0.0.layers.0."
        inner, dim = state[first + "0.to_out.0.weight"].T.shape
        heads, feed = state[first + "0.to_gates.weight"].shape[0], state[first + "1.net.1.weight"].shape[0]
        deep = sorted(k for k in state if k.startswith("mask_estimators.0.to_freqs.0.0.") and k.endswith("weight"))
        hidden = [state[name].shape[0] for name in deep[:-1]]
        self.layers = nn.ModuleList(
            nn.ModuleList([Block(dim, heads, inner, feed), Block(dim, heads, inner, feed)]) for _ in range(depth)
        )
        self.band_split = Split(sizes, dim)
        self.mask_estimators = nn.ModuleList([Masks(sizes, dim, hidden)])
        index = np.concatenate(bands)
        both = torch.from_numpy((index[:, None] * 2 + np.arange(2)).reshape(-1))
        count = torch.from_numpy(np.repeat(np.bincount(index, minlength=BINS), 2)).float()[:, None]
        self.register_buffer("index", both, persistent=False)
        self.register_buffer("count", count, persistent=False)
        self.register_buffer("window", torch.hann_window(WINDOW), persistent=False)

    def forward(self, audio):
        """(batch, 2, samples at 44.1 kHz) -> the voice, same shape."""
        batch, _, samples = audio.shape
        with torch.autocast("cuda", enabled=False):
            flat = audio.reshape(batch * 2, samples)
            spec = torch.stft(flat, WINDOW, HOP, window=self.window, return_complex=True)
            frames = spec.shape[-1]
            spec = spec.view(batch, 2, BINS, frames).transpose(1, 2).reshape(batch, 2 * BINS, frames)
            x = torch.view_as_real(spec[:, self.index]).permute(0, 2, 1, 3).flatten(2)
        x = self.band_split(x)
        for along_time, along_bands in self.layers:
            b, t, f, d = x.shape
            x = along_time(x.transpose(1, 2).reshape(b * f, t, d)).view(b, f, t, d).transpose(1, 2)
            x = along_bands(x.reshape(b * t, f, d)).view(b, t, f, d)
        mask = self.mask_estimators[0](x)
        with torch.autocast("cuda", enabled=False):
            mask = torch.view_as_complex(mask.float().unflatten(-1, (-1, 2)).contiguous()).transpose(1, 2)
            full = torch.zeros_like(spec).index_add_(1, self.index, mask) / self.count
            voice = (spec * full).view(batch, BINS, 2, frames).transpose(1, 2).reshape(batch * 2, BINS, frames)
            return torch.istft(voice, WINDOW, HOP, window=self.window, length=samples).view(batch, 2, samples)


def load(folder: str) -> None:
    global net
    state = torch.load(f"{folder}/{FILE}", map_location="cpu", weights_only=True)
    model = Roformer(state)
    missing, extra = model.load_state_dict(state, strict=False)
    if missing or extra:
        raise ValueError(f"these weights are not the ones expected: missing {missing[:4]}, unknown {extra[:4]}")
    net = model.eval().to("cuda")


def voice(song: np.ndarray, rate: int) -> torch.Tensor:
    """(samples, 2) -> the voice alone, mono, 16 kHz, on the GPU."""
    x = AF.resample(torch.from_numpy(song.T).float().to("cuda"), rate, RATE, lowpass_filter_width=64)
    samples, step = x.shape[1], CHUNK // 2
    x = F.pad(x, (step, step + CHUNK))
    fade = torch.hann_window(CHUNK, periodic=False, device="cuda").clamp(min=1e-3)
    total, weight = torch.zeros_like(x), torch.zeros(x.shape[1], device="cuda")
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
        for start in range(0, samples + step, step):
            total[:, start : start + CHUNK] += net(x[None, :, start : start + CHUNK])[0].float() * fade
            weight[start : start + CHUNK] += fade
        alone = (total / weight.clamp(min=1e-3))[:, step : step + samples]
        return AF.resample(alone.mean(0), RATE, 16000, lowpass_filter_width=32)
