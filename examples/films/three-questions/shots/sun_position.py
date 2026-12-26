"""Where the sun is: NOAA's formulas (Meeus, simplified), good to about 0.01 degree. No Blender in here."""

import math


def position(latitude, longitude, year, month, day, hour_utc):
    """Azimuth from true north, clockwise, and height above the horizon with refraction left out. Degrees."""
    if month <= 2:
        year, month = year - 1, month + 12
    a = year // 100
    julian = int(365.25 * (year + 4716)) + int(30.6001 * (month + 1)) + day + 2 - a + a // 4 - 1524.5 + hour_utc / 24
    t = (julian - 2451545) / 36525
    rad = math.radians
    sin, cos = (lambda x: math.sin(rad(x))), (lambda x: math.cos(rad(x)))
    mean = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
    anomaly = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    orbit = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    centre = sin(anomaly) * (1.914602 - t * (0.004817 + 0.000014 * t))
    centre += sin(2 * anomaly) * (0.019993 - 0.000101 * t) + sin(3 * anomaly) * 0.000289
    omega = 125.04 - 1934.136 * t
    apparent = mean + centre - 0.00569 - 0.00478 * sin(omega)
    tilt = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60 + 0.00256 * cos(omega)
    declination = math.asin(sin(tilt) * sin(apparent))
    y = math.tan(rad(tilt / 2)) ** 2
    minutes = 4 * math.degrees(
        y * sin(2 * mean) - 2 * orbit * sin(anomaly) + 4 * orbit * y * sin(anomaly) * cos(2 * mean)
        - 0.5 * y * y * sin(4 * mean) - 1.25 * orbit * orbit * sin(2 * anomaly)
    )
    angle = rad((hour_utc * 60 + minutes + 4 * longitude) / 4 - 180)
    place = rad(latitude)
    height = math.asin(math.sin(place) * math.sin(declination) + math.cos(place) * math.cos(declination) * math.cos(angle))
    azimuth = math.atan2(math.sin(angle), math.cos(angle) * math.sin(place) - math.tan(declination) * math.cos(place))
    return (math.degrees(azimuth) + 180) % 360, math.degrees(height)
