"""A benchmark scene at one of our quality presets, for `hf blender`:

hf blender render preset.py --assets product.py _common.py --params '{"scene": "product", "quality": "standard"}' --frames 1-300 --fps 30
"""

import importlib


def build(ctx):
    from hf_blender import kit

    importlib.import_module(ctx.params["scene"]).build(ctx)
    set_quality = kit.render.eevee_quality if ctx.params.get("engine") == "eevee" else kit.render.quality
    set_quality(ctx.params["quality"])
