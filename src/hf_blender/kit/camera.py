"""Camera moves as smooth functions of time, layered on one rig and baked to one key per frame.

    rig = camera.Rig(target=(0, 0, 1), lens=50, frames=(101, 220))
    rig.orbit(radius=7, start=-35, end=25, height=2.2)
    rig.push_in(0.2)
    rig.handheld(0.4)
    rig.focus((0, 0, 1), fstop=2.8)
    rig.bake()

Order of the calls does not matter, except that the last base move (orbit, dolly, follow) wins. Every curve is smooth in
position and speed, and goes on at its last speed outside of `frames`, so that a transition never shows a camera at rest.
"""

import math

import bpy
from mathutils import Matrix, Quaternion, Vector

HANDLE = 60  # frames baked before and after the shot


def _smooth(x):
    return x * x * (3 - 2 * x)


EASES = {
    "linear": lambda x: x,
    "glide": lambda x: 0.65 * x + 0.35 * _smooth(x),
    "smooth": _smooth,
    "smoother": lambda x: x**3 * (x * (6 * x - 15) + 10),
    "out": lambda x: 1 - (1 - x) ** 3,
    "in": lambda x: x**3,
}


def _eased(ease, u):
    """The easing at u; beyond 0..1 it continues in a straight line at the speed it had."""
    curve = EASES[ease] if isinstance(ease, str) else ease
    if u < 0:
        return curve(0.0) + u * (curve(1e-4) - curve(0.0)) / 1e-4
    if u > 1:
        return curve(1.0) + (u - 1) * (curve(1.0) - curve(1 - 1e-4)) / 1e-4
    return curve(u)


