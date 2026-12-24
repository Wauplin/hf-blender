"""Render setup: quality presets, colour management, motion blur.

render.quality("standard")
render.color("AgX", look="Medium High Contrast", exposure=0.2)
render.motion_blur(0.5)
"""

import bpy

# Cycles with OpenImageDenoise. Only the samples change, so a draft has the light and the colours of the final film. Measured on
# six scenes in docs/optimization.md: samples are the knob that matters, fewer bounces make a scene darker and save under 10%,
# and `noise` (adaptive sampling) only stops pixels that are already clean.
QUALITY = {
    "draft": {"samples": 16, "noise": 0.05},
    "social": {"samples": 64, "noise": 0.02},
    "standard": {"samples": 128, "noise": 0.01},
    "high": {"samples": 512, "noise": 0.005},
}
BOUNCES = {"max_bounces": 12, "diffuse_bounces": 6, "glossy_bounces": 6, "transmission_bounces": 12, "transparent_max_bounces": 16}


def quality(name="standard", scene=None, caustics=None):
    """Cycles at one of the four presets.

    `caustics` lets light through glass and off metal draw bright patterns: needed for glass (its shadow is black without), more
    noise elsewhere. Off by default, on in "high".
    """
    preset = QUALITY[name]
    scene = scene or bpy.context.scene
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.samples = preset["samples"]
    cycles.use_adaptive_sampling, cycles.adaptive_threshold = True, preset["noise"]
    cycles.use_denoising, cycles.denoiser = True, "OPENIMAGEDENOISE"
    cycles.denoising_input_passes, cycles.denoising_prefilter = "RGB_ALBEDO_NORMAL", "ACCURATE"
    cycles.denoising_quality = "HIGH"
    cycles.denoising_use_gpu = True
    for limit, value in BOUNCES.items():
        setattr(cycles, limit, value)
    cycles.sample_clamp_indirect = 10.0
    cycles.blur_glossy = 1.0  # soft caustics; sharp ones flicker, even at 4096 samples
    cycles.caustics_reflective = cycles.caustics_refractive = name == "high" if caustics is None else caustics
    # The denoiser leaves faint blotches. With a new seed on each frame they boil; with a fixed one they stay in place:
    # 0 to 19% less flicker with a moving camera, 18 to 56% with a still one, for the same picture and time.
    cycles.use_animated_seed = False
    return preset


def eevee(samples=48, scene=None, shadows=True):
    """The fast engine, with ray-traced reflections. Good for stylised scenes and for animatics."""
    scene = scene or bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.eevee.use_raytracing = True
    scene.eevee.ray_tracing_options.trace_max_roughness = 1.0  # rough surfaces too: closer to Cycles indoors, worse in the forest scene
    scene.eevee.use_shadows = shadows


def eevee_quality(name="standard", scene=None):
    """EEVEE at one of the four presets: samples smooth edges, soft shadows, reflections and depth of field."""
    samples = {"draft": 16, "social": 32, "standard": 64, "high": 128}[name]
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
