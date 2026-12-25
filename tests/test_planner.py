from dataclasses import replace

import pytest

from hf_blender.billing import billed_minutes
from hf_blender.hardware import Coordinator, Flavor, data
from hf_blender.planner import (
    ShotWork,
    _fill,
    best_procs,
    burden,
    duration,
    evaluate,
    evaluate_all,
    finish_alone,
    fixed_share,
    frame_curve,
    make_plan,
    resize_times,
    sample_frames,
    scaled_seconds,
    throughput_gain,
    worst_gap,
)
from hf_blender.spec import Finish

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
    assert evaluate(work(), [(scarce, 4), (T4, 8)]).time_p90 < evaluate(work(), [(scarce, 12)]).time_p90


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


def test_a_heavy_finish_step_gets_a_larger_coordinator():
    small, large = Coordinator("cpu-upgrade", 0.0005, 7), Coordinator("cpu-performance", 0.0317, 20)
    options = {"max_workers": 16, "coordinators": [small, large]}
    light = make_plan(work(), [L4], finish=Finish(cpu_seconds=300, last_seconds=10), **options)
    assert {option.coordinator for option in light.options} == {None}  # the GPUs are slower
    heavy = make_plan(work(seconds=1.0), [L4], finish=Finish(cpu_seconds=3000, last_seconds=10), **options)
    usual = next(o for o in heavy.options if o.fleet == heavy.choice.fleet and not o.coordinator)
    assert heavy.choice.coordinator == "cpu-performance" and "last frame" in " ".join(heavy.notes)
    assert heavy.choice.time_p50 < 0.6 * usual.time_p50
    assert burden(heavy.choice, 0.1) < burden(usual, 0.1)


def test_the_finish_step_is_never_on_the_gpu():
    """One GPU or many: a CPU job assembles, and the GPU leaves after its last frame."""
    small, finish = Coordinator("cpu-upgrade", 0.0005, 7), Finish(cpu_seconds=3000, last_seconds=10)
    [short] = evaluate_all(work(seconds=1.0), [(L4, 1)], Finish(), [small])
    [long] = evaluate_all(work(seconds=1.0), [(L4, 1)], finish, [small])
    assert {short.coordinator, long.coordinator} <= {None, "cpu-upgrade"}  # None: the default one
    assert long.cost_p50 - short.cost_p50 < 0.02 < L4.price * 3000 / 7 / 60


def test_finishing_cached_frames_weighs_price_against_waiting():
    machines = [Coordinator("cpu-upgrade", 0.0005, 7), Coordinator("cpu-performance", 0.0317, 20)]
    assert finish_alone(Finish(cpu_seconds=100, last_seconds=12), machines, 0.1).name == "cpu-upgrade"
    assert finish_alone(Finish(cpu_seconds=3000, last_seconds=12), machines, 0.1).name == "cpu-performance"
    long = Finish(cpu_seconds=3000, last_seconds=12)
    assert finish_alone(long, machines).name == "cpu-upgrade"  # nobody said that it is urgent
    assert finish_alone(long, machines, deadline=600).name == "cpu-upgrade"
    assert finish_alone(long, machines, deadline=240).name == "cpu-performance"
    assert finish_alone(long, machines, deadline=60).name == "cpu-performance"  # the fastest, when none is in time


def test_several_processes_on_light_scenes_only():
    """The measurements of docs/hardware.md, "Several Blenders on one GPU"."""
    known = data()["flavors"]["rtx-pro-6000"]
    split = {key: known[key] for key in ("overhead", "gpu", "cpu")}
    machine = {"supply": 36, "split": split, "cpus": 23, "ram_gb": 256}
    rtx = Flavor("rtx-pro-6000", 2.75 / 60, "RTX", 96, "available", known["speed"], "measured", 0.18, **machine)

    def shot(seconds, engine="eevee", **changes):
        light = {"engine": engine, "cpu_seconds": 1.4, "ram_gb": 1.3, "vram_gb": 2, **changes}
        return [ShotWork(**{**vars(work()[0]), "seconds": {"rtx-pro-6000": seconds}, **light})]

    light, heavy = shot(0.33), shot(8.0, "cycles")
    assert best_procs(light, rtx) == 4 and throughput_gain(light[0], rtx, 4) == pytest.approx(3.4, rel=0.15)
    assert best_procs(heavy, rtx) == 1
    assert best_procs(shot(0.33, vram_gb=30), rtx) == 2 and best_procs(shot(0.33, ram_gb=70), rtx) == 2
    assert best_procs(shot(0.33, trials={"rtx-pro-6000": (4, 1.1)}), rtx) == 1  # what was measured wins
    one, four = (evaluate(light, [(rtx, 2)], procs=procs) for procs in (1, 4))
    assert four.time_p50 < 0.7 * one.time_p50 and four.procs == {"rtx-pro-6000": 4} and "4 Blenders" in four.text


