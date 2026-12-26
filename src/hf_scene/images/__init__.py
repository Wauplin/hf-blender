"""Finished pictures: one command, one function. `hf scene image` calls render_images().

from hf_scene.images import render_images

result = render_images("robot.blend", camera="all", size="a3,square", max_usd=0.5)
result.files     # [Path("out/images/robot-front-a3.png"), ...]
"""

from .make import Result, render_images

__all__ = ["Result", "render_images"]
