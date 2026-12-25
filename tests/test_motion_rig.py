"""The skin of what does not bend, and the arm of who waves: on a figure of boxes, without a model."""

from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("scipy")
from hf_blender.recipes import motion  # noqa: E402

FOLDER = Path(motion.__path__[0])


@pytest.fixture
def scripts(monkeypatch):
    monkeypatch.syspath_prepend(str(FOLDER))
    import animate
    import rig

    return animate, rig


# a big head, short arms: (name, parent, joint, half size of its box, middle of its box)
FIGURE = [
    ("hips", -1, (0, 0.40, 0), (0.15, 0.06, 0.10), (0, 0.40, 0)),
    ("spine_1", 0, (0, 0.48, 0), (0.15, 0.06, 0.10), (0, 0.52, 0)),
    ("spine_2", 1, (0, 0.58, 0), (0.15, 0.05, 0.10), (0, 0.62, 0)),
    ("head", 2, (0, 0.68, 0), (0.26, 0.15, 0.15), (0, 0.84, 0)),
    *((f"upper_arm_{s}", 2, (0.18 * x, 0.62, 0), (0.03, 0.06, 0.03), (0.19 * x, 0.56, 0)) for s, x in (("L", 1), ("R", -1))),
    *((f"forearm_{s}", 4 + i, (0.19 * x, 0.50, 0), (0.03, 0.05, 0.03), (0.19 * x, 0.45, 0)) for i, (s, x) in enumerate((("L", 1), ("R", -1)))),
    *((f"hand_{s}", 6 + i, (0.19 * x, 0.40, 0), (0.03, 0.03, 0.03), (0.19 * x, 0.37, 0)) for i, (s, x) in enumerate((("L", 1), ("R", -1)))),
    *((f"thigh_{s}", 0, (0.08 * x, 0.38, 0), (0.05, 0.08, 0.05), (0.08 * x, 0.29, 0)) for s, x in (("L", 1), ("R", -1))),
    *((f"shin_{s}", 10 + i, (0.08 * x, 0.21, 0), (0.05, 0.07, 0.05), (0.08 * x, 0.13, 0)) for i, (s, x) in enumerate((("L", 1), ("R", -1)))),
    *((f"foot_{s}", 12 + i, (0.08 * x, 0.05, 0), (0.05, 0.03, 0.09), (0.08 * x, 0.03, 0.03)) for i, (s, x) in enumerate((("L", 1), ("R", -1)))),
]  # fmt: skip


def figure(animate):
    """What animate.Rig reads in a file."""
    dice, one = np.random.default_rng(0), object.__new__(animate.Rig)
    one.names, one.parents = [row[0] for row in FIGURE], np.array([row[1] for row in FIGURE])
    one.rest = np.array([row[2] for row in FIGURE], float)
    one.points = np.concatenate([np.array(row[4]) + dice.uniform(-1, 1, (200, 3)) * row[3] for row in FIGURE])
    one.owner = np.repeat(np.arange(len(FIGURE)), 200)
    one.where, one.height, one.floor = {n: i for i, n in enumerate(one.names)}, one.points[:, 1].max(), 0.0
    return one


def test_a_hand_that_waves_stays_out_of_the_face(scripts):
    animate, _ = scripts
    one, clip = figure(animate), animate.load_clips(FOLDER / "clips.npz")["wave"]
    head, skin = one.where["head"], one.points[one.owner == one.where["hand_R"]]
    low, high = (edge(one.points[one.owner == head], axis=0) for edge in (np.min, np.max))
    middle, half = (low + high) / 2, (high - low) / 2

    def hidden(turns, root):
        """The share of the frames where the hand is in the head or before it."""
        at, hand, count = one.place(turns, root), one.where["hand_R"], 0
        for f in range(len(turns)):
            points = (skin - one.rest[hand]) @ turns[f, hand].T + at[f, hand]
            points = (points - at[f, head]) @ turns[f, head] + one.rest[head]
            count += ((((points - middle) / half)[:, :2] ** 2).sum(1) < 1).mean() > 0.2  # a round head
        return count / len(turns)

    before = hidden(*animate.retarget(clip, one, clear=False)[:2])
    turns, root, *_ = animate.retarget(clip, one)
    assert before > 0.15 and hidden(turns, root) == 0
    hand = one.place(turns, root)[:, one.where["hand_R"]]
    raised = hand[:, 1] > one.rest[one.where["upper_arm_R"], 1] - 0.05
    assert raised.mean() > 0.2 and np.ptp(hand[raised, 0]) > 0.05  # it still waves


def test_a_body_of_tin_keeps_its_shape(scripts):
    _, rig = scripts
    names, parents = ["hips", "spine_1", "clavicle_L", "upper_arm_L", "forearm_L", "hand_L", "finger_L_1_1", "head", "extra_8"], [-1, 0, 1, 2, 3, 4, 5, 1, 7]
    side = 30  # a sheet: its columns go from the hips to the antenna
    x, y = np.meshgrid(np.linspace(0, 1, 9 * side), np.linspace(0, 0.1, 27), indexing="ij")
    points = np.stack([x.ravel(), y.ravel(), 0 * x.ravel()], 1)
    grid = np.arange(len(points)).reshape(x.shape)
    a, b, c, d = grid[:-1, :-1].ravel(), grid[1:, :-1].ravel(), grid[1:, 1:].ravel(), grid[:-1, 1:].ravel()
    faces = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    soft = np.exp(-(((x.ravel()[:, None] * 9 - 0.5 - np.arange(9)) / 0.7) ** 2))
    stiff = rig.stiff_weights(soft / soft.sum(1, keepdims=True), names, parents, points, faces)
    assert np.allclose(stiff.sum(1), 1)
    used = [name for name, share in zip(names, stiff.max(0)) if share > 0]
    assert used == ["spine_1", "upper_arm_L", "forearm_L", "hand_L", "head"]  # the body on one bone, the antenna on the head
    assert (stiff.max(1) > 0.99).mean() > 0.7 > (soft.max(1) / soft.sum(1) > 0.99).mean()


def test_who_is_stiff():
    from hf_blender.recipes.motion.route import is_stiff

    assert all(map(is_stiff, ("a red toy robot", "two robots", "a wooden soldier", "a tin knight with a feather")))
    assert not any(map(is_stiff, ("a boy with a wooden sword", "a plush robot", "a small dog", "a knitted robot")))
    assert is_stiff("", "red-robot") and is_stiff("", "redbot-2") and not is_stiff("", "ironing-lady")


@pytest.mark.parametrize("toes, front", [(0.03, 0), (-0.02, 0), (-0.1, 180)])
def test_the_front_of_a_figure_with_round_feet_is_the_side_of_the_photo(scripts, toes, front):
    animate, rig = scripts
    one = figure(animate)
    feet = np.isin(one.owner, [one.where["foot_L"], one.where["foot_R"]])
    one.points[feet, 2] += toes - 0.03
    _, kind, found, notes = rig.label(one.rest, one.parents, one.points, np.eye(len(FIGURE))[one.owner])
    assert kind == "biped" and abs(found) == front and not any("guess" in note for note in notes)
