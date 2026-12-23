import pytest

from hf_blender.billing import billed_minutes
from hf_blender.hardware import Flavor, data
from hf_blender.planner import (
    ShotWork,
    _fill,
    duration,
    evaluate,
    fixed_share,
    frame_curve,
    make_plan,
    sample_frames,
    scaled_seconds,
    worst_gap,
)

L4 = Flavor("l4x1", 0.8 / 60, "L4", 24, "available", {"cycles": 1.0, "eevee": 1.0}, "measured", 0.05, supply=50)
T4 = Flavor("t4-small", 0.4 / 60, "T4", 16, "available", {"cycles": 0.35, "eevee": 0.35}, "measured", 0.05)


def work(frames=240, seconds=5.0, **changes):
    fields = {"name": "a", "frames": frames, "engine": "cycles", "megapixels": 2.07, "seconds": {"l4x1": seconds}}
    return [ShotWork(**{**fields, "load": 3.0, "first": 2.0, "error": 0.03, **changes})]


def test_billing_counts_clock_minutes():
    assert billed_minutes(0, 10) == 1
    assert billed_minutes(55, 65) == 2
    assert billed_minutes(0, 60) == 2
    assert billed_minutes(30, 90, rule="second") == 1
    assert billed_minutes(5, 5) == 0


def test_fill_shares_work_between_arrivals():
    assert _fill([0], [1 / 100]) == 100
    assert _fill([0, 0], [1 / 100, 1 / 100]) == 50
    assert _fill([0, 20], [1 / 100, 1 / 100]) == 60
    assert _fill([0, 1000], [1 / 100, 1 / 100]) == 100  # the late one changes nothing


def test_frame_curve_interpolates():
    average, error = frame_curve({1: 1.0, 51: 2.0, 101: 3.0}, 1, 101)
    assert average == pytest.approx(2.0)
    assert error == 0.02  # perfectly linear: the floor
    average, error = frame_curve({1: 1.0, 51: 5.0, 101: 1.0}, 1, 101)
    assert average == pytest.approx(3.0, abs=0.05) and error > 0.3
    assert frame_curve({7: 2.0}, 7, 7)[0] == 2.0


def test_sampling():
    assert sample_frames(1, 240, 3) == [1, 121, 240]
    assert sample_frames(1, 240, 5) == [1, 61, 121, 180, 240]
    assert sample_frames(5, 7, 5) == [5, 6, 7]
    assert worst_gap({1: 1.0, 50: 1.1, 100: 4.0}) == 75
    assert worst_gap({1: 1.0, 2: 4.0}) is None


def test_more_workers_are_faster_and_not_free():
    options = [evaluate(work(), [(L4, count)]) for count in (1, 4, 16)]
    times = [option.time_p50 for option in options]
    assert times == sorted(times, reverse=True)
    assert options[0].time_p50 == pytest.approx(240 * 5, rel=0.1)
    assert options[2].cost_p50 > options[0].cost_p50
    assert all(o.time_p90 >= o.time_p50 and o.cost_p90 >= o.cost_p50 for o in options)


def test_mixed_fleet_is_between():
    alone, mixed = evaluate(work(), [(L4, 4)]), evaluate(work(), [(L4, 4), (T4, 4)])
    assert mixed.time_p50 < alone.time_p50
    assert mixed.text == "4 x l4x1 + 4 x t4-small" and mixed.workers == 8
    assert alone.measured and not mixed.measured


def test_supply_caps_a_fleet_and_mixing_helps():
    scarce = Flavor("l4x1", 0.8 / 60, "L4", 24, "low", {"cycles": 1.0, "eevee": 1.0}, "measured", 0.05, supply=4)
    few, many = evaluate(work(), [(scarce, 4)]), evaluate(work(), [(scarce, 40)])
    assert many.time_p50 > 0.6 * few.time_p50 and many.cost_p90 < 2 * few.cost_p90
    plan = make_plan(work(), [scarce, T4], time_value=5)
    assert len(plan.choice.fleet) == 2


def test_goals():
    flavors = [L4, T4]
    balanced = make_plan(work(), flavors)
    assert balanced.goal == "balanced" and "--time-value" in balanced.why
    fast = make_plan(work(), flavors, deadline=180)
    assert fast.choice.time_p90 <= 180
    assert all(o.cost_p50 >= fast.choice.cost_p50 for o in fast.options if o.time_p90 <= 180)
    frugal = make_plan(work(), flavors, budget=0.4)
    assert frugal.choice.cost_p90 <= 0.4
    impossible = make_plan(work(), flavors, deadline=5)
    assert impossible.why.startswith("NOT REACHED")


def test_waiting_worth_more_means_more_workers():
    patient, hurried = (make_plan(work(), [L4], time_value=value).choice.workers for value in (0.01, 1.0))
    assert patient < hurried


def test_never_more_workers_than_frames_and_enough_memory():
    plan = make_plan(work(frames=3, vram_gb=20), [L4, T4])
    assert max(option.workers for option in plan.options) == 3
    assert {flavor for option in plan.options for flavor, _ in option.fleet} == {"l4x1"}
    assert "t4-small" in plan.notes[0]


def test_duration():
    assert [duration(s) for s in (5, 75, 3700)] == ["5s", "1m15s", "1h01m"]


def test_scaling_follows_what_a_frame_is_made_of():
    """Against our own measurements (docs/hardware.md, 2026-12-23): seconds per frame on t4-small, then on rtx-pro-6000."""
    known = data()["flavors"]
    t4, rtx = known["t4-small"], known["rtx-pro-6000"]
    for engine, fixed, slow, fast in (
        ("cycles", 0.0, 69.5, 8.05),  # GPU work: 8.6 times faster
        ("cycles", 0.33, 50.4, 7.76),  # 48,000 instances: a third of the frame is CPU work
        ("eevee", 0.0, 0.78, 0.35),  # mostly overhead: only 2.2 times faster
    ):
        assert scaled_seconds(slow, engine, 2.07, fixed, t4, rtx) == pytest.approx(fast, rel=0.25)
    assert scaled_seconds(3.0, "cycles", 2.07, 0.2, t4, t4) == pytest.approx(3.0)
    assert fixed_share(0.27) == 0 and fixed_share(0.69) == pytest.approx(0.57, abs=0.01)
