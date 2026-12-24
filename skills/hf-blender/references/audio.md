# Sound

You cannot hear. Measure what can be measured, and **tell the user to listen before publishing**: no human has judged this music yet.

**Simplest**: `[audio] mood = "playful"` in film.toml composes a track of the right length, with effects on the transitions, free. Moods: ambient, upbeat, cinematic, lofi, playful, corporate.
Lengths in beats (`duration = "8b"`) put every cut on the beat. Choose a tempo with a whole number of frames per beat: 90, 100 or 120 at 30 fps; 80, 90, 96 or 120 at 24.

**An effect at a moment**: `[[sound]]` with `type = "impact"` (whoosh, riser, click, shimmer, sub_drop), `shot` and `at`; or a `file`.

**The user's track**: `[audio] file = "audio/song.wav"`, with `fit = "bars"` when it is not as long as the film. Ask whether they have the rights.

**More control**, locally, no job:

```bash
alias sound='uvx --from git+https://github.com/Wauplin/hf-blender --with numpy --with scipy --with soundfile python -m hf_blender.audio'
sound make audio/soundtrack.wav --mood upbeat --bpm 120 --duration 10     # also writes audio/beats.json
sound check audio/soundtrack.wav                                          # loudness, peaks, silence, tempo, key
sound fit song.wav audio/song.wav --duration 30
```

**A voice**, in English for word times: 2 minutes, less than a cent.

```bash
hf jobs uv run --flavor cpu-upgrade --timeout 15m -l hf-blender=1 -v hf://buckets/<user>/blender-projects/my-film/audio:/out \
  https://raw.githubusercontent.com/Wauplin/hf-blender/main/src/hf_blender/audio/narrate.py --out /out --duration 10 --line "0.5: Everything finds its balance."
hf buckets sync hf://buckets/<user>/blender-projects/my-film/audio my-film/audio
```

Then `sound mix` puts it over the music, and `[captions] file = "audio/captions.json"` shows the words as they are said. Record first, time the shots on the voice after.

**A fuller, generated track** on a GPU (ACE-Step 1.5, MIT, about $0.07 for six takes), models that we rejected and their licences, all options:
[audio.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/audio.md).
