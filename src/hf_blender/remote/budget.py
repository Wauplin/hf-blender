"""What a run costs while it runs, and when it has to stop so that its bill stays under `--max-usd`.

A job is billed for each clock minute that it touches (billing.py). So nothing is saved by stopping in the middle of a
minute, and a run stops shortly before the minute that would cross the cap. The Jobs API has the final word on the cost.
"""

import math

from ..billing import billed_minutes

STOP_SECONDS = 15  # before the next clock minute: workers hear it within 5 s, then their jobs have to end
JOB_START_SECONDS = 1  # between the billed start of a job and its first words


class Budget:
    def __init__(self, options: dict, lead_job: str, started: float):
        """`started`: when the job of the coordinator said its first words."""
        self.prices, self.cap = options["prices"], options["max_usd"]
        self.fleet = {flavor: count for flavor, count in options.get("fleet", [])}
        self.finish_minutes = options.get("finish_minutes", 0)
        self.lead_job, self.lead_flavor, self.started = lead_job, options["coordinator_flavor"], started

    def price(self, flavor: str) -> float:
        return self.prices.get(flavor, 0.0)

    def _jobs(self, workers: list[dict]) -> dict[str, tuple[str, float, float | None]]:
        """{job: (flavor, start, end)}. Several workers may share a job: it ends with the last one. End None: it runs."""
        jobs = {}
        for worker in workers:
            name, ended = worker["job"], worker.get("ended")
            if name == self.lead_job:
                continue
            _, start, end = jobs.get(name, (None, worker["joined"], 0.0))
            end = None if ended is None or end is None else max(end, ended)
            jobs[name] = (worker["flavor"], min(start, worker["joined"]), end)
        return {**jobs, self.lead_job: (self.lead_flavor, self.started, None)}

    def spend(self, workers: list[dict], now: float) -> float:
        """Dollars so far, the current minute included. `workers`: job, flavor, joined, and ended once it did."""
        return sum(
            self.price(flavor) * billed_minutes(start - JOB_START_SECONDS, now if end is None else end)
            for flavor, start, end in self._jobs(workers).values()
        )

    def must_stop(self, workers: list[dict], now: float, frames_left: int, coming: bool) -> bool:
        """Whether going on through the next clock minute could cross the cap. That counts a minute of each GPU that may
        still arrive (`coming`), stopped run or not, and while frames are missing, the finish step after them."""
        if self.cap is None:
            return False
        jobs, spent = self._jobs(workers).values(), self.spend(workers, now)
        if 60 - now % 60 > STOP_SECONDS:
            return spent > self.cap
        total = spent + sum(self.price(flavor) for flavor, _, end in jobs if end is None)
        if coming:
            arrived = [flavor for flavor, _, _ in jobs]
            for flavor, count in self.fleet.items():
                total += self.price(flavor) * max(0, count - arrived.count(flavor))
        if frames_left:
            total += self.price(self.lead_flavor) * self.finish_minutes
        return total > self.cap + 1e-9


def least_cost(fleet: list[tuple[str, int]], prices: dict[str, float], lead: str) -> float:
    """Dollars that a fleet costs before it is useful: two clock minutes to start and render something, and its lead."""
    alone = sum(count for _, count in fleet) == 1
    return 2 * math.fsum([prices.get(f, 0) * n for f, n in fleet] + [0 if alone else prices.get(lead, 0)])
