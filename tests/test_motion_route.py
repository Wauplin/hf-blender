"""Which way to move an asset, from words. No network, no Blender."""

import pytest

from hf_blender.recipes.motion import route

CLIPS = {
    "walk": {"seconds": 1.1, "loop": True, "speed": 0.9},
    "wave": {"seconds": 2.6, "loop": False, "speed": 0.0},
    "dance": {"seconds": 3.4, "loop": True, "speed": 0.0},
    "idle": {"seconds": 3.4, "loop": True, "speed": 0.0},
}


@pytest.mark.parametrize(
    "subject, kind",
    [
        ("a beagle dog", "quadruped"),
        ("a tin robot", "biped"),
        ("a robot dog", "quadruped"),
        ("a fox lamp", "object"),
        ("a boy with a dog", "biped"),
        ("a plush elephant", "plush"),
        ("a wooden toy train", "vehicle"),
        ("old_lamp-2", "object"),
        ("two dogs", "quadruped"),
        ("a knitted fox standing on two legs, blue wool coat", "biped"),
        ("a plush bear on all fours", "quadruped"),
        ("an upright lamp", "object"),
        ("a thingamajig", ""),
        ("", ""),
    ],
)
def test_the_kind_comes_from_the_noun(subject, kind):
    assert route.kind_of(subject) == kind


def test_the_name_tells_when_the_subject_does_not():
    assert route.kind_of("", "lamp") == "object"
    assert route.kind_of("something red", "dog") == "quadruped"


@pytest.mark.parametrize(
    "motion, steps",
    [
        ("walks", ["walk"]),
        ("walking", ["walk"]),
        ("The robot is walking slowly across the scene.", ["walk"]),
        ("walks in and waves", ["walk", "wave"]),
        ("strolls in, waves hello to the camera and then dances", ["stroll", "wave", "dance"]),
        ("jumps up and down", ["jump"]),
        ("jogs", ["run"]),
        ("looks around", ["look_around"]),
        ("says hello", ["wave"]),
        ("turns around", ["spin"]),
        ("dance; wave", ["dance", "wave"]),
    ],
)
def test_words_find_the_ready_clips(motion, steps):
    plan = route.choose(motion, subject="a robot")
    assert (plan.route, [s.do for s in plan.steps]) == ("clips", steps)
    assert not any(s.text for s in plan.steps) and plan.flavor == "l4x1"


def test_what_is_not_a_clip_becomes_a_sentence():
    plan = route.choose("the boy picks up a hat and puts it on, then bows", subject="a boy")
    assert [s.text for s in plan.steps] == ["A person picks up a hat and puts it on.", ""]
    assert plan.steps[1].do == "bow" and '"' in plan.why
    for nuance in ("walks like an old man", "walks while waving", "waves with the left hand"):
        assert route.choose(nuance, kind="biped").steps[0].text, nuance
    assert route.choose("walks like an old man", kind="biped").steps[0].loop


@pytest.mark.parametrize(
    "subject, motion, way, steps, flavor",
    [
        ("a dog", "walks", "code", ["walk"], "l4x1"),
        ("a dog", "gallops", "code", ["bound"], "l4x1"),
        ("a dog", "sits down", "video", ["sits"], "rtx-pro-6000"),
        ("a fox", "grazes", "any", ["grazes"], "l4x1"),
        ("a lamp", "dances", "code", ["groove"], "t4-small"),
        ("a toaster", "hops and spins", "code", ["hop", "spin"], "t4-small"),
        ("a parrot", "flies", "code", ["flap"], "t4-small"),
        ("a goldfish", "swims", "code", ["swim"], "t4-small"),
        ("a red car", "drives along", "code", ["roll"], "t4-small"),
        ("a plush bear", "lifts its paws", "video", ["lifts_paws"], "rtx-pro-6000"),
    ],
)
def test_each_subject_has_its_way(subject, motion, way, steps, flavor):
    plan = route.choose(motion, subject=subject)
    assert plan.route == way and plan.flavor == flavor
    assert [s.do.removesuffix("_down") for s in plan.steps] == steps
    assert plan.why.endswith(".") and "\n" not in plan.why


