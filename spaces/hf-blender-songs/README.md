---
title: hf-blender songs
emoji: 🎙️
colorFrom: yellow
colorTo: red
sdk: gradio
sdk_version: 6.34.0
python_version: "3.12"
app_file: app.py
startup_duration_timeout: 1h
short_description: Lyrics and a style in, sung songs out
models:
  - ACE-Music/acestep-v15-xl-turbo-diffusers
---

Lyrics and a description become songs with a voice, several takes at a time. Made for `hf blender song`, part of
[hf-blender](https://github.com/Wauplin/hf-blender), where this folder comes from: change it there.

- **From a program**: `/plan` says the version and the GPU time that a call needs, `/make` takes `style`, `lyrics` and `settings` and returns the
  FLAC files and a JSON with model, settings, seeds and seconds.
- **On a GPU Job**, same code and same files: `hf jobs run --flavor rtx-pro-6000 ... hf.co/spaces/<this Space> python job.py request.json`.
- **Your own copy**: duplicate this Space on ZeroGPU, then `export HF_BLENDER_SPACE_OWNER=<you>`. It needs no secret.
- **Privacy**: words and songs are deleted within about 20 minutes. Nothing else is kept.
- **Model**: [ACE-Step 1.5 XL turbo](https://huggingface.co/ACE-Music/acestep-v15-xl-turbo-diffusers). Check its licence for your use.
