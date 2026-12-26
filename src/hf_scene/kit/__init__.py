"""Building blocks for Blender 5 scenes in plain `bpy`: cameras, lights, materials, text, scatter, reveals, render setup.

    import kit                      # in a film: ctx.kit
    kit.stage.cyclorama("#EDE6DA")
    kit.light.studio()

Each module but `asset` and `record` stands alone: copy one file next to your scene and import it, it needs nothing else from here. Colours are
"#RRGGBB" strings (as you see them on screen) or linear RGB tuples. Frames are scene frames.
"""

from . import asset, bake, camera, easing, light, material, measure, record, render, reveal, scatter, solid, stage, sunlight, text
from .material import _rgb as rgb

__all__ = ["asset", "bake", "camera", "easing", "light", "material", "measure", "record", "render", "reveal", "scatter", "solid", "stage", "sunlight",
           "text", "rgb"]
