# Friction met while making this film

By how much time, money or quality each one cost. Made on 2026-12-23 and 24 with the framework of these days.

## Fixed along the way

1. **No finished picture of a film before the full render.** The animatic is not the final look, a render is the whole price. Added
   `hf blender film still --at slam:0.6,layers:1.5`: any moments, formats, engine; text and grade included; frames are reused later.
2. **No engine for a film.** "The same film, cheaper" meant editing each script. Added `engine = "eevee"`, `--engine`, `ctx.engine`.
3. **A run could wait forever for a frame that nobody renders** (automatic text colours look at frames `still` had not asked for). They are
   requested now, and a wait for a frame outside of the run is an error.
4. **A dropped connection ended the client** with a traceback, after a 16 minute, $0.73 probe and before its result was saved. Reads of the
   bucket are tried again now. Still open: only the client saves a probe, so closing the laptop loses it.
5. **The estimate of a film in Cycles did not finish in 30 minutes** on its default GPU. `film estimate --probe` chooses another one.
6. `--quality` and other overrides turned motion blur off, so the estimate was too low.
7. The square could only be cut from the first format: `crop = { "1:1" = "16:9" }`.
8. Every text faded 0.35 s before a hard cut. `leave = 0` holds it until the cut.

## Open, most expensive first

*Fixed since in the framework: 1 (warns), 2, 3, 4, 5 and 6.*

1. **Cycles draws veils and spikes around geometry that is remeshed in each frame** (liquids, volume to mesh), here and there, for one frame.
   Motion blur joins points that have nothing in common. EEVEE is fine, so previews and stills missed it; it cost a second Cycles render ($1.47).
   Workaround: `obj.cycles.use_deform_motion = False`. The scene check could notice evaluated meshes whose vertex count changes and warn.
2. **A new version of the framework can make every finished frame obsolete.** After `git pull`, a change of one text asked for all 840
   frames, without a word about why. Say "840 frames again because `kit/render.py` changed", and offer to keep the old ones.
3. **`--max-usd` refuses any film that changed since its estimate**, so each iteration needs `--force` or a new probe. For a film in Cycles
   the probe ($0.73) costs half as much as the render ($1.47). Unchanged shots could keep their measurements and the new ones borrow from
   their last version.
4. **The probe visits all shots of all formats one after the other on one GPU**: 20 scenes, 16 minutes. The second format could reuse the
   seconds per megapixel of the first; the shots could be spread over a few GPUs for the same money.
5. **Memory measured on a large GPU excludes small ones.** Probed on an RTX PRO 6000 the film "uses 21.6 GB" and T4 disappears from the
   table, although a T4 had rendered more than 100 of these frames.
6. **Sounds are not part of `film.toml`.** Impacts, fizz and whooshes on the beat needed a script, which repeats the timeline by hand.
   After a change of duration the old file is used as it is: `film check` says nothing about a 14 s soundtrack under a 17 s film.
7. **The kit has nothing for product shots**: liquid, condensation, softboxes for both engines, glass for EEVEE, glass that lets light through
   in Cycles, a jolt of the camera. `shots/can.py`, `liquid.py` and `studio.py` here are candidates.
8. **The two engines differ in ways that nothing warns about.** EEVEE marks reflection rays as transmission, so a world which depends on that
   turns metal blue. Light that bounces between bright surfaces washes out in Cycles only. Both took several stills to understand.
9. **Nothing checks that texts are in the safe areas of the apps.** A callout sat where the apps put their buttons until I measured it, after the first final. `safe`
   could be an overlay of `film still` and a warning of `film check`.
10. A callout points at the centre of an object, so each needs an empty at the right spot; its `side` does not know that, and the line may
    cross the object.
11. Before the GPUs start, the scenes are opened one after the other on a CPU, once per format: about 100 s for 20 shots when all are new.
12. `film render` always makes every format; there is no `--format`, which `film still` has.
13. The first EEVEE render cost $0.375 for a p90 of $0.347; bills go by started minute and 14 short jobs feel it.
14. Messages about rate limits of the bucket API appear between the lines of progress.
