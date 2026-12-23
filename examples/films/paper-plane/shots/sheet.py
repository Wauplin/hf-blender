"""The sheet of paper and its five folds, as pure geometry: `positions(...)` gives every vertex for any state of the folds.

The sheet lies in the plane z = 0, one unit wide, nose at +Y. It is cut along its creases once; a fold turns some of the
pieces around a line. The same mesh is the flat letter, every step in between and the plane.
"""

import math

import numpy as np

WIDTH, LENGTH = 1.0, 1.414
TAIL = 0.62  # the origin of the plane, measured from its tail: about its centre of mass
WING = ((0.022, LENGTH), (0.125, 0.0))  # crease between body and wing, right side
LAYER = 0.0035


def _cut(polygon, inverse, a, b):
    """Splits a convex polygon of sheet points along the line a-b given in folded coordinates."""
    folded = polygon @ inverse[0].T + inverse[1]
    n = np.array([b[1] - a[1], a[0] - b[0]], float)
    side = (folded - np.array(a)) @ n / np.linalg.norm(n)
    side[np.abs(side) < 1e-7] = 0
    if (side <= 0).all() or (side >= 0).all():
        return [polygon]
    parts = [[], []]
    for i in range(len(polygon)):
        j = (i + 1) % len(polygon)
        if side[i] >= 0:
            parts[0].append(polygon[i])
        if side[i] <= 0:
            parts[1].append(polygon[i])
        if side[i] * side[j] < 0:
            point = polygon[i] + (polygon[j] - polygon[i]) * side[i] / (side[i] - side[j])
            parts[0].append(point)
            parts[1].append(point)
    return [np.array(p) for p in parts]


def _reflection(a, b):
    a, b = np.array(a, float), np.array(b, float)
    u = (b - a) / np.linalg.norm(b - a)
    m = 2 * np.outer(u, u) - np.eye(2)
    return m, a - m @ a


APEX = (0.0, LENGTH)
FOLDS = []  # (name, line, height of the hinge)
for _side in (1, -1):
    FOLDS.append((f"corner{_side}", (APEX, (_side * 1.0, LENGTH - 1.0)), _side, LAYER / 2))
for _side in (1, -1):
    _t = math.tan(math.radians(22.5))
    FOLDS.append((f"edge{_side}", (APEX, (_side * _t, LENGTH - 1.0)), _side, LAYER * 1.5))


class Sheet:
    def __init__(self, fineness=0.1):
        whole = np.array([(-0.5, 0), (0, 0), (0.5, 0), (0.5, LENGTH), (0, LENGTH), (-0.5, LENGTH)], float)
        identity = (np.eye(2), np.zeros(2))
        pieces = [(half, identity, ()) for half in (whole[[1, 2, 3, 4]], whole[[0, 1, 4, 5]])]
        for index, (_, line, side, _) in enumerate(FOLDS):
            out = []
            for polygon, map_, moved in pieces:
                for part in _cut(polygon, map_, *line):
                    middle = part.mean(0) @ map_[0].T + map_[1]
                    if self._outside(middle, line, side):
                        m, t = _reflection(*line)
                        out.append((part, (m @ map_[0], m @ map_[1] + t), (*moved, index)))
                    else:
                        out.append((part, map_, moved))
            pieces = out
        lines = [WING, tuple((-x, y) for x, y in WING)]
        lines += [((s * x, 0), (s * x, 1)) for x in np.arange(0.2, 0.5, fineness) for s in (1, -1)]
        lines += [((0, y), (1, y)) for y in np.arange(fineness * 1.2, LENGTH, fineness * 1.7)]
        for line in lines:
            pieces = [(p, m, k) for polygon, m, k in pieces for p in _cut(polygon, m, *line)]
        self.pieces = [p for p in pieces if len(p[0]) >= 3]
        index, self.faces, self.points = {}, [], []
        for polygon, _, _ in self.pieces:
            face = []
            for point in polygon:
                key = (round(point[0], 5), round(point[1], 5))
                if key not in index:
                    index[key] = len(self.points)
                    self.points.append(point)
                if index[key] not in face:
                    face.append(index[key])
            self.faces.append(face)
        self.points = np.array(self.points)

    @staticmethod
    def _outside(point, line, side):
        (ax, ay), (bx, by) = line
        cross = (bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)
        return cross * side > 1e-7

    def positions(self, folds=(1, 1, 1, 1), body=1.0, wings=1.0, flex=0.0, twist=0.0):
        """`folds`: the four folds of the nose, 0..1. `body`: folded in half. `wings`: opened. Then what the air does."""
        total, count = np.zeros((len(self.points), 3)), np.zeros(len(self.points))
        half = math.radians(84) * body  # each half of the body hangs down from the middle crease
        open_ = -(math.radians(84 + 7)) * wings  # and the wings come back up, a little above the horizon
        for face, (_, _, moved) in zip(self.faces, self.pieces):
            p = np.concatenate([self.points[face], np.zeros((len(face), 1))], 1)
            for i in moved:
                _, line, side, hinge = FOLDS[i]
                p = _turn(p, line, hinge, math.pi * folds[i] * side)
            side = 1 if p[:, 0].mean() >= 0 else -1
            if folds[0] < 1:  # which half a piece belongs to never changes
                side = 1 if self.points[face][:, 0].mean() >= 0 else -1
            (ax, ay), (bx, by) = WING
            crease = ((side * ax, ay), (side * bx, by))
            edge = ax + (ay - p[:, 1]) * (bx - ax) / (ay - by)
            out = side * p[:, 0] - edge  # distance from the crease, on the wing
            if out.mean() > 0:
                reach = np.clip(out / 0.38, 0, None)
                p[:, 2] += (flex + side * twist * (0.6 - p[:, 1])) * reach**1.8 * 1.6
                p = _turn(p, crease, 0.0, -side * open_)
            p = _turn(p, ((0, 0), (0, 1)), 0.0, side * half)
            total[face] += p
            count[face] += 1
        out = total / count[:, None]
        out[:, 1] -= TAIL
        return out


def _turn(p, line, hinge, angle):
    """Turns points around a line of the plane z = hinge."""
    a = np.array([*line[0], hinge])
    u = np.array([line[1][0] - line[0][0], line[1][1] - line[0][1], 0.0])
    u /= np.linalg.norm(u)
    q = p - a
    c, s = math.cos(angle), math.sin(angle)
    return a + q * c + np.cross(u, q) * s + np.outer(q @ u, u) * (1 - c)


def folding(beat):
    """State of the folds at a beat of the film: folds itself at the start, comes undone at the end."""

    def ease(a, b):
        x = min(max((beat - a) / (b - a), 0), 1)
        return x * x * x * (x * (6 * x - 15) + 10)

    def both(a, b, c, d):
        return ease(a, b) * (1 - ease(c, d))

    corners = both(0.5, 1.45, 58.4, 59.2), both(0.75, 1.7, 58.2, 59.0)
    edges = both(1.75, 2.7, 57.7, 58.5), both(2.0, 2.95, 57.5, 58.3)
    # a small overshoot when the wings snap open
    wings = both(3.9, 4.9, 56.6, 57.3)
    bounce = math.exp(-3.2 * max(beat - 4.75, 0)) * math.sin(max(beat - 4.75, 0) * 9) * 0.05 if beat < 9 else 0
    return {"folds": (*corners, *edges), "body": both(2.9, 4.1, 56.9, 57.9), "wings": wings + bounce}
