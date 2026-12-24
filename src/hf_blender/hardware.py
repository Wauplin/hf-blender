"""GPU flavors: live prices from the Hub, relative speeds and overheads from `data/hardware.json`."""

import json
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files

from .spec import UserError

LOW_SUPPLY = 0.4  # share of the usual supply that we expect when the Hub says that availability is low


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
    speed: dict  # {"cycles": 1.0, "eevee": 1.0}, relative to the reference flavor, for a typical scene
    source: str  # "measured" or "placeholder"
    spread: float  # relative uncertainty of the speed
    supply: float = 8  # how many jobs usually start at once, on idle machines; the others wait for minutes
    split: dict = field(default_factory=dict)  # overhead, gpu and cpu of hardware.json, see planner.scaled_seconds
    supply_spread: float = 1.0  # its uncertainty: sigma of a lognormal law
    cpus: float = 0  # vCPU of the machine, 0 when unknown
    ram_gb: float = 0

    cores: float = 3.5  # like Coordinator.cores, for the finish step of a run with a single job

    @property
    def entry(self) -> dict:
        return {"speed": self.speed, **self.split}


@dataclass(frozen=True)
class Coordinator:
    """A CPU machine that can run the coordinator, hence the finish step."""

    name: str
    price: float  # dollars per minute
    cores: float


def coordinators(api) -> list[Coordinator]:
    """The default one first."""
    prices = {hardware.name: hardware.unit_cost_usd for hardware in api.list_jobs_hardware()}
    known = data()["coordinators"]
    return [Coordinator(name, prices[name], entry["cores"]) for name, entry in known.items() if name in prices]


def _number(text: str | None) -> float:
    """`23 vCPU` -> 23."""
    return float(text.split()[0]) if text else 0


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
            supply=entry["supply"] * (LOW_SUPPLY if hardware.availability == "low" else 1),
            supply_spread=entry["supply_spread"],
            cpus=_number(hardware.cpu),
            ram_gb=_number(hardware.ram),
            cores=0.87 * (_number(hardware.cpu) or 4),
            split={key: entry[key] for key in ("overhead", "gpu", "cpu") if key in entry},
        )
    return found


def check_flavors(names: list[str], prices: dict[str, float]) -> None:
    for name in names:
        if name not in prices:
            raise UserError(f"Unknown flavor {name!r}. See: hf blender hardware")
