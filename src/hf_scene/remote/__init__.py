"""What runs inside the jobs. Standard library only (plus Pillow and ffmpeg in `finish`).

coordinator.py  one per run: gives frames to workers over HTTP, stores what comes back, runs the finish step
dispatch.py     its brain: which worker renders which frame, retries, stragglers, when to stop. No I/O
worker.py       one per GPU: keeps a Blender process alive, feeds it frames, sends images back while it renders the next
blender_host.py runs inside Blender, loads scenes and renders frames
ramp.py         how many Blender processes share a GPU, when no estimate says it
finish.py       what happens to the frames: video, stills, or your own function
"""
