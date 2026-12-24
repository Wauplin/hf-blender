# ruff: noqa: B023
"""When and where everything happens, in seconds of the film and units of the board. Every shot reads it, so that the
camera, the paper boat and the strip run through the cuts without a jump."""

# Start of each shot. 100 bpm: a beat is 0.6 s, 18 frames. film.toml holds the same lengths in beats (tools/check.py compares).
STARTS = {"write": 0.0, "price": 5.4, "fleet": 10.8, "film": 16.2, "bill": 21.0, "change": 27.6, "loop": 32.4}
END = 39.0
SPEECH = {"write": 0.5, "price": 5.9, "fleet": 11.0, "film": 16.6, "bill": 21.3, "change": 28.1, "loop": 33.6}

# Six places on one board, a closed loop: three above, three below, read clockwise.
PLACES = {"write": (0, 0), "price": (16, 0), "fleet": (32, 0), "film": (32, -16), "bill": (16, -16), "change": (0, -16)}
RAIL = 2.25  # the strip runs this far in front of the places
LEFT, RIGHT = -7.2, 39.2  # and turns here

# Camera: time, what it looks at, distance, angle around the subject, height angle (degrees).
CAMERA = [
    (0.0, (-0.3, 0.1, 1.0), 12.6, -9, 38),
    (1.9, (0.0, 0.1, 1.0), 14.6, -5, 40),
    (4.5, (0.2, 0.1, 1.0), 15.2, 1, 40),
    (6.3, (15.9, 0.3, 1.5), 18.4, -5, 38),
    (10.1, (16.1, 0.3, 1.55), 17.6, 3, 37),
    (11.7, (31.8, 0.3, 1.0), 16.8, -7, 41),
    (15.5, (32.0, 0.1, 0.9), 16.4, 4, 42),
    (17.3, (32.1, -15.8, 1.1), 16.6, 5, 41),
    (20.2, (31.9, -15.8, 1.1), 16.0, -3, 40),
    (21.9, (13.9, -15.7, 1.3), 10.6, -6, 34),
    (23.4, (14.0, -15.7, 1.3), 10.4, -3, 34),
    (25.0, (16.0, -15.6, 1.2), 16.6, 2, 37),
    (26.8, (16.0, -15.6, 1.2), 16.4, 5, 38),
    (28.5, (0.0, -15.5, 1.1), 17.0, -4, 42),
    (31.8, (0.0, -15.5, 1.0), 16.2, 3, 42),
    (34.4, (16.0, -9.0, 0.0), 71.0, -2, 57),
    (39.0, (16.0, -9.0, 0.0), 68.0, 1, 59),
]

# The paper boat goes from place to place just ahead of the camera: time, distance along the rail from `write`.
_TOP, _SIDE = RIGHT, 16.0
BOAT = [(0.0, -3.0), (4.4, 4.6), (6.4, 19.8), (9.9, 20.8), (11.9, 35.6), (15.0, 36.6), (17.4, _TOP + _SIDE + 1.6),
        (20.0, _TOP + _SIDE + 4.0), (22.0, _TOP + _SIDE + 25.0), (26.6, _TOP + _SIDE + 27.6), (28.6, _TOP + _SIDE + 41.6),
        (31.6, _TOP + _SIDE + 43.4), (39.0, _TOP + _SIDE + 52.0)]  # fmt: skip

# How far the strip of finished frames has run out of the bucket, in units.
STRIP = [(17.3, 0.0), (18.6, 3.2), (20.6, 12.0), (22.0, 27.0), (26.8, 32.0), (28.6, 46.0), (32.4, 50.0), (39.0, 60.0)]

FRAMES, SAMPLED = 120, (0, 30, 60, 89, 119)  # the measured run: 120 frames, 5 of them sampled, first and last included
WORK = (11.6, 15.9)  # the five machines make the other 115
FLIGHT = 1.7  # seconds from a machine to the bucket


def curve(keys, t):
    """Monotone cubic through (time, value or tuple) keys: smooth speed and no overshoot."""
    times = [k[0] for k in keys]
    if t <= times[0]:
        return keys[0][1]
    if t >= times[-1]:
        return keys[-1][1]
    i = next(k for k in range(len(times) - 1) if t <= times[k + 1])
    many = hasattr(keys[0][1], "__len__")
    out = []
    for c in range(len(keys[0][1]) if many else 1):
        v = [k[1][c] if many else k[1] for k in keys]
        step = [b - a for a, b in zip(times, times[1:])]
        rise = [(b - a) / h for a, b, h in zip(v, v[1:], step)]

        def slope(k):
            if k in (0, len(v) - 1):
                return rise[0] if k == 0 else rise[-1]
            a, b = rise[k - 1], rise[k]
            if a * b <= 0:
                return 0.0
            w1, w2 = 2 * step[k] + step[k - 1], step[k] + 2 * step[k - 1]
            return (w1 + w2) / (w1 / a + w2 / b)

        h, x = step[i], (t - times[i]) / step[i]
        out.append(
            v[i] * (1 + 2 * x) * (1 - x) ** 2
            + slope(i) * h * x * (1 - x) ** 2
            + v[i + 1] * x * x * (3 - 2 * x)
            + slope(i + 1) * h * x * x * (x - 1)
        )
    return tuple(out) if many else out[0]


def made(k):
    """(machine, second at which it is done) of the k-th of the 115 frames that the fleet renders: 23 each, in turn."""
    return k % 5, WORK[0] + (WORK[1] - WORK[0]) * (k + 1) / 115
