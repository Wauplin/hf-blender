# For agents

- To **make a video**: follow [skills/hf-scene/SKILL.md](skills/hf-scene/SKILL.md). You do not need this clone.
  Two rules before all others: **send the user a raw draft of the whole film, with sound and text, before any full-price render** (`hf scene draft`), and go on without waiting;
  **never write your own farm over raw `hf jobs`**: the tool shares the work between many GPUs by itself, also for an existing `.blend` with scripts, or for any command (`hf scene run`).
- To **change this repository**: [CONTRIBUTING.md](CONTRIBUTING.md), then [docs/internal/DESIGN.md](docs/internal/DESIGN.md).
- Jobs cost the user real money: `--timeout`, `--max-usd`, the labels `hf-scene=1` and `group=<project>`, and `hf scene status` before you finish.
