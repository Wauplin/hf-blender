# Friction met while making this film

Ranked by the time, money or quality each one cost. Made on 2026-12-24.

## Fixed along the way

1. **Captions of a narration were pasted into `film.toml`** and pasted again, with their style, after each recording. Now `[captions]` with `file = "audio/captions.json"`.
2. **The plate of a caption had the size of the longest group of its line**: a two-line box around "a film.". It now fits the words on screen.
3. **Captions left a word alone** ("on Hugging Face / Jobs."). They break at phrases, in even parts, like the `.srt` of `narrate.py`.
4. A test failed as soon as a new film had a `.flac` in its `audio/` folder.
5. Undocumented: how to say a name in one way and write it in another (`[hf-blender](/.../)`), and the order of work (record, place the shots, record again with times).

## Open, most expensive first

1. **A film without measurements runs one Blender per GPU, silently.** Two lines had changed since the estimate, I gave the fleet by hand, and the render cost over twice its price: $0.46 for 898 frames, stopped by `--max-usd`,
   against $0.18 for the whole film with four Blenders. The same day a changed shot started to borrow its last times, which hides most of it. The message now says it, but the default is still 1.
2. **Shots do not know when they start in the film.** A camera that runs through the cuts needs a clock, so `timing.py` repeats the durations of `film.toml` and `tools/check.py` compares them.
   `ctx.film_start` (sent only to the scripts that use it, like `ctx.beats`) would do.
3. **Post on `cpu-performance` for a change of one word: $0.063 for 56 s**, a third of the price of the film. The trade of time against money (`--time-value`) is right for a render, too rich for a text.
4. **The narration goes around by hand**: upload the lines, run a job with a long command, download, convert to flac, mix with a script. `hf blender film narrate` could take `[[line]]` of `film.toml` and do all of it.
5. **Lines are placed by hand.** `narrate.py` warns when a line overlaps the next one, but nothing tells that a line runs over its shot.
6. The animatic took 1m46s because one of three T4 never came: motion is what one waits for most often.
7. The estimate in Cycles warned about motion blur on meshes that a Boolean modifier cuts in each frame. Right and useful; the kit could offer such a paper cut-out without a modifier.
8. The kit has no cut paper: outlines with a thickness and a colour per piece, joined in one mesh. `shots/craft.py` (`Sheets`) is a candidate, also `rounded`, `waves` and `words`.

## What worked well

- 31 finished pictures for seven cents, then an animatic: the full render only asked for small corrections.
- Reused frames with a sentence that says which file made the others obsolete.
- Estimates: the four renders with one were within 13% in time, and three of the four at the announced cent.
- Kokoro's word times: good enough to start an animation on a word.
