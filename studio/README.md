---
title: hf-blender studio
emoji: 🎬
colorFrom: yellow
colorTo: gray
sdk: static
app_file: index.html
pinned: true
license: apache-2.0
short_description: Your Blender films and pictures, their price, free space
hf_oauth: true
hf_oauth_scopes:
  - read-repos
  - write-repos
  - jobs
---

# hf-blender studio

**[Open the studio](https://wauplin-hf-blender-studio.static.hf.space)**: every project of your [hf-blender](https://github.com/Wauplin/hf-blender) bucket on one page. Watch the draft while the film renders and its shots as they arrive, look at your finished pictures at full size, compare versions, see the price and the time of each run and shot, follow live renders, and delete what a finished film no longer needs. Sign in with Hugging Face: it finds your bucket by itself.

## Two prices

**Film** is the film as it is now: each of its frames once, whichever run made it, and the run that finished it. **Pictures**: the same, each picture once. **With all tests** is everything the project spent: earlier versions, stills, estimates, failed runs. When a run left no price, the film says "not known".

## What it can reach

It is a static page: no server, no analytics. Your browser talks to huggingface.co, and to nobody else.

| Permission | Asked | Why |
|---|---|---|
| `read-repos` | when you sign in | read your bucket |
| `write-repos` | when you confirm a cleanup | delete the files that you saw; forgotten and revoked right after |
| `jobs` | when you ask to see the jobs | list the machines at work, and stop them |

Hugging Face has no permission for one bucket only. The reading token stays in this browser tab, the two others in memory.

## Work on it

No build and no dependency: the files here are the page. The source is [`studio/`](https://github.com/Wauplin/hf-blender/tree/main/studio) in the repository; this Space is a copy that [a workflow](https://github.com/Wauplin/hf-blender/blob/main/.github/workflows/studio.yml) replaces after each change on main. Change it there, not here.

```bash
node tests/studio/serve.mjs                             # the page on your machine, signed in with sample data
node --test studio/test/*.js tests/studio/*.test.js     # the rules of deletion, the listing, the cleanup, what is deployed
hf upload Wauplin/hf-blender-studio ./studio . --type space --delete "*"   # by hand, when the workflow cannot
```

All of `studio/` is public. Sample data live in `tests/studio/`, which is never uploaded.

What may be deleted is decided twice, in `js/plan.js` and in `src/hf_blender/cleanup.py` (`hf blender clean`), with the same cases: `tests/cleanup_cases.json`.
