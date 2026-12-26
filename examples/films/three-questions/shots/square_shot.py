"""The square on 21 July. params: camera (Air or Walk), plan, clock = [from, to] hours, hold (seconds at the end where the clock stands still)."""

import math

import bpy
import place

from hf_scene import kit

DAY = 2026, 7, 21


def build(ctx):
    P, scene = ctx.params, ctx.scene
    place.make(ctx, P.get("plan", "today"))
    start, end = P["clock"]
    first, last = ctx.frame(0.4), ctx.end - round(P.get("hold", 0) * ctx.fps)
    hour = lambda f: start + (end - start) * min(max((f - first) / max(last - first, 1), 0), 1)  # noqa: E731
    frames = list(range(ctx.start - 20, ctx.end + 21)) if start != end else [ctx.start]
    place.sunlight(scene, DAY, hour, frames)
    if P["camera"] == "Air":
        camera = place.camera(scene, "Air", (*place.at(-50, -112), 96), (*place.at(-2, 15), 0), 40)
    else:
        camera = place.camera(scene, "Walk", (*place.at(29, 33), 1.65), (*place.at(-14, -8), 5.0), 24)
    if start != end:
        clock(ctx, camera, frames, hour)
    kit.light.gradient_sky(horizon="#D3E6F5", zenith="#4F8CCB", strength=0.9)
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.2


def clock(ctx, camera, frames, hour):
    """In the top right corner, in steps of ten minutes: the hour that the sun of this very frame has."""
    font = bpy.data.fonts.load(str(ctx.font("display")))
    dark, paper = kit.material.glow("#1D2329", 1.0, name="Clock"), kit.material.glow("#FFFFFF", 3.0, name="Clock card")
    said = [f"{int(m // 60):02d}:{int(m % 60):02d}" for m in (math.floor(hour(f) * 6 + 1e-6) * 10 for f in frames)]
    half = 18 / camera.data.lens
    right, top, wide, high, r = (1 - 2 * 44 / 1920) * half, (1 / ctx.aspect - 2 * 44 / 1920) * half, 0.63 * half, 0.2125 * half, 0.025 * half
    corners = [(right - r, top - r, 0), (right - wide + r, top - r, 90), (right - wide + r, top - high + r, 180), (right - r, top - high + r, 270)]
    outline = [(x + r * math.cos(math.radians(a + k * 10)), y + r * math.sin(math.radians(a + k * 10)), -1.002) for x, y, a in corners for k in range(10)]
    card = place.link("Clock card", outline, [tuple(range(40))], paper)
    card.parent = camera
    card.visible_shadow = card.visible_diffuse = card.visible_glossy = False
    for words in dict.fromkeys(said):
        curve = bpy.data.curves.new(words, "FONT")
        curve.body, curve.font, curve.size, curve.align_x, curve.align_y = words, font, 0.30 * half, "RIGHT", "TOP"
        curve.materials.append(dark)
        obj = bpy.data.objects.new(words, curve)
        obj.parent, obj.location = camera, ((1 - 2 * 76 / 1920) * half, (1 / ctx.aspect - 2 * 26 / 1920) * half, -1)
        obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
        ctx.scene.collection.objects.link(obj)
        before = None
        for f, word in zip(frames, said):
            if (word != words) != before:
                before = obj.hide_render = word != words
                obj.keyframe_insert("hide_render", frame=f)
