# For agents

- To **make a video**: follow [skills/hf-blender/SKILL.md](skills/hf-blender/SKILL.md). You do not need this clone.
  Two rules before all others: **send the user a raw draft of the whole film, with sound and text, before any full-price render** (`hf blender film draft`), and go on without waiting;
  **never write your own farm over raw `hf jobs`**: the tool shares the work between many GPUs by itself, also for an existing `.blend` with scripts, or for any command (`hf blender run`).
- To **change this repository**: [CONTRIBUTING.md](CONTRIBUTING.md), then [docs/internal/DESIGN.md](docs/internal/DESIGN.md).
- Jobs cost the user real money: `--timeout`, `--max-usd`, the labels `hf-blender=1` and `group=<project>`, and `hf blender status` before you finish.
