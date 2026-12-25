---
title: hf-blender assets
emoji: 🪑
colorFrom: yellow
colorTo: red
sdk: gradio
sdk_version: 6.34.0
python_version: "3.12"
app_file: app.py
startup_duration_timeout: 1h
short_description: A photo in, a textured 3D asset (GLB) out
models:
  - microsoft/TRELLIS.2-4B
  - timm/vit_large_patch16_dinov3.lvd1689m
  - ZhengPeng7/BiRefNet
---

A photo of one object becomes a textured GLB. Made for `hf blender asset make`, part of [hf-blender](https://github.com/Wauplin/hf-blender),
where this folder comes from: change it there.

- **From a program**: `/plan` says the version and the GPU time that a call needs, `/make` takes `image` and `settings` and returns the files and a
  JSON with models, settings, seed and seconds.
- **On a GPU Job**, same code. The same seed gives a slightly different object there: `hf jobs run --flavor rtx-pro-6000 ... hf.co/spaces/<this Space> python job.py request.json`.
- **Your own copy**: duplicate this Space on ZeroGPU, then `export HF_BLENDER_SPACE_OWNER=<you>`. It needs no secret.
- **Privacy**: pictures and assets are deleted within about 20 minutes. Nothing else is kept.
- **Models**: [TRELLIS.2](https://huggingface.co/microsoft/TRELLIS.2-4B), [DINOv3 in timm](https://huggingface.co/timm/vit_large_patch16_dinov3.lvd1689m),
  [BiRefNet](https://huggingface.co/ZhengPeng7/BiRefNet). Check the licence of each model for your use.
