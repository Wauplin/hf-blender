"""Inside Blender: turns the plain context of a shot into the `ctx` of a film, and records anchors on every frame.

The render layer calls `context()` before `build(ctx)`.
"""

import random
import re
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from hf_blender import kit

FONTS = Path(__file__).parent / "fonts"
FIRST_FRAME = 101


def context(base):
    """The `context` hook of a render shot: gives `build` a FilmContext instead of the basic one."""
    return FilmContext(base)


class FilmContext:
    """What `build(ctx)` receives.

    `start` and `end` are the first and last visible frames; 101 is always the first. Handle frames for transitions lie
    outside, so let motion run on past both ends (the camera rig of the kit does).
    """

    def __init__(self, base):
        film = base.params["film"]
        self.kit = kit
        self.scene = base.scene
        self.fps = base.fps
        self.width, self.height = base.width, base.height
        self.aspect = self.width / self.height
        self.portrait = self.aspect < 0.9
        self.frames = film["frames"]
        self.start, self.end = FIRST_FRAME, FIRST_FRAME + self.frames - 1
        self.duration = self.frames / self.fps
        self.params = film["params"]
        self.quality = film["quality"]
        self.shot = film["shot"]  # its id in film.toml
        self.engine = "eevee" if base.scene.render.engine == "BLENDER_EEVEE" else "cycles"
        self.seed = film["seed"]
        self.rng = random.Random(f"{film['seed']}-{film['shot']}")
        self.root = base.root
        self._film = film
        self._anchors = {}

        scene = self.scene
        scene.frame_start, scene.frame_end = self.start, self.end
        scene.render.fps = self.fps
        (kit.render.quality if self.engine == "cycles" else kit.render.eevee_quality)(self.quality, scene)
        kit.render.color(scene=scene)
        kit.render.motion_blur(0.0 if film.get("preview") else 0.5, scene)

    # --- time

    def frame(self, seconds):
        """Scene frame at `seconds` after the start of the shot."""
        return self.start + round(seconds * self.fps)

    @property
    def beats(self):
        """Scene frames of the beats of the music inside this shot. Beat 0 is the first one at or after the cut."""
        return self._need("beats")

    def beat(self, number):
        beats = self.beats
        if not beats:
            raise ValueError("this shot holds no beat: check bpm or beats in [audio] of film.toml")
        return beats[min(number, len(beats) - 1)]

    # --- the place of the shot in the film. A script that uses these is rendered again when its shot moves.

    @property
    def film_start(self):
        """Seconds of the film at which this shot starts."""
        return self._need("film_start") / self.fps

    def film_time(self, frame):
        """Seconds of the film at a scene frame: one clock for a motion that goes on through the cuts."""
        return (self._need("film_start") + frame - self.start) / self.fps

    def film_beat(self, frame):
        """The beat of the film at a scene frame, with its fraction. The first beat of the music is 0."""
        beats = self._need("film_beats")
        if not beats:
            raise ValueError("this film has no beats: give bpm, beats or mood in [audio] of film.toml")
        first, places = beats["first"], beats["frames"]
        i = max(0, min(sum(place <= frame for place in places) - 1, len(places) - 2))
        return first + i + (frame - places[i]) / (places[i + 1] - places[i])

    @property
    def words(self):
        """[(text, first scene frame, last scene frame)] of the narration during this shot (audio/captions.json)."""
        return [tuple(word) for word in self._need("words")]

    def word(self, text, number=1):
        """Scene frame at which a word of the narration starts. `number`: which one, when it is said several times."""
        said = [(re.sub(r"[^\w-]", "", word).lower(), frame) for word, frame, _ in self.words]
        found = [frame for word, frame in said if word == re.sub(r"[^\w-]", "", text).lower()]
        if len(found) < number:
            raise ValueError(f"the narration does not say {text!r} during this shot: {' '.join(w for w, _ in said)}")
        return found[number - 1]

    # --- look

    @property
    def palette(self):
        """{"bg": "#...", "ink": ..., "muted": ..., "accent": ..., "accent2": ...} plus your own names."""
        return self._need("palette")

    def color(self, name):
        """A palette colour (or "#RRGGBB") as linear RGB, for node sockets."""
        return kit.rgb(self.palette.get(name, name))

    def font(self, role="display"):
        """A font file for 3D text: a role of [fonts] or a file name of the film."""
        name = self._need("fonts").get(role, role)
        bold = {"Inter": "InterDisplay-Bold.ttf", "Space Grotesk": "SpaceGrotesk-Bold.ttf"}
        bundled = {
            "Instrument Serif": "InstrumentSerif-Regular.ttf",
            "Instrument Serif Italic": "InstrumentSerif-Italic.ttf",
        }
        file = FONTS / (bold.get(name) or bundled.get(name) or name.replace(" ", "") + ".ttf")
        return file if file.is_file() else self.asset(name)

    def asset(self, name):
        """Path of a file in the assets/ folder of the film."""
        for folder in (self.root / "assets" / "assets", self.root / "assets", self.root):
            for path in (folder / name, folder / Path(name).name):
                if path.exists():
                    return path
        raise FileNotFoundError(f"no asset {name!r}. Assets of this shot: {sorted(self._film['assets'])}")

    def _need(self, key):
        # Only what the script mentions is sent, so that a new title font does not render every shot again.
        if key not in self._film:
            raise KeyError(
                f"ctx.{key} was not sent: write ctx.{key} literally in the shot file, or in a file it imports"
            )
        return self._film[key]

    # --- anchors

    def anchor(self, name, target, radius=0.0):
        """Exports the screen position of a point for text callouts and match cuts, on every frame.

        `target` is a point or an object. `radius`, in scene units, gives the size that a match cut lines up.
        """
        if any(c in name for c in ":;=,") or not name.isascii():
            raise ValueError(f"anchor name {name!r}: use plain letters, digits and -")
        self._anchors[name] = (target, radius)
        if len(self._anchors) == 1:
            bpy.app.handlers.frame_change_post.append(self._record)

    def _record(self, scene, depsgraph=None):
        depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
        parts = []
        for name, (target, radius) in self._anchors.items():
            if isinstance(target, bpy.types.Object):
                place = target.evaluated_get(depsgraph).matrix_world.translation.copy()
            else:
                place = Vector(target)
            camera = scene.camera.evaluated_get(depsgraph)
            x, y, depth = world_to_camera_view(scene, camera, place)
            size = 0.0
            if radius:
                up = camera.matrix_world.to_3x3() @ Vector((0, 1, 0)) * radius
                size = abs(world_to_camera_view(scene, camera, place + up).y - y)
            visible = depth > 0 and -0.2 < x < 1.2 and -0.2 < y < 1.2
            parts.append(f"{name}={x:.5f},{1 - y:.5f},{size:.5f},{int(visible)}")
        note = "anchors:" + ";".join(parts)
        if len(note) > 760:
            raise ValueError("too many anchors in one shot: they must fit in 760 characters")
        # Blender writes the note into the PNG itself. Nothing is burned into the picture.
        scene.render.use_stamp, scene.render.use_stamp_note = False, True
        if scene.render.stamp_note_text != note:
            scene.render.stamp_note_text = note
