# Contributing

For people and agents. Read [the design contract](docs/internal/DESIGN.md) first: layers, storage, rules.

```bash
git clone https://github.com/Wauplin/hf-blender && cd hf-blender
uv sync && uv run pytest && uv run ruff check
uv run hf-blender --help            # the same program as `hf blender`, from your clone
```

The tests need neither Blender nor network nor money. A change that touches Blender must also be run on a small real scene.

**Rules**

1. **Numbers are measured.** Say when, on which GPU, with which scene and settings, and put the raw data in `benchmarks/data/`. Write "extrapolated" when it is.
   No superlatives.
2. **Look at the pictures** before you call them good, and at several consecutive frames before you call a motion good.
3. **Jobs**: always `--timeout`, and the labels `hf-blender=1` and `group=<project, or what it is for>`: `status`, `stop`, `costs` and the studio find jobs by them. Set `HF_BLENDER_LABELS="agent=<name>"` to mark yours: `hf blender stop --all` then stops only those. Leave nothing running.
4. **`main` always works**: `hf extensions install` takes its last commit.
5. **Original content only**: scenes, music and pictures made for this repository, or with a licence that allows it, named next to the file.
6. **Media** go to the public bucket `Wauplin/hf-blender-media`, not to git. Under 5 MB in a README, a new file name for each version, WebP linked to the MP4
   ([why](docs/platform.md#public-media-and-github)).
7. **Models**: link the card, say "check the licence for your use", and do not judge licences. A new model goes in `presets.toml` with measured seconds and prices, compared on the same inputs, looked at from behind.
8. **One home for each fact.** Link to it instead of copying it. The cost tables are generated: `benchmarks/cost_table.py --write`.

| Path | What |
|---|---|
| `src/hf_blender/` | the CLI. `planner.py` prices, `render.py` launches, `remote/` runs in the jobs |
| `src/hf_blender/film/`, `kit/`, `audio/` | films, scene helpers, sound: each works alone |
| `src/hf_blender/generate/` | `asset` and `song`: chooses the Space or a Job, price, takes, `assets/` and `audio/` |
| `src/hf_blender/recipes/` | what runs the models, the same code on a Space and on a Job: `assets`, `songs`, `motion`. `presets.toml` is the only table of models for `best` and `fast`. The two Spaces are built by `spaces/build.py` and deployed by `.github/workflows/spaces.yml` |
| `studio/` | the web page [hf-blender studio](https://wauplin-hf-blender-studio.static.hf.space). Plain files, deployed by `.github/workflows/studio.yml`. Try it with sample data: `node tests/studio/serve.mjs`. `node --test studio/test/*.js tests/studio/*.test.js` |
| `runtime/` | the Docker image |
| `benchmarks/` | scripts and raw data behind every number |
| `skills/hf-blender/` | what agents read |
| `examples/` | finished work, with what went wrong (`FRICTION.md`) |

A bug report helps most with the run id, `hf blender status <project> --json`, and the smallest scene that shows it.