class Rig:
    def __init__(self, target=(0, 0, 0), lens=50.0, frames=None, scene=None, name="Camera", active=True):
        """`target` is what the camera looks at: a point, an object (followed when it moves) or a function of the frame."""
        self.scene = scene or bpy.context.scene
        self.frames = frames or (self.scene.frame_start, self.scene.frame_end)
        data = bpy.data.cameras.new(name)
        data.lens = lens
        self.object = bpy.data.objects.new(name, data)
        self.scene.collection.objects.link(self.object)
        if active:
            self.scene.camera = self.object
        self._target = _point(target)
        self._position = lambda u: Vector((0, -8, 2))
        self._remap = lambda u: u
        self._lens = lambda u: lens
        self._closer = lambda u: 0.0
        self._roll = lambda u: 0.0
        self._shake = None
        self._focus = None

    # --- where the camera is

    def orbit(self, radius, start=-30.0, end=30.0, height=1.5, height_to=None, radius_to=None, ease="glide"):
        """Turns around the target. Angles in degrees, 0 is in front (-Y); height is above the target."""
        height_to = height if height_to is None else height_to
        radius_to = radius if radius_to is None else radius_to

        def position(u):
            x = _eased(ease, u)
            angle = math.radians(start + (end - start) * x)
            r = radius + (radius_to - radius) * x
            z = height + (height_to - height) * x
            return self._target(self._frame(u)) + Vector((math.sin(angle) * r, -math.cos(angle) * r, z))

        self._position = position
        return self

    def dolly(self, start, end, ease="glide"):
        """Moves in a straight line between two points."""
        a, b = Vector(start), Vector(end)
        self._position = lambda u: a + (b - a) * _eased(ease, u)
        return self

    def crane(self, base, low, high, ease="smoother"):
        """Rises (or sinks) above the point `base` while it keeps looking at the target."""
        x, y = base[0], base[1]
        return self.dolly((x, y, low), (x, y, high), ease)

    def follow(self, points, ease="glide"):
        """Flies through the points along a natural cubic spline: no kink, not even in acceleration."""
        spline = _Spline([Vector(p) for p in points])
        self._position = lambda u: spline.at(_eased(ease, u))
        return self

    def push_in(self, amount=0.2, ease="glide"):
        """Comes closer to the target by this share of the distance; negative pulls out. Adds to the base move."""
        self._closer = lambda u: amount * _eased(ease, u)
        return self

    # --- how it moves and looks

    def look_at(self, *targets, ease="smoother"):
        """Looks at one target, or from the first to the last through the others."""
        points = [_point(t) for t in targets]

        def target(frame):
            place = min(max(_eased(ease, self._u(frame)), 0.0), 1.0) * (len(points) - 1)
            i = min(int(place), len(points) - 2)
            a, b = points[i](frame), points[i + 1](frame)
            return a + (b - a) * (place - i)

        self._target = target if len(points) > 1 else points[0]
        return self

    def zoom(self, start, end, ease="smooth"):
        self._lens = lambda u: start + (end - start) * _eased(ease, min(max(u, 0), 1))
        return self

    def roll(self, start, end=None, ease="glide"):
        end = start if end is None else end
        self._roll = lambda u: math.radians(start + (end - start) * _eased(ease, u))
        return self

    def handheld(self, amount=0.4, speed=1.0, seed=0):
        """The breathing of an operator: slow drifts of rotation and position. 0.2 is calm, 1 is nervous."""
        fps = self.scene.render.fps
        phases = [math.sin(127.1 * (seed * 7 + i) + 311.7) * 43758.5453 % 1 * 2 * math.pi for i in range(24)]

        def wave(t, axis):  # sums of sines never repeat visibly and are smooth at every order
            return sum(
                strength * math.sin(2 * math.pi * hertz * speed * t + phases[axis * 4 + i])
                for i, (hertz, strength) in enumerate(((0.23, 1.0), (0.61, 0.45), (1.37, 0.16), (2.9, 0.04)))
            )

        self._shake = lambda frame: [
            wave(frame / fps, axis) * amount * (0.0045 if axis < 3 else 0.012) for axis in range(6)
        ]
        return self

    def speed(self, points):
        """Speed ramp over the same path: [(moment 0..1, relative speed), ...], for example fast, slow on the hero, fast:
        [(0, 3), (0.35, 0.4), (0.65, 0.4), (1, 3)]."""
        points = sorted(points)
        steps = 400

        def velocity(u):
            if u <= points[0][0]:
                return points[0][1]
            for (a, va), (b, vb) in zip(points, points[1:]):
                if u <= b:
                    return va + (vb - va) * _smooth((u - a) / max(b - a, 1e-6))
            return points[-1][1]

        total, sums = 0.0, [0.0]
        for i in range(steps):
            total += velocity((i + 0.5) / steps) / steps
            sums.append(total)

        def remap(u):
            if u <= 0:
                return u * velocity(0) / total
            if u >= 1:
                return 1 + (u - 1) * velocity(1) / total
            i = min(int(u * steps), steps - 1)
            return (sums[i] + (sums[i + 1] - sums[i]) * (u * steps - i)) / total

        self._remap = remap
        return self

    def focus(self, on=None, fstop=2.8, pull=None, ease="smoother", blades=7):
        """Depth of field on a point or object (default: the target).

        `pull` moves the focus: [(moment 0..1, point or object), ...].
        """
        dof = self.object.data.dof
        dof.use_dof, dof.aperture_fstop, dof.aperture_blades = True, fstop, blades
        stops = [(u, _point(p)) for u, p in pull] if pull else [(0.0, self._target if on is None else _point(on))]

        def distance(u, frame, eye, forward):
            depths = [(at, max((p(frame) - eye).dot(forward), 0.01)) for at, p in stops]
            if u <= depths[0][0]:
                return depths[0][1]
            for (a, da), (b, db) in zip(depths, depths[1:]):
                if u <= b:
                    return da + (db - da) * _eased(ease, (u - a) / max(b - a, 1e-6))
            return depths[-1][1]

        self._focus = distance
        return self

    def distance_for(self, width, height, margin=1.25):
        """How far the camera must be so that something of this size fits, in any aspect ratio of the render."""
        render = self.scene.render
        x, y = render.resolution_x, render.resolution_y
        sensor = 36.0 / (self.object.data.lens * max(x, y))  # Blender fits the sensor to the longest side
        return margin * max(width / (x * sensor), height / (y * sensor))

    # --- result

    def _u(self, frame):
        first, last = self.frames
        return (frame - first) / max(last - first, 1)

    def _frame(self, u):
        first, last = self.frames
        return first + u * (last - first)

    def pose(self, frame):
        """(position, rotation as a quaternion, lens, focus distance or None) at a frame."""
        plain = self._u(frame)
        u = self._remap(plain)
        target = self._target(frame)
        eye = Vector(self._position(u))
        eye = eye + (target - eye) * self._closer(u)
        forward = target - eye
        if forward.length < 1e-6:
            forward = Vector((0, 1, 0))
        rotation = forward.to_track_quat("-Z", "Y") @ Quaternion((0, 0, 1), self._roll(u))
        if self._shake:
            *turn, dx, dy, dz = self._shake(frame)
            for axis, angle in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), turn):
                rotation = rotation @ Quaternion(axis, angle)
            eye = eye + Vector((dx, dy, dz)) * forward.length * 0.12
        focus = self._focus(plain, frame, eye, forward.normalized()) if self._focus else None
        return eye, rotation, self._lens(u), focus

    def bake(self):
        """Writes the keys and returns the camera object."""
        frames = list(range(max(self.frames[0] - HANDLE, 0), self.frames[1] + HANDLE + 1))
        poses = [self.pose(f) for f in frames]
        rotations = [poses[0][1]]
        for _, rotation, _, _ in poses[1:]:  # q and -q are the same rotation: keep the one that is near
            rotations.append(-rotation if rotation.dot(rotations[-1]) < 0 else rotation)
        self.object.rotation_mode = "QUATERNION"
        _bake(self.object, "location", frames, [p[0] for p in poses])
        _bake(self.object, "rotation_quaternion", frames, rotations)
        _bake(self.object.data, "lens", frames, [(p[2],) for p in poses])
        if self._focus:
            _bake(self.object.data, "dof.focus_distance", frames, [(p[3],) for p in poses])
        return self.object


