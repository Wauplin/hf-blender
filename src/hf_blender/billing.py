"""The billing rule of HF Jobs, in one place. Measured, see docs/platform.md: a job is billed for every UTC clock minute
that it touches (10 s across a `:00` costs 2 minutes). Standard library only: the coordinator uses it too."""

RULE = "clock_minute"  # or "second", should HF change it
STATUS_LAG_SECONDS = 2  # the Jobs API says "finished" about 2 s after the end that is billed


def billed_minutes(start: float, end: float, rule: str = RULE) -> float:
    """Minutes billed for a job that ran between two epoch times (seconds)."""
    if end <= start:
        return 0
    if rule == "second":
        return (end - start) / 60
    return int(end // 60) - int(start // 60) + 1
