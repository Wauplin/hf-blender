"""Render Blender scenes on Hugging Face Jobs.

    from hf_blender import RenderJob, Shot, render
    run = render(RenderJob(project="demo", shots=[Shot("scene.py", frames=(1, 120))], fleet=[("l4x1", 8)]))

Importing this package stays cheap and dependency-free: it is also copied into the jobs (see `hf_blender.remote`).
"""

__version__ = "0.1.0"
__all__ = ["Finish", "RenderJob", "Settings", "Shot", "UserError", "render"]


def __getattr__(name: str):
    if name == "render":
        from .render import render

        return render
    if name in __all__:
        from . import spec

        return getattr(spec, name)
    raise AttributeError(name)