def from_matrices(matrices, frames=None, lens=50.0, focus=None, fstop=2.8, scene=None, name="Camera", active=True):
    """A camera that takes the poses you computed: your own flight, tracked footage, motion data.

    `matrices` gives a 4x4 world matrix per frame (the camera looks along -Z, +Y is up): a function of the frame, or a
    list that starts at the first of `frames` = (first, last), by default the range of the scene. A function is also asked for
    the handles, the frames that a transition shows on both sides; a list holds still there, unless it is longer.
    `lens` (mm) and `focus` (distance) are numbers, or functions of the frame.
    """
    scene = scene or bpy.context.scene
    first, last = frames or (scene.frame_start, scene.frame_end)
    if callable(matrices):
        numbers = list(range(max(first - HANDLE, 0), last + HANDLE + 1))
        poses = [Matrix(matrices(frame)) for frame in numbers]
    else:
        poses = [Matrix([list(row) for row in matrix]) for matrix in matrices]
        numbers = list(range(first, first + len(poses)))
    data = bpy.data.cameras.new(name)
    camera = bpy.data.objects.new(name, data)
    scene.collection.objects.link(camera)
    if active:
        scene.camera = camera
    rotations = [poses[0].to_quaternion()]
    for pose in poses[1:]:  # q and -q are the same rotation: keep the one that is near
        rotation = pose.to_quaternion()
        rotations.append(-rotation if rotation.dot(rotations[-1]) < 0 else rotation)
    camera.rotation_mode = "QUATERNION"
    _bake(camera, "location", numbers, [pose.translation for pose in poses])
    _bake(camera, "rotation_quaternion", numbers, rotations)
    _bake(data, "lens", numbers, [(lens(frame) if callable(lens) else lens,) for frame in numbers])
    if focus is not None:
        data.dof.use_dof, data.dof.aperture_fstop = True, fstop
        _bake(data, "dof.focus_distance", numbers, [(focus(f) if callable(focus) else focus,) for f in numbers])
    return camera


