"""The answers of crossing.py from street.json alone, without Blender: once with straight lines, once by hand. The scene compares itself with them."""

import json
from pathlib import Path

import numpy as np

STREET = json.loads(Path(__file__).with_name("street.json").read_text())
EYE, CHILD, VEHICLES = STREET["eye"], STREET["child"], STREET["vehicles"]


def needed(speed):
    """From the eye to the crossing, to stop before it (km/h, metres)."""
    stop, v = STREET["stopping"], speed / 3.6
    return v * stop["reaction"] + v * v / 2 / stop["braking"] + EYE["behind the bonnet"]


def child_y(version):
    return (STREET["parking width"] if version["wider pavement"] else 0) - CHILD["from kerb"]


def parked(version):
    """The row before the crossing: (kind, x of its nose, y of its middle)."""
    x = -version["free"]
    for kind in STREET["row"]:
        yield kind, x, STREET["from kerb"] + VEHICLES[kind]["width"] / 2
        x -= max(far for far, _ in VEHICLES[kind]["body"]) + STREET["between parked"]


def by_hand(version):
    """Two similar triangles seen from above: the eye, the corner of the first vehicle, the middle of the child."""
    y, corner = child_y(version), STREET["from kerb"] + VEHICLES[STREET["row"][0]]["width"]
    return (version["free"] + CHILD["x"]) * (EYE["y"] - y) / (corner - y) - CHILD["x"]


def seen(version, distance):
    """Share of the child in sight: lines from the eye to a flat outline of it, vehicles as plain prisms."""
    eye, points = np.array((-distance, EYE["y"], EYE["height"])), outline(child_y(version))
    hidden = np.zeros(len(points), bool)
    for kind, nose, middle in parked(version):
        if nose > -distance:
            shape = VEHICLES[kind]
            hidden |= crosses(eye, points, nose, middle, shape["body"], shape["width"])
            if "cabin" in shape:
                hidden |= crosses(eye, points, nose, middle, shape["cabin"], shape["cabin width"])
    return 1 - hidden.mean()


def half_seen(version, share=seen, low=0.6, high=60.0):
    """The distance from the eye to the crossing where half of the child appears, to 1 cm. `share(version, distance)`."""
    while high - low > 0.01:
        middle = (low + high) / 2
        low, high = (middle, high) if share(version, middle) >= 0.5 else (low, middle)
    return (low + high) / 2


def outline(middle):
    """The child as the driver sees it: legs 0.22 m wide, a coat of 0.34 m, a head of 0.21 m."""
    y, z = (axis.ravel() for axis in np.meshgrid(np.linspace(-0.17, 0.17, 35), np.linspace(0.01, CHILD["height"] - 0.01, 60)))
    head = 0.104 * np.sqrt(np.clip(1 - ((z - 0.97) / 0.13) ** 2, 0, 1))
    half = np.where(z < 0.34, 0.11, np.where(z < 0.84, 0.17 - 0.09 * (z - 0.34) / 0.5, head))
    y, z = y[abs(y) <= half], z[abs(y) <= half]
    return np.stack([np.full(len(y), CHILD["x"]), middle + y, z + STREET["kerb height"]], 1)


def crosses(eye, points, nose, middle, shape, width):
    """True where the line from the eye to a point goes through a prism: a side view between two upright walls."""
    way = points - eye
    walls = [(middle + side * width / 2 - eye[1]) / way[:, 1] for side in (-1, 1)]
    enters, leaves = np.clip(np.min(walls, 0), 0, 1), np.clip(np.max(walls, 0), 0, 1)
    ring, hit = [(nose - far, height) for far, height in shape], np.zeros(len(points), bool)
    for share in np.linspace(0, 1, 120):  # walks the part of the line that is between the walls
        along = enters + (leaves - enters) * share
        x, z, inside = eye[0] + along * way[:, 0], eye[2] + along * way[:, 2], np.zeros(len(points), bool)
        for (x1, z1), (x2, z2) in zip(ring, ring[1:] + ring[:1]):
            if z1 != z2:
                inside ^= ((z1 > z) != (z2 > z)) & (x < (x2 - x1) * (z - z1) / (z2 - z1) + x1)
        hit |= inside & (leaves > enters)
    return hit


if __name__ == "__main__":
    print(f"needed: {needed(30):.1f} m at 30 km/h, {needed(50):.1f} m at 50")
    for version in STREET["versions"].values():
        print(f"{version['name']:36} half seen from {half_seen(version):5.1f} m, by hand {by_hand(version):5.1f} m")
