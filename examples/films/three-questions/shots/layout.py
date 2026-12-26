"""Where things are on the page with the five streets, and when each driver sees the child. No Blender in here: tools/write.py reads it too."""

VERSIONS = {
    "today": "Parked up to the crossing",
    "law": "5 m free, the French law",
    "ten": "10 m free",
    "built": "5 m free, wider pavement",
    "both": "10 m free, wider pavement",
}
WIDE, HIGH = 1920, 1080  # the page, in pixels of a 1080p picture
PANEL = 592, 333
FIRST, SPEED, OUT, IN = 53.0, 6.2, 1.6, 2.6  # metres to the crossing at the start, metres per second; the camera goes back from OUT to IN seconds


def corner(index):
    """Top left corner of a panel; index 5 is the empty place."""
    return 48 + (index % 3) * (PANEL[0] + 24), 128 + (index // 3) * (PANEL[1] + 122)


def first_seen(masks, version, vehicle="van"):
    """The distance at which half of the child is seen, from the count of pixels of examples/places/crossing (every 0.5 m, straight line between)."""
    far, seen = masks["distances"], masks["seen"][f"{version}-{vehicle}"]
    last = max(i for i, share in enumerate(seen) if share >= 0.5)
    if last + 1 == len(far):
        return far[last]
    return far[last] + (far[last + 1] - far[last]) * (seen[last] - 0.5) / (seen[last] - seen[last + 1])


def brake_here(street, speed="30"):
    """From the eye to the crossing: 1 s to react, the braking distance, and the bonnet before the eye."""
    return street["stopping"][speed] + street["eye"]["nose_ahead"]


def distance(seconds, street):
    return max(FIRST - SPEED * seconds, brake_here(street))


def moment(far):
    """Seconds after which the eye is `far` metres from the crossing."""
    return (FIRST - far) / SPEED
