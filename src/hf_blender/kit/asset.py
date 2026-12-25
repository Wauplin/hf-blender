"""Generated 3D models in a scene: a GLB on the floor, at the right size, and what makes it move.

    lamp = kit.asset.load(ctx.asset("lamp"), height=0.4)              # on the floor, looks at the camera (at -Y)
    kit.asset.groove(lamp, ctx.beats)                                 # dances to the song
    kit.asset.sing(lamp, ctx.words)                                   # nods, bobs and gestures on the sung words

    robot = kit.asset.load(ctx.asset("robot"), height=1.2)            # with a skeleton and clips (hf blender asset animate)
    there = kit.asset.walk(robot, [(-2, 1), (-.5, .5), (0, 0)])       # the feet do not slide; returns the frame where it arrives
    kit.asset.play(robot, [(there, "wave")])                          # then back to idle by itself

    dog = kit.asset.load(ctx.asset("dog"), height=0.6)                # a skeleton without clips is enough for:
    kit.asset.walk(dog, [(-3, 0), (3, 0)], gait="trot")               # walk, trot, bound, tiptoe: 2, 4 or more legs
    kit.asset.springs(dog)                                            # tail and ears follow with a delay: call it last

    fish = kit.asset.load("fish.glb", height=0.4)                     # no skeleton at all: simple bones made here
    kit.asset.rig(fish, "long")                                       # "long", "up", "wings" or "wheels"
    kit.asset.swim(fish)
    kit.asset.glide(fish, [(-2, 0, .5), (0, -1, .8), (2, 0, .5)])

| Any model               | load, hop, groove, sing, spin, look, sway, squash, breathe, glide, walk (hops when it has no legs), crowd |
| With legs               | walk, stand                                                                                              |
| With clips              | play, walk                                                                                               |
| With bones of its shape | swim ("long"), flap ("wings"), roll ("wheels"), springs, turn_joint                                      |

Set the frame range of the scene, then `load`, then the motion: each function adds to what the model does already. `first` and `last`
are scene frames; without them, the whole scene. They write plain keyframes, one per frame: any frame renders alone, on any machine,
with motion blur. A file says of itself, in its extras, where its front is, what it is and what its clips are.
"""

from ._asset_bones import find_wheels, rig, roll
from ._asset_model import Model, load, places, play, write
from ._asset_moves import breathe, crowd, flap, groove, look, spin, springs, sway, swim, turn_joint
from ._asset_sing import mouth, nod, sing
from ._asset_walk import glide, hop, squash, stand, walk

__all__ = [
    "Model", "breathe", "crowd", "find_wheels", "flap", "glide", "groove", "hop", "load", "look", "mouth", "nod", "places", "play", "rig", "roll", "sing",
    "spin", "springs", "squash", "stand", "sway", "swim", "turn_joint", "walk", "write",
]  # fmt: skip
