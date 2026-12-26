# For agents

- To **make a picture or a video**: follow [skills/hf-scene/SKILL.md](skills/hf-scene/SKILL.md). You do not need this clone.
  Before all others: **ask what will be decided and which dimensions are known, and never invent one silently**; send a cheap draft before any full-price render (`hf scene image --draft`, `hf scene draft`);
  **never write your own farm over raw `hf jobs`**: the tool shares the work between many GPUs by itself, also for an existing `.blend` with scripts, or for any command (`hf scene run`).
- To **change this repository**: [CONTRIBUTING.md](CONTRIBUTING.md), then [docs/internal/DESIGN.md](docs/internal/DESIGN.md).
- Jobs cost the user real money: `--timeout`, `--max-usd`, the labels `hf-scene=1` and `group=<project>`, and `hf scene status` before you finish.
