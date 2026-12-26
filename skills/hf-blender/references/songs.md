# A song on given words, or music made by a model

It makes 4 takes. You cannot hear them, and no measure judges a voice: **give the user the links of all 4, say which one is suggested and why, and let them choose** (`assets pick`). Under a voice-over: `--instrumental`, or the free `mood` of [audio.md](audio.md).

```bash
hf blender song --lyrics monday.txt --style "bouncy indie pop, warm female voice, ukulele" --bpm 120
hf blender song --instrumental --style "calm felt piano, warm strings" --duration 30 --name calm
hf blender song --name monday --use take-3                       # another take, free
hf blender song --audio theirs.mp3 --lyrics theirs.txt           # a song that exists: only its beats and word times
```

About 2 minutes and $0.11. It prints the lines for `film.toml`: `[audio] file, beats` and `[captions] file`. The captions are whole lines in one box: leave their look alone unless asked. `film check` says how long the last shot must be to end with the song.
**Song first, film second**: lengths in beats (`"16b"`), then `ctx.beats`, `ctx.words`, `ctx.word("lamp")` in the shots.

Write lyrics that get sung:

- `[Verse]`, `[Chorus]` on their own lines. One line per sung line, 7 to 11 syllables. Your own words; no artist's name.
- **Few words**: 20 s = 3 lines, 45 s = 7. Too many words is why lines go missing. Leave out `--duration`: the length comes from the words.
- The word that matters goes in the chorus, never in the first line. Numbers in letters.
- Style: a genre, two to four instruments, one voice.

Read what it prints: missing words (more seconds, or fewer words, then again), an ending in silence, "no clear beat". Two things to check yourself: the first beat of the bar is wrong in one song out of five, by one beat;
the words listed as `unsure` in `song.json` have uncertain times. Not for Japanese word times.
All of it: [songs.md](https://raw.githubusercontent.com/Wauplin/hf-blender/main/docs/songs.md).
