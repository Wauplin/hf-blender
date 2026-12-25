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
short_description: A photo or a sentence in, a textured 3D asset out
models:
  - Comfy-Org/Pixal3D
  - Comfy-Org/SDForcer
  - Comfy-Org/BiRefNet
  - Comfy-Org/MoGe
  - Comfy-Org/Z-Image-Turbo
---

A photo of one object, or a sentence, becomes a textured GLB that stands on the ground. Made for `hf blender asset make`, part of
[hf-blender](https://github.com/Wauplin/hf-blender), where this folder comes from: change it there.

- **From a program**: `/plan` says the version and the GPU time that a call needs, `/make` takes `image` or `text`, and `settings`, and returns
  the files and a JSON with models, settings, seed, seconds and warnings.
- **On a GPU Job**, same code: `bash job.sh assets requests.json` in a folder with the recipes of hf-blender.
- **Your own copy**: duplicate this Space on ZeroGPU, then `export HF_BLENDER_SPACE_OWNER=<you>`. It needs no secret.
- **Privacy**: pictures and assets are deleted within about 20 minutes. Nothing else is kept.
- **Models**: [Pixal3D](https://huggingface.co/Comfy-Org/Pixal3D), [Qwen-Image 2.1 with SUPRA-Tex](https://huggingface.co/Comfy-Org/SDForcer),
  [BiRefNet](https://huggingface.co/Comfy-Org/BiRefNet), [MoGe](https://huggingface.co/Comfy-Org/MoGe),
  [Z-Image-Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo). They run with the code of [ComfyUI](https://github.com/comfyanonymous/ComfyUI).
  Check the licence of each model for your use.
