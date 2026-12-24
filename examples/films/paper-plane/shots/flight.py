"""One flight for the whole film.

Everything that ties the plane to the camera (bank, climb, wing flex, where the camera stands around the plane, lens) is a
function of the FILM time in beats and knows nothing about shots. A shot only chooses how fast its world goes by. So on both
sides of a cut the plane has the same place, size and attitude in the picture: every cut is a match cut, whatever the world.

    flight = Flight("canyon", fps=24)
    flight.position(frame), flight.rotation(frame), flight.camera(frame)     # frame 101 is the first of the shot

Pure numpy: runs without Blender (tools/wire.py draws the film as a wire animatic in seconds).
"""

import math

import numpy as np

BPM = 90
BEAT = 60 / BPM  # seconds; 16 frames at 24 fps
STEP = BEAT / 64  # the flight is integrated in steps of a quarter of a frame
ORDER = ["desk", "city", "canyon", "clockwork", "reef", "aurora", "home"]
BEATS = {"desk": 12, "city": 8, "canyon": 8, "clockwork": 8, "reef": 8, "aurora": 8, "home": 8}
START, _at = {}, 0
for _name in ORDER:
    START[_name] = _at
    _at += BEATS[_name]
TOTAL = _at
PAD = 6  # beats known before the film starts and after it ends (for transitions and motion blur)

# --- what the plane does: {beat: value}. Straight lines between the keys, then rounded, so nothing ever jerks.

BANK = {5: 0, 7: 0, 8: 16, 9.5: 20, 11: -6, 12: 4, 13: 14, 14.4: 42, 16.4: -48, 18: -10, 19.2: 16, 20.5: 6,
        21.8: -50, 23.8: 56, 25.6: 14, 27.2: 40, 28.3: 42, 29.8: 24, 31.6: 40, 33.6: 2, 35.4: 24, 36.5: 10,
        38.4: -34, 39.8: -16, 41.4: -40, 43: -24, 44.6: -8, 46.4: 14, 49.6: 20, 51.4: 24, 52.4: 26, 54: 30, 55.6: -5, 56.4: 0}  # fmt: skip
ROLL = {47: 0, 48.9: 360}  # the barrel roll under the aurora, on top of the bank
CLIMB = {6: 0, 7: 6, 9: 13, 10.6: 9, 12: 0, 13.4: -17, 15: -2, 17.4: 7, 19: 2, 20.4: -6, 21.8: -24, 23.6: 0, 25.6: 12,
         28: 0, 30: 9, 32: -9, 34: 6, 36: -4, 38: -16, 40: 0, 42.4: 22, 44: 32, 45: 30, 46.6: 3, 48: 6, 49.6: 0,
         51: -14, 52: -20, 53.4: -9, 55: -2, 56: 0}  # fmt: skip
NOSE = {5.2: 0, 5.8: 9, 6.4: 10, 7.4: 0, 45: 0, 54: 0, 55.2: 13, 56.4: 6, 57: 0}  # pitch on top of the climb: launch and flare
GUST = {5: 0, 6: 0.5, 9: 1, 12: 1.0, 16: 1.5, 20: 0.9, 23: 1.5, 28: 1.0, 33: 0.9, 36: 0.5, 40: 0.35, 44: 0.8, 48: 1.2,
        52: 1.0, 55: 0.7, 57: 0}  # fmt: skip
HOVER = {2.6: 0, 4.6: 1.15, 56.2: 1.15, 58.6: 0}  # height above the desk while the sheet folds itself

# --- where the camera is around the plane

AZIMUTH = {0: 40, 3: 34, 6: 28, 8: 26, 10: 22, 12: 12, 14.6: 30, 16.8: -38, 18.6: -16, 20: 14, 21.0: 0, 22.0: -30, 24: 48,
           26: 92, 28: 84, 30.5: 112, 33: 66, 36: 40, 38.6: -24, 41.5: -66, 44: -30, 46.5: 26, 50: 32, 52: 24, 54: 24, 57: 34, 60: 40}  # fmt: skip
HEIGHT = {0: 50, 2: 46, 4: 27, 6: 17, 8: 17, 12: 19, 13.4: 33, 15: 22, 16.5: 13, 18.5: 20, 20: 22, 21.8: 33, 23.6: 20, 26: 9, 28: 10,
          30: 10, 33: 19, 36: 19, 38.2: 38, 40: 14, 41.4: -14, 42.6: -18, 44.2: 4, 47: 13, 49: 14, 50.2: 20, 51.8: 38, 53.4: 30, 55: 24, 57: 36,
          59.4: 50}  # fmt: skip  (in a dive the camera climbs, or the plane would be seen edge-on)
