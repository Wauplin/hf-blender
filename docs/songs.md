# Songs and generated music

```bash
hf blender song --lyrics monday.txt --style "bouncy indie pop, warm female voice, ukulele"          # audio/monday/song.flac
hf blender song --instrumental --style "calm felt piano, warm strings" --duration 30 --name calm    # music without a voice
```

Type them in the folder of your film (or add `--project my-film`). The command ends with the lines for `film.toml`:

```toml
[audio]
file = "audio/monday/song.flac"
beats = "audio/monday/beats.json"        # ctx.beats in the shots, durations like "8b"

[captions]
file = "audio/monday/captions.json"      # each line on screen while it is sung; ctx.words and ctx.word("lamp") in the shots
```

[![A brass lamp on a desk dances and sings, with the lyrics as captions](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/generate/monday-lamp-v1.webp)](https://huggingface.co/buckets/Wauplin/hf-blender-media/resolve/generate/monday-lamp-v1.mp4)

*Lyrics, a sentence for the lamp, 27 lines of Python. The lamp moves with `kit.asset.groove(lamp, ctx.beats)` and `kit.asset.sing(lamp, ctx.words)`, see [assets.md](assets.md).*

**When not to**: under a voice-over take an instrumental, sung words fight spoken ones. For a simple bed that follows the cuts, `[audio] mood = "playful"` is free and exact: [audio.md](audio.md).

## What you get

`audio/<name>/`: `song.flac` (48 kHz stereo, -14 LUFS), `beats.json`, `captions.json` (the time of every word), `lyrics.txt`, `song.json` (models, settings, seeds, price, every take).

**Nobody listened.** Four takes are made, the most for one command; the chosen one measures best: words sung, then tempo, ending, silences. That says nothing about taste. Send the user the links of the takes, then choose: `hf blender song --name monday --use take-3`, free.
It says which words are missing, and `song.json` lists the words whose time is not sure (`unsure`): do not cut on those.

| Measured on 25 December 2026, from Enter to the files | Time | Price |
|---|---|---|
| Space, four takes of 24 to 30 s | 50 to 60 s | $0, 8 to 14 s of quota |
| Job, four takes of 20 to 43 s | 1m55s to 2m10s | $0.09 |

As for assets, `--on auto` takes the Space while your ZeroGPU day lasts, else a Job, and says so.

**Two singers.** The first is quick and sometimes skips a line. When none of its takes has all the words, a second one tries, slower and more careful: on a Job in the same run (30 s and $0.02 more), on the Space in a second call.
`--preset fast` leaves it out. On four hard songs, words heard by a speech recogniser:

| | one take | best of 4 |
|---|---|---|
| ACE-Step 1.5 XL turbo (96 takes) | 85 % | 94 % |
| ACE-Step 1.5 XL sft (48 takes) | 96 % | 99 % |

## Lyrics that get sung

1. **Not too many words**: this is why lines disappear. 1.5 syllables per second of song, 2.6 for a rap. In 20 s, 3 lines of 9 syllables; in 45 s, 7. Without `--duration` the length comes from the lyrics; with too little time a warning says it before you pay.
2. `[Verse]`, `[Chorus]`, `[Bridge]` on lines of their own: without them one word in ten is lost.
3. One line per sung line, 7 to 11 syllables. A repeated chorus is written out. Numbers in letters. Backing voices in (parentheses).
4. The word that matters goes in the chorus, never in the first line.
5. The style: a genre, two to four instruments, **one voice**. Words still missing? Only the genre and the voice. Tempo, key and language have their options: `--bpm 120`, `--key "A minor"`, `--language fr` (guessed from the words, and printed).
6. Your own words: no existing lyrics, no name of an artist.

A line is still missing: more seconds (30 % more gave 6 points), then other takes. More steps do not help.

## Length and beats

- 10 to 240 s, lyrics of at most 6,000 letters. `--duration 30` is exact to the sample: whole bars without a voice are taken out, never a word. One take in five then ends over 2 s early, in silence (a warning says so). **Better: make the song first, then cut the film to it.**
- A bar with a round length is easier: 120 bpm = 2 s, 96 = 2.5 s, 80 = 3 s. `--bpm` was right within 2 % in 183 of 184 takes. Cut on the beats of `beats.json`, not on the tempo you asked.
- **The first beat of the bar is right in 78 % of the cases**, else one beat off: check it against the picture. "No clear beat" is common in slow music.
- **The song is longer than the film?** `film check` says the length that the last shot needs for both to end together.
- Word times: median error 16 ms in English and 18 ms in French, on synthetic songs with known times; 97 % and 94.5 % within 100 ms. Enough for captions and gestures.
- English and French were tested most, Spanish and German on one song each. **Japanese: do not use the word times.**
- `sung` in `song.json` is not a proof: the words are looked for, not written down by a listener. For a name or a joke that must be there, listen.

## A song made elsewhere

`hf blender song --audio demo.mp3 --lyrics demo.txt` finds its beats and the times of its words (without lyrics: the beats) and gives the same files. The sound is not changed.

## The models

Check the licence of each one for your use: [ACE-Step 1.5 XL turbo](https://huggingface.co/ACE-Music/acestep-v15-xl-turbo-diffusers) and [sft](https://huggingface.co/ACE-Music/acestep-v15-xl-sft-diffusers) sing,
[Mel-band RoFormer](https://huggingface.co/KimberleyJSN/melbandroformer) takes the voice out, [omniASR CTC](https://huggingface.co/SajayR/omniasr-ctc-300m-forced-aligner) and
[Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) find the words. Nine song models were compared; these two kept the length and the tempo.
Another model: `--preset mine.py` or `--preset owner/space`, as for [assets](assets.md#another-model); its files are `song.flac`, `beats.json`, `captions.json`, and it has the settings `duration`, `bpm`, `key`, `language`, `takes` and `seed`. Your copy of our Space: `HF_BLENDER_SPACE_OWNER`.
Raw data: [song_runs.json](../benchmarks/data/song_runs.json).
