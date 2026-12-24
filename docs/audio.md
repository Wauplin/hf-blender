# Audio: music, effects, narration

Three ways to give a film its sound, from the simplest:

| | Where it runs | Time and price (measured 2026-12-23) | Cuts on the beat | Licence of the result |
| --- | --- | --- | --- | --- |
| **Procedural** `make_soundtrack` | locally or in the coordinator, CPU | 6 to 16 s for 60 s of music, no job | exact: you give the sections and events | yours, no model involved |
| **Generated** `generate_music.py` | GPU job | 6 takes of 30 s for $0.067 | tempo held in most takes, structure not controlled | ACE-Step 1.5, MIT: commercial use allowed |
| **Your own track** `fit`, `beats` | locally | seconds | on its detected beats | whatever your track allows |

Start with the procedural one: it follows the film, and a new version is free. Take the generated one for a fuller, more
produced sound. **Nobody has listened to any of this yet**: see [What was checked](#what-was-checked), and do listen.

Needs `numpy scipy soundfile` (`uv run --with numpy --with scipy --with soundfile python ...`). Everything is 48 kHz stereo.

Demos: https://huggingface.co/buckets/Wauplin/hf-blender-media/tree/audio (four procedural, one generated, one narration).

## Make a soundtrack

```python
from hf_blender.audio import make_soundtrack

make_soundtrack(
    mood="upbeat",
    bpm=120,
    duration=20,
    sections=[
        {"name": "intro", "beats": 8},
        {"name": "build", "beats": 8},
        {"name": "climax", "beats": 16},
        {"name": "logo", "beats": 8},
    ],
    events=[{"type": "whoosh", "beat": 20}, {"type": "click", "t": 5.25, "gain_db": -3}],
    seed=1,
    out="audio/soundtrack.wav",
)
```

writes `audio/soundtrack.wav` (exactly 20 s, mastered) and `audio/beats.json`. In `film.toml`, give both and time the shots in beats:

```toml
[audio]
file = "audio/soundtrack.wav"
beats = "audio/beats.json"

[[shot]]
id = "opening"
duration = "8b"
```

The same from a shell: `python -m hf_blender.audio make audio/soundtrack.wav --mood upbeat --bpm 120 --duration 20 --section intro=8 --section
build=8 --section climax=16 --section logo=8 --event whoosh@20b --event click@5.25:-3`.

**Moods**: `ambient` (72 bpm), `upbeat` (122), `cinematic` (90), `lofi` (80), `playful` (112), `corporate` (110). `bpm` may be anything
from 40 to 200; far from the mood's own tempo it changes character. `key="A"` sets the tonic, `seed` gives another piece in the same mood.

**Sections**: length as `beats`, `bars` or `seconds`, or a position as `start` (seconds) or `start_beat`. The name sets how many parts play:
intro, verse, build, main, chorus, drop, climax, break, bridge, outro, logo; or give `energy` 0 to 1. A `build` climbs into the next section.
Without sections you get a balanced form. Starts move to the nearest beat, and `beats.json` reports each `snap_error_ms`. A section may last any number of
beats: bars restart with it, so a cut is always a downbeat.

**Events**: `whoosh`, `impact`, `riser`, `click`, `shimmer`, `sub_drop`, at `t` (seconds) or `beat`, with optional `gain_db` and `seconds`. They stay at
the exact time asked (`"snap": 1` moves one to the beat). The time is the loudest moment of a whoosh, the end of a riser, the start of the others.
Big energy jumps get a riser and an impact, or a shimmer, in the style of the mood: `auto_sfx=False` turns that off. Music steps back under effects.

The last bars make a cadence, and a tonic chord falls on `info.final_hit` and rings out: put the logo there.

### Tempo and frames

Choose a tempo with a whole number of frames per beat, or cuts drift by up to half a frame: at 30 fps, 90, 100, 120 bpm (20, 18, 15 frames); at 24 fps,
80, 90, 96, 120 bpm (18, 16, 15, 12). If the cuts exist already, `suggest_bpm([2.0, 4.5, 7.0], fps=30)` (or `python -m hf_blender.audio tempo 2 4.5 7 --fps 30`)
finds the tempos whose beats fall on them.

### beats.json

`bpm`, `offset`, `duration`, `beats` (seconds), `downbeats` (beat indices), `downbeat_times`, `sections` (name, start, end, start_beat, beats, energy),
`events` (with `off_beat_ms`), `info` (key, seed, final_hit). `BeatGrid.load(path)` gives `time(beat)`, `beat(t)`, `frame(beat, fps)`, `snap(t)`.

## Generate music on a GPU job

```bash
hf jobs uv run --flavor a10g-small --timeout 15m -l hf-blender=1 -v hf://buckets/<user>/blender-projects/<project>/audio:/out \
  src/hf_blender/audio/generate_music.py --out /out --mood upbeat --bpm 120 --duration 30 --takes 6
```

`--prompt` replaces the mood's description, `--key "A minor"` sets the key. Each take is moved so that its first downbeat is at 0, cut to the exact
length by removing whole bars from the middle (its real ending stays), and mastered. `takes.json` ranks them by tempo error and steadiness, not by taste.

| Model, 60 s requests | Licence (read 2026-12-23) | Speed measured | Cost of one 60 s piece, model loaded | Tempo |
| --- | --- | --- | --- | --- |
| **[ACE-Step 1.5 XL Turbo](https://huggingface.co/ACE-Step/acestep-v15-xl-turbo-diffusers)**, recommended | MIT. Card: outputs "can be used for commercial purposes", trained on licensed, royalty-free and synthetic data | 2.1 s on a10g-small, 13 GB of GPU memory, 78 s to load | $0.0006 | 9 of 12 within 2% |
| [ACE Music V1 Flash](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash) | Own licence: outputs are yours; free commercial use up to $500k yearly revenue; a product that uses it must show an "ACE Music" link | 35 s on a10g-large, plus 7 min to install and start | $0.015 | 5 of 6 within 2% |
| [MiniMax Music 3](https://huggingface.co/MiniMaxAI/MiniMax-Music3) | Own licence: commercial use with the name displayed, a permission above $20M; published results must be disclosed as machine-made | 51 to 128 s on a100-large (out of memory on 24 GB) | $0.04 to $0.09 | 0 of 6 within 2%; pieces ended after 22 to 54 s |

Tempo is measured by [beat_this](https://github.com/CPJKU/beat_this), a separate model. Ambient pieces without drums count as misses when it cannot follow them.
Loading dominates: a job with one take costs almost the same as a job with ten. `--flavor t4-small` also works and is cheaper but slower: 4 takes of 30 s in
about 3 minutes for $0.027 (15 s per take).

Not used:
- **Stable Audio 3** (music and the best open sound effects): gated, its terms must be accepted on the Hub by you, and commercial use needs a registration with
  Stability AI (free under $1M of yearly revenue). Untested here. Worth a try for realistic effects (rain, doors, crowds), which the synthesizer cannot make.
- **MusicGen, YuE2, Woosh**: non-commercial weights (CC-BY-NC).
- **Magenta RealTime 3** (CC-BY 4.0, outputs not claimed): made to accompany live audio, untested.

This is a reading of licences, not legal advice.

## Narration and word-by-word captions

For a film, `hf blender film narrate` runs this and stores the files: [film.md](film.md#narration). By hand:

```bash
hf jobs uv run --flavor cpu-upgrade --timeout 15m -l hf-blender=1 -v hf://buckets/<user>/blender-projects/<project>/audio:/out \
  src/hf_blender/audio/narrate.py --out /out --duration 20 --line "0.5: Every frame starts as an idea." --line "6: Then the light arrives."
```

[Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0): 17 s of speech in 4.4 s on a CPU, $0.001 for the job. It writes `narration.wav`,
`captions.json` (each word with start and end, and groups of up to 4 words), `captions.srt`, and `captions.toml`: `[[text]]` captions that light up word by
word, to paste in `film.toml` (or leave them in their file: `[captions]` with `file = "audio/captions.json"`). Word times exist for the English voices only (`af_*`, `am_*`, `bf_*`, `bm_*`).

A word that the voice gets wrong takes its sounds between slashes and keeps its spelling on screen: `[hf-blender](/ˌAʧˈɛf blˈɛndəɹ/)`.
First record without times to learn how long each line lasts, place the shots, then give each line its time (`--lines-file`, one per row).

Put it over the music, with ducking and one final master:

```bash
python -m hf_blender.audio mix audio/soundtrack.wav audio/narration.wav audio/final.wav --duck 10
```

## Your own track

```bash
python -m hf_blender.audio beats song.mp3 audio/beats.json            # detect; --bpm 124 when you know the tempo
python -m hf_blender.audio fit song.mp3 audio/song.wav --duration 30  # trim or loop on downbeats to exactly 30 s, writes song.beats.json
python -m hf_blender.audio check audio/song.wav                       # loudness, true peak, clipping, silence, tempo, key
```

Assumes a constant tempo and four beats per bar. Read `confidence`: under about 2.2 the tempo is often wrong (music without drums, rubato), so give `--bpm`.
Downbeats may be off by one or two beats: check one against the picture. Convert m4a with ffmpeg first.

## Muxing

`film.toml` does it. By hand: `ffmpeg -i film.mp4 -i final.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 256k -ar 48000 -movflags +faststart -shortest out.mp4`.

- Make the audio exactly as long as the film: `-shortest` then has nothing to cut.
- -14 LUFS is what YouTube and Spotify normalise to; -16 suits podcasts, -23 broadcast in Europe (`target_lufs`).
- The master stays under -1.3 dBTP because AAC and MP3 raise peaks. Do not run `loudnorm` on it again.
- AAC adds about 21 ms of priming. MP4 players compensate; if you join segments, encode the audio once over the whole film.

## What was checked

Measured (`benchmarks/data/audio_*.json`; six moods, two seeds, 60 s):
- Loudness -14.0 LUFS, confirmed by ffmpeg `ebur128` and pyloudnorm; true peak at most -1.3 dBTP; no clipped sample, no gap, faded to silence at the end.
- Beats: drums are placed on the exact sample. In the finished audio, the median onset near a beat is 0 to 10 ms from the grid (slow attacks count as late). beat_this finds
  the grid of every procedural track, 91 to 100% of its beats within 35 ms of ours.
- Key: at least 93% of the energy from 130 Hz to 1 kHz is in the scale (test).
- Word times: 37 of 37 words recognised by Whisper small, starts 50 ms apart on average, 101 ms at the 90th percentile.
- Detection: right tempo for 23 of 30 tracks of known tempo; 5 of the 7 misses are ambient.

Judged by a model, on a 1 to 10 scale ([Audiobox Aesthetics](https://huggingface.co/facebook/audiobox-aesthetics), average of a set):

| | Production quality | Enjoyment |
| --- | --- | --- |
| ACE Music V1 Flash (6 tracks) | 8.17 | 7.53 |
| ACE-Step 1.5 XL Turbo (12) | 8.09 | 7.58 |
| **Procedural (12)** | 7.97 | 7.27 |
| MiniMax Music 3 (6) | 7.68 | 6.38 |
| Control: our track, distorted | 5.03 | 3.95 |
| Control: our track, random transpositions | 7.68 | 6.84 |

Read it with care: wrong notes cost only half a point, so a gap of 0.1 means nothing. Moods were tuned once against this score. Asked to describe the procedural tracks
without a hint, Qwen2-Audio answered "advertising, corporate, happy" for corporate, "dance, deephouse" for upbeat, "chillout" for lofi; cinematic came out as calm film
music rather than an epic trailer.

**Not checked: whether a person likes it.** No human has listened.

Known limits: 4/4 and constant tempo only; no vocals; synthetic strings and brass (take ACE-Step for a believable orchestra); ACE-Step output stops at 16 kHz.
