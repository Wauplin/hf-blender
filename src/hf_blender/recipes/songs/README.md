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
  - ACE-Music/acestep-v15-xl-sft-diffusers
  - KimberleyJSN/melbandroformer
  - SajayR/omniasr-ctc-300m-forced-aligner
  - CohereLabs/cohere-transcribe-2.0
---

Lyrics and a description become songs with a voice, several takes at a time, each with its beats and the time of every word. Made for
`hf blender song`, part of [hf-blender](https://github.com/Wauplin/hf-blender), where this folder comes from: change it there.

- **Files per take**: `take-1.song.flac` (48 kHz, -14 LUFS), `take-1.beats.json`, `take-1.captions.json` (words and how sure each is, lines, sections, words that are missing).
- **Two singers**: `turbo` is quick and often skips a line. On hard lyrics one take has 85 % of the words, the best of 4 has 94 %. `sft` has 96 % and 99 %,
  and takes longer. With `singer = "auto"`, a Job calls sft when no take of turbo is good enough. A Space only says so, in `enough`: then call again with
  `singer = "sft"`, or start a Job.
- **Nobody listens**: a machine checks the words, the length and the tempo. The first beat of the bar is right in 78 % of the cases.
- **A song made elsewhere**: give it with its lyrics. Nothing is generated, its words and beats are found. Its loudness stays; its length too, unless `duration` is given.
- **From a program**: `/plan` says the version and the GPU time that a call needs, `/make` takes `style`, `lyrics`, `audio` and `settings` and
  returns the files and a JSON with what was measured on each take.
- **On a GPU Job**, same code and same files: `recipes/shared/job.py`.
- **Your own copy**: duplicate this Space on ZeroGPU, then `export HF_BLENDER_SPACE_OWNER=<you>`. It needs no secret.
- **Privacy**: words and songs are deleted within about 20 minutes. Nothing else is kept.
- **Models**: [ACE-Step 1.5 XL turbo](https://huggingface.co/ACE-Music/acestep-v15-xl-turbo-diffusers) and
  [XL sft](https://huggingface.co/ACE-Music/acestep-v15-xl-sft-diffusers) sing,
  [Mel-Band RoFormer](https://huggingface.co/KimberleyJSN/melbandroformer) takes the voice out of the music,
  [omniASR CTC](https://huggingface.co/SajayR/omniasr-ctc-300m-forced-aligner) and
  [Cohere Transcribe](https://huggingface.co/CohereLabs/cohere-transcribe-2.0) find the words. Check the licence of each for your use.
