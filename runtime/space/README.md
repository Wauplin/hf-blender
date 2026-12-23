---
title: hf-blender runtime
emoji: 🎬
colorFrom: gray
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
license: apache-2.0
short_description: Blender image for Hugging Face Jobs
---

Docker image with Blender 5.2 LTS, ffmpeg and Python libraries, to use as a Hugging Face Jobs image:

```bash
hf jobs run --flavor a10g-small --timeout 10m hf.co/spaces/Wauplin/hf-blender-runtime blender --version
```

Source and docs: https://github.com/Wauplin/hf-blender (`runtime/`).
