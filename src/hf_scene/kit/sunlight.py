"""The sun of a real place, day and hour, as a lamp. For shadows that can be checked.

sunlight.sun(48.8674, 2.3637, "2026-07-21 15:00", "Europe/Paris", north=0.46)
sunlight.sun(48.8674, 2.3637, "2026-07-21 08:00", "Europe/Paris", until="2026-07-21 20:00", frames=(1, 145))

NOAA's formulas (after Meeus), within 0.01 degree of JPL Horizons on the dates of tests/test_sunlight.py, 1950 to 2050. Refraction is left out: it lifts
a sun on the horizon by half a degree, and less than 0.1 degree above 10. The land around (hills, houses) is yours to build.
"""

import math
from datetime import datetime, timedelta, timezone

DISC = 0.53  # degrees: what makes the edge of a long shadow soft


def moment(when, zone=None):
    """"2026-07-21 15:00" on the clocks of "Europe/Paris", summer time included. Or with its offset: "2026-07-21 15:00+02:00"."""
    time = when if isinstance(when, datetime) else datetime.fromisoformat(when)
    if time.tzinfo:
        return time
    if not zone:
        raise ValueError(f'{when}: on which clock? Add a zone, "Europe/Paris", or an offset, "{when}+02:00": an hour turns the sun by 15 degrees')
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        return time.replace(tzinfo=ZoneInfo(zone))
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError(f'no time zone {zone!r} here ({error}): give the offset with the hour, "{when}+02:00"') from None


def position(latitude, longitude, when, zone=None):
    """(azimuth, height) of the centre of the sun, in degrees: azimuth clockwise from true north, height above a flat horizon."""
    utc = moment(when, zone).astimezone(timezone.utc)
    days = (utc - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400
    t = days / 36525
    sin, cos = (lambda x: math.sin(math.radians(x))), (lambda x: math.cos(math.radians(x)))
    mean = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
    anomaly = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    orbit = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    centre = sin(anomaly) * (1.914602 - t * (0.004817 + 0.000014 * t)) + sin(2 * anomaly) * (0.019993 - 0.000101 * t) + sin(3 * anomaly) * 0.000289
    omega = 125.04 - 1934.136 * t
    apparent = mean + centre - 0.00569 - 0.00478 * sin(omega)
    tilt = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60 + 0.00256 * cos(omega)
    declination = math.asin(sin(tilt) * sin(apparent))
    y = math.tan(math.radians(tilt / 2)) ** 2
    minutes = 4 * math.degrees(  # what a sundial is ahead of a clock
        y * sin(2 * mean) - 2 * orbit * sin(anomaly) + 4 * orbit * y * sin(anomaly) * cos(2 * mean)
        - 0.5 * y * y * sin(4 * mean) - 1.25 * orbit * orbit * sin(2 * anomaly))
    clock = utc.hour * 60 + utc.minute + utc.second / 60
    angle, place = math.radians((clock + minutes + 4 * longitude) / 4 - 180), math.radians(latitude)
    height = math.asin(math.sin(place) * math.sin(declination) + math.cos(place) * math.cos(declination) * math.cos(angle))
    azimuth = math.atan2(math.sin(angle), math.cos(angle) * math.sin(place) - math.tan(declination) * math.cos(place))
    return (math.degrees(azimuth) + 180) % 360, math.degrees(height)


def sun(latitude, longitude, when, zone=None, north=0.0, until=None, frames=None, strength=4.0, color=(1, 0.96, 0.9), name="Sun"):
    """The lamp. `north`: how far true north is from +Y, in degrees clockwise seen from above (0: +Y is north, +X is east).

    With `until`, the sun moves from `when` to `until` over `frames`, (first, last). Below the horizon it is off.
    The record (`kit.record`) gets where the sun should be, and where the lamp really shines from."""
    import bpy

    if until and not frames:  # the range of the scene is only set once build(ctx) is over: it would be another one
        raise ValueError("sunlight.sun(until=...): over which frames? Add frames=(ctx.frame_start, ctx.frame_end)")
    scene, start = bpy.context.scene, moment(when, zone)
    data = bpy.data.lights.new(name, "SUN")
    data.energy, data.color, data.angle = strength, color, math.radians(DISC)
    lamp = bpy.data.objects.new(name, data)
    lamp.rotation_mode = "QUATERNION"
    scene.collection.objects.link(lamp)
    first, last = frames or (scene.frame_start, scene.frame_start)
    end = moment(until, zone) if until else start

    def at(frame):
        return start + (end - start) * min(1, max(0, (frame - first) / max(1, last - first))) if until else start

    before = None
    for frame in range(first, last + 1) if until else [first]:
        azimuth, height = position(latitude, longitude, at(frame))
        turned = _toward(azimuth + north, height).to_track_quat("Z", "Y")
        if before:
            turned.make_compatible(before)
        lamp.rotation_quaternion = before = turned
        data.energy = strength if height > 0 else 0.0
        if until:
            lamp.keyframe_insert("rotation_quaternion", frame=frame)
            data.keyframe_insert("energy", frame=frame)
    bpy.context.view_layer.update()
    _write_down(lamp, north, lambda: position(latitude, longitude, at(scene.frame_current)), at, bool(until), f"{latitude:g}, {longitude:g}")
    return lamp


def direction(lamp):
    """Towards the sun, from what the lamp really is now: a unit vector of the scene."""
    from mathutils import Vector

    return (lamp.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()


def _toward(azimuth, height):
    from mathutils import Vector

    turn, up = math.radians(azimuth), math.radians(height)
    return Vector((math.sin(turn) * math.cos(up), math.cos(turn) * math.cos(up), math.sin(up)))


def _write_down(lamp, north, wanted, at, moves, place):
    try:
        from . import record
    except ImportError:  # this file was copied alone
        return
    import bpy

    def shines():
        way = direction(lamp)
        return (math.degrees(math.atan2(way.x, way.y)) - north) % 360, math.degrees(math.asin(way.z))

    def clock():
        time = at(bpy.context.scene.frame_current) + timedelta(seconds=30)
        return f"{time.day} {time:%B %H:%M}"

    when = "at the local time of the picture" if moves else f"{at(0):%Y-%m-%d %H:%M %z}"
    record.given(f"{lamp.name}: azimuth, height", wanted, f"computed for {place}, {when}", built=shines, unit="°", tolerance=0.1)
    if moves:
        record.answer("local time", clock, unit="", live=True)