def test_prefers_what_starts():
    late = Flavor(**{**vars(L4), "name": "late", "supply": 0.5})
    both = {"l4x1": 5.0, "late": 5.0}
    assert evaluate([ShotWork(**{**vars(work()[0]), "seconds": both})], [(late, 4)]).availability < 0.4
    shot = [ShotWork(**{**vars(work()[0]), "seconds": both})]
    assert burden(evaluate(shot, [(late, 4)]), 0.1) > burden(evaluate(shot, [(L4, 4)]), 0.1)


def test_the_launch_second_decides_how_many_minutes_short_jobs_pay():
    early, late = (evaluate(work(frames=20, seconds=1.0), [(L4, 1)], second=second) for second in (2, 30))
    assert late.cost_p50 == pytest.approx(2 * early.cost_p50, abs=1e-3)


def test_the_announced_price_is_not_the_lucky_one():
    """20 s of work pay one clock minute or two: the price says how often."""
    option = evaluate(work(frames=12, seconds=1.0), [(L4, 1)])
    assert option.cost_p50 < option.price < option.cost_p90


def test_never_above_the_budget_when_both_goals_cannot_be_met():
    plan = make_plan(work(), [L4, T4], deadline=5, budget=0.4)
    assert plan.verdict == "Closest" and plan.choice.cost_p90 <= 0.4 and "Even the fastest is late" in plan.why
    late = min(o.time_p90 for o in plan.options if o.cost_p90 > plan.choice.cost_p90)
    plan = make_plan(work(), [L4, T4], deadline=late + 1, budget=min(o.cost_p90 for o in plan.options) * 1.01)
    assert "In time, above the budget" in plan.why
    plan = make_plan(work(), [L4, T4], budget=0.0001)
    assert "ABOVE" in plan.why
    assert make_plan(work(), [L4], time_value=1.0).goal == "a minute is worth $1"


def test_times_at_another_size():
    probe = {"mean_seconds": 1.0, "error": 0.02, "half_size_ratio": 0.64, "trial": {"procs": 4, "gain": 3.0}}
    render = {**probe, "mean_seconds": 0.5, "from_render": True, "half_size_ratio": 0.5}
    larger = resize_times({"t4-small": probe, "l4x1": render}, "cycles", 4.0)
    assert larger["t4-small"]["mean_seconds"] == pytest.approx(2.5)  # half of a frame does not follow the pixels
    assert larger["l4x1"]["mean_seconds"] == pytest.approx(1.25)  # a render did not measure that half: the probe did
    assert larger["t4-small"]["error"] > 0.1 and larger["t4-small"]["trial"] is None
    assert resize_times({"t4-small": probe}, "cycles", 2.25)["t4-small"]["trial"]["gain"] == 3.0
    alone = resize_times({"l4x1": render}, "eevee", 9.0)["l4x1"]
    assert alone["mean_seconds"] == pytest.approx(2.5) and alone["error"] > 0.2
    assert resize_times({"t4-small": probe}, "cycles", 1.0) == {"t4-small": probe}


def test_the_upper_figures_are_above_the_others():
    for option in make_plan(work(), [L4, T4]).options:
        assert option.cost_p90 > option.price and option.time_p90 > option.time_p50
    option = replace(option, cost_mean=0.5581, cost_p50=0.551, cost_p90=0.5515)
    assert option.dollars == "about $0.56, usually under $0.56"  # of an older version, for example
    assert replace(option, cost_mean=0.021, cost_p50=0.02, cost_p90=0.0251).dollars == "about $0.021, usually under $0.026"