DISTANCE = {0: 3.7, 4: 3.4, 6: 3.0, 7: 3.6, 9: 2.9, 12: 2.9, 14: 3.3, 17: 2.5, 20: 2.9, 22: 3.5, 24.6: 3.0, 27: 2.6,
            28.4: 2.8, 31: 3.4, 34: 2.9, 36: 2.9, 39: 3.1, 42: 2.6, 44: 2.9, 46: 3.4, 48: 4.4, 50: 3.7, 52: 3.0, 55: 3.1,
            57: 3.4, 60: 3.7}  # fmt: skip
LENS = {0: 42, 5: 38, 7: 30, 12: 28, 20: 26, 26: 30, 30: 34, 36: 32, 44: 28, 49: 26, 52: 30, 57: 40, 60: 42}
RIGHT = {0: 0, 6: -0.04, 9: 0.06, 12: 0.0, 16: 0.10, 20: 0.0, 23: -0.10, 26: -0.06, 30: 0.08, 33: -0.08, 38: 0.0, 41: 0.12,
         44: 0, 47: -0.12, 50: -0.06, 52: 0, 56: 0, 60: 0}  # fmt: skip
UP = {0: 0, 5: 0.0, 8: -0.10, 12: -0.14, 14: -0.17, 16.5: -0.05, 19: -0.21, 22: -0.22, 23.6: -0.10, 25: -0.16, 28: -0.05, 32: -0.10, 36: -0.06, 40: 0.0, 42: 0.12, 44: 0.0, 47: -0.29,
      50: -0.29, 52: -0.12, 55: 0, 60: 0}  # fmt: skip

# --- how fast the world goes by (plane lengths per 1.4 s, about), and how hard it turns at full bank (degrees per second)

SPEED = {
    "desk": {5.8: 0, 6.1: -0.25, 6.6: 2.6, 8: 4.6, 12: 6.4},
    "city": {12: 15, 16: 19, 20: 24},
    "canyon": {20: 24, 22.5: 30, 26: 22, 28: 22},
    "clockwork": {28: 6.5, 31: 5, 34: 5.5, 36: 7},
    "reef": {36: 7, 40: 5, 44: 9},
    "aurora": {44: 16, 47: 14, 52: 18},
    "home": {52: 8.0, 53.4: 6.0, 55: 2.6, 56.3: 0.25, 57: 0},
}
TREMBLE = {0: 0.10, 6: 0.10, 8: 0.3, 13: 0.55, 27: 0.65, 29: 0.32, 42: 0.32, 45: 0.52, 51: 0.55, 53: 0.36, 57: 0.10}  # hand-held camera, degrees
TURN = {"desk": 50, "city": 34, "canyon": 46, "clockwork": 40, "reef": 48, "aurora": 30, "home": 92}


def _curve(keys, soft=0.42):
    """Samples of a curve over the whole film: straight between the keys, then blurred over `soft` beats."""
    beats = np.arange(-PAD, TOTAL + PAD, STEP / BEAT)
    values = np.interp(beats, list(keys), list(keys.values()))
    width = soft / (STEP / BEAT)
    reach = int(width * 3)
    bell = np.exp(-0.5 * (np.arange(-reach, reach + 1) / width) ** 2)
    padded = np.pad(values, reach, mode="edge")
    return np.convolve(padded, bell / bell.sum(), mode="valid")


def _wander(seed, rates=((0.7, 1.0), (1.6, 0.55), (3.1, 0.32), (5.6, 0.16))):
    """Smooth noise, -1..1 or so: the air."""
    t = np.arange(-PAD, TOTAL + PAD, STEP / BEAT) * BEAT
    phase = [math.sin(seed * 91.7 + i * 47.3) * 43758.5 % 1 * 2 * math.pi for i in range(len(rates))]
    return sum(a * np.sin(2 * math.pi * f * t + p) for (f, a), p in zip(rates, phase)) / 1.4


def _lag(values, seconds):
    """What a heavy camera makes of a direction: it follows late and softly (two low-pass filters in a row)."""
    out, share = values, STEP / (seconds / 2)
    for _ in range(2):
        state, follow = out[0], np.empty_like(out)
        for i, v in enumerate(out):
            state += (v - state) * share
            follow[i] = state
        out = follow
    return out


