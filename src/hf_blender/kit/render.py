"""Render setup: quality presets, colour management, motion blur.

render.quality("standard")
render.color("AgX", look="Medium High Contrast", exposure=0.2)
render.motion_blur(0.5)
"""

import bpy

# Cycles with adaptive sampling and OpenImageDenoise. `samples` is a ceiling: `noise` decides, pixel by pixel.
QUALITY = {
    "draft": {"samples": 32, "noise": 0.1, "bounces": 4, "glossy": 2, "transmission": 4, "clamp": 4.0},
    "social": {"samples": 96, "noise": 0.03, "bounces": 6, "glossy": 4, "transmission": 8, "clamp": 8.0},
    "standard": {"samples": 192, "noise": 0.015, "bounces": 8, "glossy": 4, "transmission": 10, "clamp": 10.0},
    "high": {"samples": 768, "noise": 0.006, "bounces": 12, "glossy": 8, "transmission": 16, "clamp": 0.0},
}


def quality(name="standard", scene=None):
    """Cycles at one of the four presets."""
    preset = QUALITY[name]
    scene = scene or bpy.context.scene
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.samples = preset["samples"]
    cycles.use_adaptive_sampling, cycles.adaptive_threshold = True, preset["noise"]
    cycles.use_denoising, cycles.denoiser = True, "OPENIMAGEDENOISE"
    cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    cycles.denoising_use_gpu = True
    cycles.max_bounces, cycles.diffuse_bounces = preset["bounces"], min(preset["bounces"], 4)
    cycles.glossy_bounces, cycles.transmission_bounces = preset["glossy"], preset["transmission"]
    cycles.transparent_max_bounces = 8
    cycles.sample_clamp_indirect = preset["clamp"]
    cycles.caustics_reflective = cycles.caustics_refractive = name == "high"
    # A new noise pattern on each frame reads as grain; a fixed one sticks to the lens.
    cycles.use_animated_seed = True
    return preset


def eevee(samples=48, scene=None, shadows=True):
    """The fast engine, with ray-traced reflections. Good for stylised scenes and for animatics."""
    scene = scene or bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_raytracing = True
    scene.eevee.use_shadows = shadows


def eevee_quality(name="standard", scene=None):
    """EEVEE at one of the four presets: samples smooth edges, soft shadows, reflections and depth of field."""
    samples = {"draft": 16, "social": 48, "standard": 64, "high": 128}[name]
    eevee(samples, scene)
    return samples


def color(view="AgX", look="Medium High Contrast", exposure=0.0, scene=None):
    """`view`: "AgX" (filmic, soft highlights), "Khronos PBR Neutral" (product colours stay exact) or "Standard" (flat).

    `look` is a contrast of AgX: "None", "Medium High Contrast", "High Contrast", "Punchy", "Greyscale"...
    """
    settings = (scene or bpy.context.scene).view_settings
    settings.view_transform = view
    settings.exposure = exposure
    settings.look = f"AgX - {look}" if view == "AgX" and look != "None" else "None"


def motion_blur(shutter=0.5, scene=None):
    """`shutter` is the share of a frame during which the film is exposed: 0.5 is the look of cinema, 0 turns it off."""
    render = (scene or bpy.context.scene).render
    render.use_motion_blur = shutter > 0
    if shutter > 0:
        render.motion_blur_shutter, render.motion_blur_position = shutter, "CENTER"
