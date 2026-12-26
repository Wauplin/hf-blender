"""Two plain people of about 1.70 m. They show how much room a body takes, nobody in particular."""

from mathutils import Vector

from hf_scene import kit


def bends(x, y, shirt):
    """Leans to -X, the hands low. The body goes from x to about x + 0.55."""
    return _person(shirt, y, hip=(x + 0.41, 0.86), chest=(x + 0.12, 1.20), head=(x + 0.02, 1.40), feet=x + 0.37, hand=(x - 0.22, 0.62), elbow=0.05, looks=-1)


def stands(x, y, shirt):
    """Looks to +X. The body goes from x to about x + 0.35."""
    return _person(shirt, y, hip=(x + 0.15, 0.92), chest=(x + 0.15, 1.32), head=(x + 0.16, 1.59), feet=x + 0.15, hand=(x + 0.28, 0.98), elbow=-0.04, looks=1)


def _person(shirt, y, hip, chest, head, feet, hand, elbow, looks):
    skin, hair = kit.material.plastic("#B07F60", roughness=0.6, name="Skin"), kit.material.plastic("#2B211C", roughness=0.7, name="Hair")
    cloth, trousers = kit.material.plastic(shirt, roughness=0.9, name="Shirt"), kit.material.plastic("#3D4350", roughness=0.9, name="Trousers")
    at = lambda place, side=0.0, up=0.0: Vector((place[0], y + side, place[1] + up))  # noqa: E731
    parts = [
        *_limb("Trunk", at(hip), at(chest), 0.135, cloth),
        *_limb("Shoulders", at(chest, -0.15, 0.05), at(chest, 0.15, 0.05), 0.075, cloth),
        *_limb("Neck", at(chest), at(head), 0.05, skin),
        _ball("Head", at(head), (0.095, 0.08, 0.115), skin),
        _ball("Hair", at(head, up=0.035) - Vector((0.025 * looks, 0, 0)), (0.095, 0.087, 0.10), hair),
    ]
    for side in (-1, 1):
        shoulder, palm = at(chest, side * 0.19, 0.06), at(hand, side * 0.15)
        bend = (shoulder + palm) / 2 + Vector((elbow, side * 0.04, -0.06))
        parts += [
            *_limb("Leg", at(hip, side * 0.09), Vector((feet, y + side * 0.10, 0.08)), 0.07, trousers),
            _ball("Shoe", Vector((feet + 0.05 * looks, y + side * 0.10, 0.045)), (0.13, 0.05, 0.045), trousers),
            *_limb("Arm", shoulder, bend, 0.045, cloth),
            *_limb("Forearm", bend, palm, 0.035, skin),
        ]
    return parts


def _limb(name, start, end, radius, material):
    """A round bar with round ends."""
    bar = kit.stage.cylinder((start + end) / 2, radius, (end - start).length, bevel=0, sides=64, name=name)
    bar.rotation_euler = (end - start).to_track_quat("Z", "Y").to_euler()
    kit.material.assign(bar, material)
    return [bar, *(_ball(name, place, (0.995 * radius,) * 3, material) for place in (start, end))]


def _ball(name, place, size, material):
    ball = kit.stage.sphere((0, 0, 0), 1.0, detail=4, name=name)
    ball.scale, ball.location = size, place
    kit.material.assign(ball, material)
    return ball
