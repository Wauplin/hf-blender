# How hf-blender works, in 39 s

[![Highlight](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-highlight-v1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-v1.mp4)

An explainer with a voice, word-timed captions and measured numbers. 1080p, 30 fps, 16:9. **Rendering it whole cost $0.18 and took 2m52s on one GPU.**

[Film](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-v1.mp4) (28 MB),
[lighter copy](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-social-v1.mp4),
[poster](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-poster-v1.jpg),
[contact sheet](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-contact-v1.jpg),
[highlight as GIF](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/films/how-it-works/how-it-works-highlight-v1.gif)

## Storyboard

One board, six places joined by a strip of film in a closed loop. The camera never cuts: a shot starts exactly where the last one stops, and a paper boat sails ahead of it.

| Seconds | Shot | The voice says | What moves |
|---|---|---|---|
| 0 - 5.4 | `write` | Tell an agent what you want to see. It writes the scene. | A wish drops on the board. Each line of code makes one part of a paper theatre |
| 5.4 - 10.8 | `price` | Before the render, five sample frames set a price: ninety-two cents. | Five of 120 slides leave their rack and get a picture; a ticket is printed |
| 10.8 - 16.2 | `fleet` | Then a fleet of GPUs pulls frames, one after the other, until none are left. | Five machines make 115 frames, 23 each. Every one of them is on screen |
| 16.2 - 21 | `film` | Each frame lands in a bucket, and the bucket becomes a film. | The frames fall in, run out as a strip, and the theatre plays |
| 21 - 27.6 | `bill` | The bill: ninety-two cents. In ten test runs, seven landed within eight percent of the estimate. | Ten pairs of bars, the three misses in red |
| 27.6 - 32.4 | `change` | Change one shot, and only that shot renders again. | One column of a contact sheet turns to night |
| 32.4 - 39 | `loop` | hf-blender. Blender films, on Hugging Face Jobs. | The camera rises: the six places are one loop |

## Every number on screen

`tools/check.py` compares those of the ten runs, and the times of the shots, with the data.

| On screen | Measured | Source |
|---|---|---|
| 120 frames, 5 sampled, 5 x RTX PRO 6000 | run `glass`, 2026-12-23 | `benchmarks/data/hardware_fleets.json` |
| estimate $0.92, 3 min 35 s | $0.9167, 214.7 s | same |
| paid $0.92 (0%) | $0.9187 | same |
| 115 frames, 23 per machine | 23, 23, 23, 23, 23 | same |
| ten bars, -33% to +26%, seven within 8% | all ten runs of the file | same |
| 1 shot of 7, 144 of 1,170 frames, $0.09 | run `20261224-0152-film-5328` of this film, $0.0917 | `benchmarks/data/how_it_works_runs.json` |

The `glass` run was chosen because its story is simple, and its estimate was one of the best of the ten: that is why the other nine are shown too.
It rendered a glass scene, not the paper boat, and the 3 min 36 s it took are played in 4.3 s. The sample itself is not free: its price is not in the $0.92.

## What it cost

EEVEE, quality `social`, motion blur on, all on 2026-12-24 (`benchmarks/data/how_it_works_runs.json`).

| Run | Frames | Fleet | Estimate (p90) | Actual |
|---|---|---|---|---|
| **The whole film** | 1,135 + 35 from the probe | 1 x rtx-pro-6000, 4 Blenders | 2m59s, $0.183 ($0.183) | **2m52s, $0.183** |
| One shot changed | 144, 1,026 reused | same | 1m10s, $0.092 ($0.138) | 1m08s, $0.092 |
| First shot retimed (3 shots see it) | 520, 650 reused | same | 1m44s, $0.138 ($0.138) | 1m50s, $0.138 |
| Only a text changed | 0 | cpu-performance | | 56 s, $0.063 |
| First try, stopped by `--max-usd` | 898 | 2 x rtx-pro-6000, **1** Blender each | none | $0.461 |

The same film in Cycles was estimated at $0.90 (p90 $1.10). [In this scene of matte paper the two are hard to tell apart](#look), so EEVEE it is.

| The whole project | **$1.70** |
|---|---|
| Stills, 6 runs | $0.07 |
| Animatic, 237 frames at 480p | $0.03 |
| Estimates, 4 (one of them for Cycles) | $0.53 |
| Renders, 6 | $1.07 |

Voice and checks were five jobs on `cpu-upgrade`, under a cent and not in this total.

## Look

Lilac board with printed dots (they show how fast the camera goes), cobalt, coral, butter and jade; matte paper and soft plastic with round edges, one low warm sun, Space Grotesk.
Everything is built by the code of this folder: no texture, no model.

## Make it

```bash
hf blender film check .
hf blender film estimate . --probe rtx-pro-6000
hf blender film render . --max-usd 0.45
```

After a change of the words (see the header of `src/hf_blender/audio/narrate.py`; [docs/audio.md](../../../docs/audio.md#narration-and-word-by-word-captions)):

```bash
hf buckets cp audio/narration.txt hf://buckets/<user>/blender-projects/how-it-works/audio/narration.txt
hf jobs uv run --flavor cpu-upgrade --timeout 15m -l hf-blender=1 -v hf://buckets/<user>/blender-projects/how-it-works/audio:/out \
  ../../../src/hf_blender/audio/narrate.py --out /out --duration 39 --lines-file /out/narration.txt
# bring captions.json and narration.wav (as narration.flac) back to audio/, then
uv run --with numpy --with scipy --with soundfile python audio/make_audio.py
python tools/check.py
```

| | |
|---|---|
| `shots/timing.py` | the clock: starts of the shots, places, camera, boat |
| `shots/world.py` | board, strip, light, camera: what all shots share |
| `shots/at_*.py` | the six places and the title; a shot builds those that its camera sees |
| `shots/craft.py`, `frames.py` | cut paper, plastic, type; the little film as cards and as a theatre |
| `audio/make_audio.py` | music, a sound for each frame, the voice on top |

## Checked, and known flaws

- Captions against sound: Whisper listened to the finished MP4, music included, and heard 73 of 82 words as written (the others are spellings: "$0.92", "8%", "HF"), a median 43 ms from the captions, 105 ms at the 90th percentile.
  -14 LUFS, peak -1.3 dBTP. **No person has listened to the voice or the music.**
- On a phone the captions, prices and titles read well; "RTX PRO 6000" on the machines and the labels of the final view do not.
- The blank frames that rush to the machines overlap into a white cloud.
- Only 16:9. The places are 10 units wide, so a vertical film needs another layout, not another crop.
- A change of a place renders again every shot that sees it (up to four), unless the change is in the file of the shot. That is the price of a camera that never cuts.
