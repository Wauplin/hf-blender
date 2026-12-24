# runtime: the Blender image

`cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1` is a public image on the [Hugging Face container registry](https://huggingface.co/containers/Wauplin/hf-blender-runtime).
Anyone's jobs can use it, without a token. Source: `runtime/image/`.

```bash
hf jobs run --flavor t4-small --timeout 10m -l hf-blender=1 \
  cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1 \
  blender -b --factory-startup --gpu-backend vulkan -P my_scene.py
```

Contents: Blender 5.2.6 LTS (`blender`), ffmpeg with libx264/libx265/NVENC, Mesa software GL and Vulkan, xvfb.

**One python.** `python3` *is* Blender's own Python 3.13, so `import numpy, PIL, cv2, scipy, soundfile, huggingface_hub`
works both inside Blender scripts and in standalone tools. `bpy` exists only inside `blender -P`.

**EEVEE renders on the GPU**, headless, on every HF GPU flavor: pass `--gpu-backend vulkan` *before* `-P`. No display, no xvfb, no
environment variable. HF Jobs inject NVIDIA's EGL, Vulkan and OptiX libraries into any image (`NVIDIA_DRIVER_CAPABILITIES` is reserved: `-e` with it is refused).
Do not wrap Blender in `xvfb-run`: that run did not finish a frame in 90 s. Prove the GPU from a script:

```python
import gpu; gpu.init(); print(gpu.platform.renderer_get())   # "Tesla T4", never "llvmpipe"
```

**Cycles** must be told to use the GPU (OPTIX and CUDA are both available):

```python
p = bpy.context.preferences.addons["cycles"].preferences
p.compute_device_type = "OPTIX"; p.get_devices()
for d in p.devices: d.use = d.type == "OPTIX"
bpy.context.scene.cycles.device = "GPU"
```

Fonts (OFL, `/usr/share/fonts`): Inter, Montserrat, Bebas Neue, JetBrains Mono, Lato, DM Serif Display, Anton. `fc-list` prints paths.

## Measurements

These are about the image: which GPU works, first frames, versions. **They do not say how EEVEE compares with Cycles**: that is one scene of 196 monkeys, and 128 samples where
32 often do. On other scenes the gap goes from none to 47 times, and the look decides first: [docs/optimization.md](../docs/optimization.md#eevee-or-cycles). For the choice of a
GPU: [docs/hardware.md](../docs/hardware.md).

2026-12-23, Blender 5.2.6, 1920x1080, `runtime/bench/scene.py` (196 subdivided monkeys, 6 materials, 2 area lights, depth of field), PNG written,
persistent data on. One job per flavor. Seconds per frame are for frames after the first; dollars are frame time x list price, without job start or the
minute rounding of `docs/platform.md`. Your scene will differ: run an estimate. Raw data: `benchmarks/data/runtime_*.json`.

| Flavor | EEVEE 64 spp | $/1000 frames | EEVEE + raytracing | Cycles OPTIX 128 spp + denoise | $/1000 frames | Cycles CUDA |
|---|---|---|---|---|---|---|
| t4-small | 1.75 s | $0.19 | 2.24 s | 28.6 s | $3.17 | 47.6 s |
| l4x1 | 0.83 s | $0.18 | 1.06 s | 11.7 s | $2.59 | 21.0 s |
| a10g-small | 0.80 s | $0.22 | 0.94 s | 11.3 s | $3.13 | 17.8 s |
| l40sx1 | 0.48 s | $0.24 | 0.57 s | 4.2 s | $2.10 | 6.9 s |
| rtx-pro-6000 | 0.44 s | $0.33 | 0.50 s | 3.3 s | $2.50 | 6.4 s |
| a100-large | 1.2 s | $0.82 | 1.34 s | 14.3 s | $9.96 | 14.4 s |
| h200 | 4.0 s | $5.56 | 3.86 s | 9.5 s | $13.2 | 10.1 s |

- A100 and H200 have no RT cores and are poor at graphics: never use them for Blender.
- EEVEE without a GPU (Mesa llvmpipe): 78 s per frame on cpu-performance, over 160 s for the first frame on cpu-upgrade. Workbench on CPU: 24 to 37 s; on T4: 0.5 s.
- EEVEE glass looks opaque, even with raytracing on, until you also set `material.use_raytrace_refraction = True` (2.7 s instead of 2.2 s per frame on T4, one run). Emissive objects barely light their surroundings.

**First frame of a fresh job** (kernels and shaders to compile), and what the caches baked in the image bring:

| Flavor | EEVEE Vulkan | baked | EEVEE OpenGL (not baked) | Cycles OPTIX | baked |
|---|---|---|---|---|---|
| t4-small | 20.8 s | 3.7 s | 26.7 s | 30.8 s | 31.7 s |
| l4x1 | 10.9 s | 2.2 s | 15.6 s | 13.5 s | 12.4 s |
| a10g-small | 16.3 s | 2.7 s | 23.0 s | 13.5 s | 13.1 s |
| l40sx1 | 10.7 s | 1.9 s | 15.4 s | 6.0 s | 5.8 s |
| rtx-pro-6000 | 7.8 s | 1.9 s | 15.0 s | 11.0 s | 4.8 s |
| a100-large | 20.0 s | 3.4 s | 22.6 s | over 300 s | 16.4 s |
| h200 | 14.7 s | 5.6 s | 18.6 s | 254 s | 11.6 s |

Blender ships no CUDA kernel for A100 and H200, so the driver compiled it in every job; the image contains both. The shader caches depend on the driver
(620.73.04; 595.112.13 on A100 and H200): after a driver change they are ignored and the first frame is slow again until they are re-made.
Shaders of your own materials are still compiled once per job. They live in `/root/.cache`: keep `HOME=/root` and `XDG_CACHE_HOME` unset.

**Job start** (creation to `started_at`, which includes the image pull; 2026-12-24, from `cr.hf.co`): 4 to 5 s when the machine has the image.
When it does not (825 MB to pull): 9 to 17 s on cpu-upgrade, 11 to 15 s on rtx-pro-6000 (34 s once, for 4 jobs pulling at once on one machine), 14 to 19 s on t4-small.
Minutes when no machine is free (l4x1 up to 6 min, l40sx1 up to 15 min). Ten rtx-pro-6000 jobs created at once, on machines that had the image, all started within 6 s.
Then `blender --version` takes 0.1 s, an empty background Blender 1.4 to 2 s. The job ends 2 s after the command, sometimes 10 to 13 s. What is billed: `docs/platform.md`.
The same image in a Docker Space started 1 to 4 s sooner, warm or cold; EEVEE frames were identical, and Cycles frames differed by 1/255 at most, like two runs of one image.

**Blender 5.2.6 against 4.5.18** (Cycles OPTIX, same scene, same job, 2 runs each, seconds per frame): t4-small 28.7 / 28.7, a10g-small 11.3 / 10.9,
l40sx1 4.2 / 4.4, rtx-pro-6000 3.3 / 3.0. Between 6% faster and 8% slower: speed is no reason to choose. EEVEE frames take the same time, but the first one
took 21 to 33 s in 4.5 (OpenGL, no cache). `download.blender.org` returned something else than the archive to 2 of 3 jobs: use a mirror and check the sha256.

## Which image `hf blender` uses

`DEFAULT_IMAGE` in `src/hf_blender/jobs.py`: a version tag **and its digest**, so a push to the registry never changes a render.
`HF_BLENDER_IMAGE=<any image> hf blender ...` takes another one. Its frames are kept apart: finished frames are found by `spec.ENVIRONMENT`
(`blender-5.2.6`) for the default image, wherever it is stored, and by the address for any other.

Tags are `<Blender version>-<build>` and are never replaced; `latest` moves. Never remove a tag that a release pins: the registry deletes images without a tag.

## Update the image

1. Change `runtime/image/Dockerfile` and raise `runtime/image/VERSION` (`5.2.6-1` to `5.2.6-2`).
2. Push to `main`: the [image workflow](../.github/workflows/image.yml) builds it, and publishes a version that does not exist yet. The run's summary gives the digest.
3. Render a few stills with `HF_BLENDER_IMAGE=<tag@digest>` and compare. Then write tag and digest in `DEFAULT_IMAGE`; if finished frames would look different, also change `spec.ENVIRONMENT`.

Once per registry repository, its owner lets the workflow push, without any stored secret: in the
[repository's settings](https://huggingface.co/containers/Wauplin/hf-blender-runtime/settings), **Trusted Publishers**, add GitHub Actions with
`repository` = `Wauplin/hf-blender`, `branch` = `main`, `workflow` = `image.yml`.

Without GitHub, and without Docker, build it in a job (2 min 30 s on cpu-upgrade):

```bash
hf extensions install hf-containers
hf buckets sync runtime/image hf://buckets/<user>/<bucket>/image
hf containers build --job --flavor cpu-upgrade --timeout 30m -t cr.hf.co/wauplin/hf-blender-runtime:5.2.6-2 hf://buckets/<user>/<bucket>/image
```

The caches (`warm-cache-*.tar.gz`) are in the public bucket `Wauplin/hf-blender-media`. To re-make them: `runtime/bench/make_kernels.sh` in a job (only for a new Blender),
`python3 plans.py cache_make`, download the `cache-*.tar`, `python3 merge_cache.py <folder>`, upload the file under a new name, and give its address and sha256 to the Dockerfile.
With a new Blender version also change the paths in `merge_cache.py`.
