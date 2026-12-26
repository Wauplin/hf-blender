"""How much of a yard does a wall shade on 21 March? The shortest scene that measures itself. The yard is invented.

    hf scene image yard.py --vary height=1.2,2,3 --at 61
    hf scene draft yard.py --vary height=1.2,2,3 --frames 1-121

Frame 1 is 08:00, frame 121 is 18:00: five minutes from one to the next.
"""

import bpy
from mathutils import Vector

from hf_scene import kit
from hf_scene.kit import measure, record, solid, sunlight


def build(ctx):
    height = ctx.params.get("height", 2)
    record.question("How much of the yard does the wall shade on 21 March?")
    record.version(f"A wall of {height} m")
    record.note("An invented yard of 8 x 6 m near Lyon, the wall on its south side.")

    solid.box("Ground", (-30, 30, -30, 30, -1, 0), kit.material.concrete("#B9B2A6"))
    sides = [-5, 5, -3.2, -3, 0, height]
    wall = solid.box("Wall", sides, kit.material.plastic("#C46A4A", roughness=0.8))
    record.given("wall", sides, "the plan", built=wall)
    bench = solid.box("Bench", (1, 3, 1, 1.5, 0, 0.45), kit.material.wood("#B98A5A"), bevel=0.02)
    record.answer("from the wall to the bench", lambda: measure.distance(wall, bench), check=4.0, tolerance=0.01)

    sun = sunlight.sun(45.76, 4.84, "2026-03-21 08:00", "Europe/Paris", until="2026-03-21 18:00", frames=(1, 121))
    ground = measure.points([(-4, -3), (4, -3), (4, 3), (-4, 3)], step=0.1)
    record.answer("of the yard in the shade", lambda: 100 * measure.shade(ground, sun), unit="%", live=True)

    kit.light.gradient_sky(strength=0.6)
    ctx.scene.camera = camera = bpy.data.objects.new("View", bpy.data.cameras.new("View"))
    ctx.scene.collection.objects.link(camera)
    camera.location, camera.data.lens = (9, 11, 7), 30
    camera.rotation_euler = (Vector((0, -0.5, 0)) - camera.location).to_track_quat("-Z", "Y").to_euler()
