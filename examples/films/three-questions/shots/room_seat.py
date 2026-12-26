"""What the person sees from the chair, in front of the basin. The person is there: only the mirror shows them. params: layout."""

import figure
import room


def build(ctx):
    plan, eye, _ = room.make(ctx, ctx.params["layout"], "seat")
    you = figure.together([*figure.seated(), *figure.wheelchair()], "You")
    you.location = (eye.x - 0.045, eye.y, 0)
    for part in you.children:
        part.visible_camera = False
    camera = room.camera(ctx.scene, eye, (eye.x + 1, eye.y, eye.z), 21)
    camera.data.shift_y = ctx.params.get("shift", 0.0)