class _Spline:
    """Natural cubic spline through points, by distance travelled so that the speed does not depend on their spacing."""

    def __init__(self, points):
        self.points = points
        knots = [0.0]
        for a, b in zip(points, points[1:]):
            knots.append(knots[-1] + max((b - a).length, 1e-6) ** 0.5)
        self.knots = knots
        n = len(points)
        self.bend = [Vector((0, 0, 0)) for _ in range(n)]  # second derivatives
        if n > 2:  # tridiagonal system
            steps = [b - a for a, b in zip(knots, knots[1:])]
            upper, right = [0.0] * n, [Vector((0, 0, 0))] * n
            for i in range(1, n - 1):
                slope = (points[i + 1] - points[i]) / steps[i] - (points[i] - points[i - 1]) / steps[i - 1]
                pivot = 2 * (steps[i - 1] + steps[i]) - steps[i - 1] * upper[i - 1]
                upper[i] = steps[i] / pivot
                right[i] = (6 * slope - right[i - 1] * steps[i - 1]) / pivot
            for i in range(n - 2, 0, -1):
                self.bend[i] = right[i] - self.bend[i + 1] * upper[i]
        samples = 400
        self.table = [0.0]
        previous = self._raw(0.0)
        for i in range(1, samples + 1):
            here = self._raw(knots[-1] * i / samples)
            self.table.append(self.table[-1] + (here - previous).length)
            previous = here

    def _raw(self, t):
        i = next((k for k in range(len(self.knots) - 2) if t <= self.knots[k + 1]), len(self.knots) - 2)
        h = self.knots[i + 1] - self.knots[i]
        a, b = (self.knots[i + 1] - t) / h, (t - self.knots[i]) / h
        curve = self.bend[i] * (a**3 - a) + self.bend[i + 1] * (b**3 - b)
        return self.points[i] * a + self.points[i + 1] * b + curve * (h * h / 6)

    def at(self, x):
        total, samples = self.table[-1], len(self.table) - 1
        if x < 0 or x > 1:  # straight on
            edge, inside = (0.0, 1e-3) if x < 0 else (1.0, 1 - 1e-3)
            return self.at(edge) + (self.at(edge) - self.at(inside)) * (abs(x - edge) / 1e-3)
        wanted = x * total
        i = next((k for k in range(samples) if self.table[k + 1] >= wanted), samples - 1)
        part = (wanted - self.table[i]) / max(self.table[i + 1] - self.table[i], 1e-9)
        return self._raw(self.knots[-1] * (i + part) / samples)


def _point(target):
    """Turns a point, an object or a function into a function of the frame."""
    if callable(target):
        return lambda frame: Vector(target(frame))
    if isinstance(target, bpy.types.Object):
        curves = _location_curves(target)
        if not curves:
            bpy.context.view_layer.update()
            place = target.matrix_world.translation.copy()
            return lambda frame: place
        base = target.location.copy()
        return lambda frame: Vector([curves[i].evaluate(frame) if i in curves else base[i] for i in range(3)])
    place = Vector(target)
    return lambda frame: place


def _location_curves(obj):
    from bpy_extras.anim_utils import action_get_channelbag_for_slot

    animation = obj.animation_data
    if not animation or not animation.action:
        return {}
    bag = action_get_channelbag_for_slot(animation.action, animation.action_slot)
    return {c.array_index: c for c in bag.fcurves if c.data_path == "location"} if bag else {}


def _bake(block, path, frames, values):
    """One linear key per frame, with the layered actions of Blender 5."""
    animation = block.animation_data or block.animation_data_create()
    if not animation.action:
        animation.action = bpy.data.actions.new(f"{block.name} action")
    for index in range(len(values[0])):
        fcurve = animation.action.fcurve_ensure_for_datablock(block, path, index=index)
        fcurve.keyframe_points.clear()
        fcurve.keyframe_points.add(len(frames))
        fcurve.keyframe_points.foreach_set("co", [x for f, v in zip(frames, values) for x in (f, v[index])])
        fcurve.keyframe_points.foreach_set("interpolation", [1] * len(frames))  # LINEAR
        fcurve.update()
