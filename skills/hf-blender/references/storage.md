# Where things are

One private bucket per user, `<user>/blender-projects`, one folder per project (the name of the film folder, or `--project`).

| Path in the project | |
|---|---|
| `PROJECT.md` | what it is, the last run, how to go on. Read it first when you come back; you may add notes |
| `shots/<shot>-<hash8>/` | one version of a shot: source, assets, `frames/`, measurements |
| `runs/<date>-<time>-<name>-<id>/` | one iteration: `run.json` (settings, estimate, real time and cost), `source/`, `out/`, `logs/`. While it renders, each finished shot is in `out/shots/` |
| `latest/` | `draft.mp4`, `film.mp4`, `stills/`, `images/` (finished pictures): the last of each, always at the same address. These are the links to give |
| `source/` | the film folder, as `hf blender film push` sent it |
| `bakes/`, `audio/`, `assets/` | simulations, sound, what `--assets` was |

```bash
hf blender projects                       # all; `hf blender projects my-film`: its runs, with their price
hf blender costs my-film                  # real bills per run
hf buckets list <user>/blender-projects/my-film/runs
hf buckets sync hf://buckets/<user>/blender-projects/my-film/runs/<run>/out ./out     # get the files of a run
```

- **Get the frames**: `hf blender frames <project> [run id] --out frames`, or `--frames-out frames` on `hf blender render`. No video wanted: `render ... --finish none`.
- **Come back to a project**: the folder on disk is the master copy. If it is gone, `runs/<run>/source/` has the exact files of that run.
- **Reuse is by content**: put a shot back as it was and its frames are found again, free.
- **Every frame is kept in the bucket**, those of drafts too. Never delete the frames of a film that is not finished: they are what makes the next change cheap.
- **Clean up** only when the user asks, it cannot be undone. `hf blender clean my-film --level versions --dry-run` says what goes and what it costs to render it again. Repeat that, wait for the yes, then `--yes` instead of `--dry-run`.
  `tidy`: tests only. `takes`: also the frames that a later version replaced. `films`: all frames, so any later change renders again. Films, source and prices always stay.
- **Show the user** their projects: <https://wauplin-hf-blender-studio.static.hf.space>. They sign in, watch, compare, see prices, clean up.
- **Private by default.** A bucket that is already public is only warned about (`init`, `doctor`), not refused: stop and tell the user. To publish, copy only `out/` to a public bucket or repo that the user names.
