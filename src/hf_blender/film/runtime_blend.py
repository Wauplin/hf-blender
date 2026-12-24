"""Inside Blender: the `ctx` of a shot whose script starts from a .blend (`script` and `blend` in film.toml)."""

import bpy

from .runtime import FIRST_FRAME, FilmContext


def context(base):
    return BlendContext(base)


class BlendContext(FilmContext):
    """Like any film shot, but the .blend keeps its engine, samples, colours and motion blur. A script that wants those of the
    film calls `ctx.kit.render.quality(ctx.quality)` and `ctx.kit.render.color()`.

    `start` is `blend_start` when film.toml gives it (the animation of the .blend goes on from there), else 101.
    """

    def __init__(self, base):
        scene, base.scene = base.scene, bpy.data.scenes.new("settings of the film, not used")
        super().__init__(base)
        bpy.data.scenes.remove(base.scene)
        self.scene = base.scene = scene
        self.engine = "eevee" if scene.render.engine == "BLENDER_EEVEE" else "cycles"
        self.start = self._film.get("first", FIRST_FRAME)
        self.end = self.start + self.frames - 1
        self.frame_start, self.frame_end = self.start, self.end  # the names of docs/scenes.md, for scripts made before the film
        scene.frame_start, scene.frame_end = self.start, self.end
        scene.render.fps, scene.render.fps_base = self.fps, 1.0
