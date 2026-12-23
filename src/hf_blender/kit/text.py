"""3D text. For flat titles and captions prefer the overlays of film.toml: they need no render.

    title = text.add("HELLO", size=1.2, depth=0.15, font="/path/font.ttf")
    letters = text.letters("HELLO", size=1.2)     # one object per letter, ready for `reveal`
"""

import math

import bpy


def add(body, size=1.0, depth=0.12, bevel=0.012, font=None, align="CENTER", standing=True, location=(0, 0, 0), spacing=1.0):
    """A text object facing -Y (standing) or up. The baseline is at `location`."""
    curve = bpy.data.curves.new(body[:24] or "Text", "FONT")
    curve.body, curve.size = body, size
    curve.align_x, curve.space_character = align, spacing
    curve.extrude, curve.bevel_depth, curve.bevel_resolution = depth * size / 2, bevel * size, 3
    curve.offset = -bevel * size * 0.6  # the bevel grows outwards: keep the weight of the font
    curve.resolution_u = 16
    if font:
        curve.font = bpy.data.fonts.load(str(font), check_existing=True)
    obj = bpy.data.objects.new(curve.name, curve)
    obj.location = location
    if standing:
        obj.rotation_euler = (math.pi / 2, 0, 0)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def width(body, size=1.0, font=None, spacing=1.0):
    """Width of a line of text in scene units."""
    probe = add(body, size, 0, 0, font, "LEFT", False, spacing=spacing)
    bpy.context.view_layer.update()
    corners = [corner[0] for corner in probe.bound_box]
    curve = probe.data
    bpy.data.objects.remove(probe)
    bpy.data.curves.remove(curve)
    return max(corners) - min(corners)


def letters(body, size=1.0, depth=0.12, bevel=0.012, font=None, location=(0, 0, 0), spacing=1.0):
    """One standing object per letter, placed with the spacing and kerning of the whole word, centred on `location`."""
    measure = lambda s: width(s, size, font, spacing)  # noqa: E731
    total, objects = measure(body), []
    for i, letter in enumerate(body):
        if letter.isspace():
            continue
        # The ink of a prefix ends where its last letter ends, so this is the left edge of the letter.
        left = measure(body[: i + 1]) - measure(letter)
        obj = add(letter, size, depth, bevel, font, "LEFT")
        bpy.context.view_layer.update()
        ink = min(corner[0] for corner in obj.bound_box)
        obj.location = (location[0] - total / 2 + left - ink, location[1], location[2])
        objects.append(obj)
    return objects