def test_a_thing_asked_for_the_impossible_still_moves_and_says_so():
    plan = route.choose("melts", subject="a lamp")
    assert plan.steps[0].do == "groove" and "melts" in plan.warnings[0]


def test_a_wish_wins_unless_it_cannot_work():
    assert route.choose("dances", subject="a robot", route="video").route == "video"
    assert route.choose("walks", subject="a robot", route="code").steps == (route.Step("walk"),)
    with pytest.raises(ValueError, match="two arms"):
        route.choose("walks", subject="a dog", route="clips")
    with pytest.raises(ValueError, match="unknown route"):
        route.choose("walks", route="magic")
    with pytest.raises(ValueError, match="what it should do"):
        route.choose(" ")


def test_a_kind_that_nobody_said_is_left_to_the_skeleton():
    plan = route.choose("dances")
    assert plan.kind == "" and plan.rig and plan.warnings
    assert route.choose("dances", kind="legless").kind == "object"


def test_a_skeleton_that_exists_is_not_drawn_again():
    plan = route.choose("dances", kind="biped", rigged=True)
    assert not plan.rig and plan.flavor == "t4-small"


def test_video_gets_its_own_job():
    plans = [route.choose(m, subject="a dog") for m in ("walks", "sits down", "trots")]
    assert route.apart(plans) == [[0, 2], [1]]
    assert route.flavor([plans[0], plans[2]]) == "l4x1"


def test_the_lines_for_the_scene():
    robot = route.scene("robot", route.choose("walks in and waves", kind="biped"), CLIPS)
    assert robot == [
        'robot = kit.asset.load(ctx.asset("robot"), height=1.2)',
        "there = kit.asset.walk(robot, [(-2.4, 1.92), (-0.84, 1.2), (0, 0)])",
        'kit.asset.play(robot, [(there, "wave")])',
    ]
    slow = {**CLIPS, "walk": {**CLIPS["walk"], "speed": 0.3}}
    assert (
        "[(-1.08, 0.86), " in route.scene("robot", route.choose("walks in and waves", kind="biped"), slow)[1]
    )  # short legs, short way
    assert route.scene("robot", route.choose("waves, then walks away", kind="biped"), CLIPS)[-1].endswith(
        "first=ctx.frame(2.6))"
    )
    assert route.scene("my-2nd lamp", route.choose("dances", kind="object"))[1].startswith(
        "kit.asset.groove(my_2nd_lamp, ctx.beats)"
    )
    dog = route.scene("dog", route.choose("trots", kind="quadruped"))
    assert 'gait="trot"' in dog[1] and "springs" in dog[-1]
    fish = route.scene("fish", route.choose("swims", kind="fish"))
    assert '"long"' in fish[1] and "glide" in fish[2] and "swim" in fish[3]
    assert 'play(robot, "idle")' in route.scene("robot", route.choose("turns around", kind="biped"), CLIPS)[1]


def test_the_lines_are_python_and_call_what_exists():
    import ast
    from pathlib import Path

    source = (Path(route.__file__).parents[2] / "kit" / "asset.py").read_text()
    known = next(
        ast.literal_eval(n.value)
        for n in ast.parse(source).body
        if isinstance(n, ast.Assign) and n.targets[0].id == "__all__"
    )
    for kind, table in route.CODE.items():
        for verb in table:
            for wish in (None, "code"):
                lines = route.scene("lamp", route.choose(verb, kind=kind, route=wish), CLIPS)
                calls = [
                    n.func.attr
                    for n in ast.walk(ast.parse("\n".join(lines)))
                    if isinstance(n, ast.Call) and "kit.asset." in ast.unparse(n.func)
                ]
                assert set(calls) <= set(known), (kind, verb, lines)


def test_what_the_job_writes():
    plan = route.choose("walks", kind="biped")
    block = route.described(plan, [{"name": "walk", **CLIPS["walk"]}], ["robot = ..."], ["odd"])
    assert list(block) == ["file", "kind", "route", "why", "steps", "clips", "scene", "warnings"]
    assert block["steps"] == ["walk"] and block["warnings"] == ["odd"]
