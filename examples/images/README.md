# Pictures

Four scenes for `hf scene image`. Each is one Python file with a `build(ctx)`: no downloaded model, no texture file. Copy one, change it, and look at it with `--draft`
(1 to 4 cents for all versions; a minute, or several when GPUs are busy).

| | |
|---|---|
| <img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/radio-tomato-16x9.webp" width="480" alt="A red pocket radio on red steps, with shadows of palm leaves"><br>**[product](product/radio.py)**: three colourways in three formats | <img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/book-nook.webp" width="480" alt="A lamplit alley in a wooden box between old books"><br>**[miniature](miniature/book_nook.py)**: a street in a box, in 8K ([detail](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/book-nook-detail.webp)) |
| <img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/tide.webp" width="360" alt="A poster of cut paper: a boat, a low sun, a whale"><br>**[poster](poster/tide.py)**: cut paper, A3 with its words ([detail](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/tide-detail.webp)) | <img src="https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/echeveria.webp" width="360" alt="A succulent in a stoneware pot, without background"><br>**[cutout](cutout/echeveria.py)**: no background, its shadow stays |

The other radios: [moss](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/radio-moss-16x9.webp),
[cobalt](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/radio-cobalt-16x9.webp),
[square](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/radio-cobalt-square.webp),
[story](https://huggingface.co/buckets/Wauplin/hf-scene-media/resolve/images/radio-tomato-story.webp).

## Commands

```bash
hf scene image examples/images/product/radio.py --vary colour=tomato,moss,cobalt --size 16:9,square,story
hf scene image examples/images/poster/tide.py --size a3 --text examples/images/poster/poster.toml
hf scene image examples/images/cutout/echeveria.py --transparent --size square
hf scene image examples/images/miniature/book_nook.py --size 8k
```

## Time and price

Measured on 25 December 2026, all on `rtx-pro-6000`, Cycles with 256 samples. The time is the wait from the command to the files; the price is that of all jobs.

| | Pictures | Pixels | GPUs | Wait | Price |
|---|---:|---|---:|---:|---:|
| radio | 9 | 3840x2160, 2160x2160, 2160x3840 | 5 | 1m08s | $0.459 |
| tide | 1 | 3508x4961 (A3, 300 dpi) | 1 | 1m12s | $0.093 |
| echeveria | 1 | 2160x2160 | 1 | 35s | $0.046 |
| book_nook | 1 | 7680x4320 | 1 | 2m07s | $0.140 |
| book_nook, `--size 4k` | 1 | 3840x2160 | 1 | 48s | $0.046 |

## What to look at in the code

- `radio.py`: one table of colours, `ctx.params["colour"]`; the palm shadows are leaves between the sun and the set, hidden from the camera. The radio stays in the middle
  square of the picture, so every format holds it.
- `tide.py`: outlines cut out of coloured sheets, with a white core at the cut. The sky and the sea floor are left free for the words of `poster.toml`.
- `echeveria.py`: leaves on a golden spiral. Its second light casts no shadow: a cut-out looks better with a single one.
- `book_nook.py`: the longest, about 390 lines, because every window, tile and flower is built there. `--vary haze=0,0.05,0.1` changes the air.
