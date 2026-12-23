"""GPU flavors: live prices from the Hub, relative speeds and overheads from `data/hardware.json`."""

import json
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from .spec import UserError


@cache
def data() -> dict:
    return json.loads(files("hf_blender").joinpath("data/hardware.json").read_text())


@dataclass(frozen=True)
class Flavor:
    name: str
    price: float  # dollars per minute
    gpu: str
    vram_gb: float
    availability: str
    speed: dict  # {"cycles": 1.0, "eevee": 1.0}, relative to the reference flavor
    source: str  # "measured" or "placeholder"
    spread: float  # relative uncertainty of the speed
    queue: dict | None = None  # {"p50", "p90"} seconds to get one, when measured for this flavor


def flavors(api) -> dict[str, Flavor]:
    """The flavors that the planner may choose, cheapest first."""
    known = data()["flavors"]
    found = {}
    for hardware in sorted(api.list_jobs_hardware(), key=lambda h: h.unit_cost_usd):
        if hardware.name not in known:
            continue
        entry, gpu = known[hardware.name], hardware.accelerator
        found[hardware.name] = Flavor(
            name=hardware.name,
            price=hardware.unit_cost_usd,
            gpu=gpu.model if gpu else "",
            vram_gb=float(gpu.vram.split()[0]) if gpu else 0,
            availability=hardware.availability or "unknown",
            speed=entry["speed"],
            source=entry["source"],
            spread=entry["spread"],
            queue=entry.get("queue"),
        )
    return found


def check_flavors(names: list[str], prices: dict[str, float]) -> None:
    for name in names:
        if name not in prices:
            raise UserError(f"Unknown flavor {name!r}. See: hf blender hardware")