class Flight:
    def __init__(self, shot, fps=24, first=101):
        self.shot, self.fps, self.first = shot, fps, first
        gust = _curve(GUST)
        still = _curve({4.4: 0, 6.4: 1, 55.6: 1, 57: 0}, 0.3)
        self.bank = _curve(BANK) + _curve(ROLL, 0.3) + 4.0 * gust * _wander(1)
        self.climb = _curve(CLIMB)
        self.nose = self.climb + _curve(NOSE, 0.25) + 2.2 * gust * _wander(2)
        self.yaw = 2.2 * gust * _wander(3)
        self.flex = still * (0.018 + 0.05 * np.abs(np.sin(np.radians(_curve(BANK)))) + 0.022 * gust * _wander(4))
        self.twist = still * 0.02 * gust * _wander(5, ((2.2, 1), (4.7, 0.8), (7.9, 0.5)))
        speed = np.maximum(_curve(SPEED[shot], 0.3), -1)
        # heading: a coordinated turn. Positive bank = right wing down = clockwise seen from above
        rate = -TURN[shot] * np.sin(np.radians(_curve(BANK)))
        heading = np.cumsum(rate) * STEP
        anchor = self._index(TOTAL if shot == "home" else START[shot])  # the last shot is anchored where it lands
        heading -= heading[anchor]
        self.heading = heading
        a, c = np.radians(heading), np.radians(self.climb)
        velocity = np.stack([-np.sin(a) * np.cos(c), np.cos(a) * np.cos(c), np.sin(c)], 1) * speed[:, None]
        place = np.cumsum(velocity, 0) * STEP
        self.place = place - place[anchor]
        if shot in ("desk", "home"):
            self.place[:, 2] += _curve(HOVER, 0.35)
        self.speed = speed
        self.look = heading - _TRAIL  # the camera trails behind the turn, by the same angle on both sides of a cut
        if shot == "home":
            self.look -= self.look[anchor]
        self.azimuth, self.height = _curve(AZIMUTH, 0.7), _curve(HEIGHT, 0.6)
        self.distance, self.lens = _curve(DISTANCE, 0.6), _curve(LENS, 0.7)
        self.right, self.up = _curve(RIGHT, 0.7), _curve(UP, 0.7)
        self.shake = [_wander(s, ((0.35, 1), (0.9, 0.5), (2.3, 0.18), (5.1, 0.08))) for s in (11, 12, 13)]
        self.tremble = _curve(TREMBLE, 0.5)

    def _index(self, beat):
        return int(round((beat + PAD) * BEAT / STEP))

    def beat(self, frame):
        """Film time in beats of a scene frame."""
        return START[self.shot] + (frame - self.first) / self.fps / BEAT

    def _at(self, values, frame):
        x = (self.beat(frame) + PAD) * BEAT / STEP
        i = min(max(int(x), 0), len(values) - 2)
        return values[i] + (values[i + 1] - values[i]) * (x - i)

    def position(self, frame):
        return self._at(self.place, frame)

    def rotation(self, frame):
        """3x3 matrix of the plane: X = right wing, Y = nose, Z = up."""
        h, n, b = (math.radians(self._at(v, frame)) for v in (self.heading + self.yaw, self.nose, self.bank))
        return _rz(h) @ _rx(n) @ _ry(b)

    def shape(self, frame):
        """(flex, twist) of the wings."""
        return self._at(self.flex, frame), self._at(self.twist, frame)

    def camera(self, frame):
        """(position, 3x3 matrix with columns right, up, back; lens in mm)."""
        get = lambda v: float(self._at(v, frame))  # noqa: E731
        plane, lens = self.position(frame), get(self.lens)
        turn, lift = math.radians(get(self.look) + get(self.azimuth)), math.radians(get(self.height))
        away = np.array([math.sin(turn) * math.cos(lift), -math.cos(turn) * math.cos(lift), math.sin(lift)])
        eye = plane + away * get(self.distance)
        back = away
        right = np.array([math.cos(turn), math.sin(turn), 0.0])
        frame_of = np.stack([right, np.cross(back, right), back], 1)
        width = 36 / lens
        trembling = get(self.tremble)
        pan = math.atan(get(self.right) * width) + math.radians(trembling * get(self.shake[0]))
        tilt = -math.atan(get(self.up) * width * 9 / 16) + math.radians(trembling * get(self.shake[1]))
        lean = math.radians(0.16 * get(_BANKED) + trembling * get(self.shake[2]))
        return eye, frame_of @ _ry(pan) @ _rx(tilt) @ _rz(-lean), lens

    def path(self, before=0.0, after=0.0, step=0.05):
        """Points of the flight during the shot (and `before`, `after` beats around it): what a world is built around."""
        beats = np.arange(START[self.shot] - before, START[self.shot] + BEATS[self.shot] + after, step)
        return np.array([self.place[self._index(b)] for b in beats]), beats

    def at_beat(self, beat):
        """Scene frame of a film beat."""
        return self.first + (beat - START[self.shot]) * BEAT * self.fps


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


_BANKED = _curve(BANK, 0.8)
_turning = np.cumsum(-_curve({b: TURN[n] for n in ORDER for b in (START[n] + 0.5, START[n] + BEATS[n] - 0.5)}) * np.sin(np.radians(_curve(BANK)))) * STEP
_TRAIL = _turning - _lag(_turning, 0.55)
