# runtime: the Blender image

`hf.co/spaces/Wauplin/hf-blender-runtime` is a public Docker Space used as a job image. Source: `runtime/space/`.

```bash
hf jobs run --flavor t4-small --timeout 10m -l hf-blender=1 \
  hf.co/spaces/Wauplin/hf-blender-runtime \
  blender -b --factory-startup --gpu-backend vulkan -P my_scene.py
```

Contents: Blender 5.2.6 LTS (`blender`), ffmpeg with libx264/libx265/NVENC, Mesa software GL and Vulkan, xvfb.

**One python.** `python3` *is* Blender's own Python 3.13, so `import numpy, PIL, cv2, scipy, soundfile, huggingface_hub`
works both inside Blender scripts and in standalone tools. `bpy` exists only inside `blender -P`.

**EEVEE renders on the GPU**, headless, with no display and no xvfb: pass `--gpu-backend vulkan` before `-P`. The image sets
`NVIDIA_DRIVER_CAPABILITIES=all`, which is what makes the container get NVIDIA's graphics libraries. Custom images need that variable too.

**Cycles** must be told to use the GPU (OPTIX and CUDA are both available):

```python
p = bpy.context.preferences.addons["cycles"].preferences
p.compute_device_type = "OPTIX"
p.get_devices()
for d in p.devices:
    d.use = d.type == "OPTIX"
bpy.context.scene.cycles.device = "GPU"
```

Fonts (OFL, `/usr/share/fonts`): Inter, Montserrat, Bebas Neue, JetBrains Mono, Lato, DM Serif Display, Anton. `fc-list` prints paths.

Update: edit `runtime/space/`, then `hf upload Wauplin/hf-blender-runtime runtime/space . --type space` (builds in about 3 minutes).
