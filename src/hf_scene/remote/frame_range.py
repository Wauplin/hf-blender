"""The range of --frames, given to the scene before its script runs, for the scripts that ask the scene for it (spec.asks_the_scene_for_its_range).

Until 26 December 2026 they found Blender's own 1-250: the camera move of a video of 60 frames stopped after a quarter of its way.
"""


def give(scene, frames):
    scene.frame_start, scene.frame_end = frames
