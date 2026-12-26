"""How many Blender processes share a GPU when nobody measured it: start with one, add others while they help.

How busy a GPU says it is does not tell how much more it could do. So this compares frame times: when two processes
render, each frame takes longer; if both together finish at least 5% more frames, the second one stays and a third is
tried. No frame is lost: whatever a trial renders is part of the film.
"""

import threading
import time
from collections.abc import Callable
from statistics import median

from ..planner import fits_memory

LIGHT_SECONDS = 2.0  # slower frames keep a GPU busy: one process is right
FRAMES = 3  # compared before and after
WORTH = 1.05  # times the frames per second


class Ramp:
    """`lead` is the first worker of a GPU. `hire()` starts another one and returns (worker, its thread)."""

    def __init__(self, lead, gpu, limit: int, ram_total_mb: float, hire: Callable, log: Callable):
        self.lead, self.gpu, self.limit, self.ram_total_mb = lead, gpu, limit, ram_total_mb
        self.hire, self.log = hire, log

    def run(self) -> None:
        pace = self._pace(1)
        while pace and pace[1] >= LIGHT_SECONDS:  # the next shot may be lighter
            pace = self._pace(1, after=pace[0])
        for procs in range(2, self.limit + 1):
            if not pace or not self._fits(procs):
                return
            helper, thread = self.hire()
            while thread.is_alive() and self.gpu.rendering < procs:
                time.sleep(0.1)
            before, pace = pace, self._pace(procs, thread=thread)
            if not pace:
                return
            if pace[0] != before[0]:  # another shot: nothing to compare with
                continue
            gain = procs / (procs - 1) * before[1] / pace[1]
            self.log(f"{procs} processes: {gain:.2f} times the frames per second of {procs - 1}")
            if gain < WORTH:
                helper.surplus = True
                return

    def _pace(self, procs: int, after: str | None = None, thread: threading.Thread | None = None):
        """(shot, seconds per frame) of the lead, once it rendered a few frames of a shot with `procs` processes at work.
        None when it stops before, or when the process that was added does."""
        while not self.lead.stopping and (thread is None or thread.is_alive()):
            last = self.lead.steady[-FRAMES:]  # (shot, seconds, processes)
            if len(last) == FRAMES and {n for _, _, n in last} == {procs}:
                shots = {shot for shot, _, _ in last}
                if len(shots) == 1 and after not in shots:
                    return shots.pop(), median(seconds for _, seconds, _ in last)
            time.sleep(0.1)
        return None

    def _fits(self, procs: int) -> bool:
        _, ram_mb = self.lead.blender.usage()
        fits = fits_memory(procs, self.gpu.vram_mb / (procs - 1), self.gpu.vram_total_mb, ram_mb, self.ram_total_mb)
        if not fits:
            self.log(f"no memory for {procs} processes")
        return fits
