"""python3 plans.py <plan>: the experiments of docs in runtime/README.md."""
import os, sys
from launch import IMAGE, launch
GPUS = ["t4-small", "l4x1", "a10g-small", "l40sx1", "rtx-pro-6000", "a100-large", "h200"]
V, G = ["--gpu-backend", "vulkan"], ["--gpu-backend", "opengl"]
EE = dict(engine="eevee", samples=64, frames=6)
CY = dict(engine="cycles", samples=128, frames=3)
LVP = {"VK_DRIVER_FILES": "/usr/share/vulkan/icd.d/lvp_icd.json", "VK_ICD_FILENAMES": "/usr/share/vulkan/icd.d/lvp_icd.json"}
MESA = {"__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json", "LIBGL_ALWAYS_SOFTWARE": "1"}

def eevee(): return [dict(flavor=f, tag="eevee", steps=[
    dict(name="vulkan_cold", args=V, cfg=EE), dict(name="vulkan_again", args=V, cfg=EE),
    dict(name="vulkan_raytracing", args=V, cfg={**EE, "raytracing": True}),
    dict(name="opengl_cold", args=G, cfg=EE), dict(name="opengl_again", args=G, cfg=EE),
    dict(name="workbench", args=V, cfg=dict(engine="workbench", frames=6)),
    dict(name="caches", sh="du -sh ~/.cache/* ~/.cache/*/* ~/.nv 2>/dev/null")]) for f in GPUS]

def eevee_cpu(): return [dict(flavor=f, tag="eevee-cpu", timeout="12m", steps=[
    dict(name="llvmpipe_vulkan", args=V, env=LVP, cfg={**EE, "frames": 2}, timeout=240),
    dict(name="llvmpipe_opengl", args=G, env=MESA, cfg={**EE, "frames": 2}, timeout=240),
    dict(name="workbench_vulkan", args=V, env=LVP, cfg=dict(engine="workbench", frames=3)),
    dict(name="workbench_opengl", args=G, env=MESA, cfg=dict(engine="workbench", frames=3))]) for f in ["cpu-upgrade", "cpu-performance", "t4-small"]]

def caps(): return [dict(flavor="t4-small", tag="caps-" + n, env=e, steps=[
    dict(name="libs", sh="ldconfig -p | grep -cE 'libEGL_nvidia|libGLX_nvidia|libnvoptix'; ls /etc/vulkan/icd.d; vulkaninfo --summary 2>&1 | grep deviceName"),
    dict(name="vulkan", args=V, cfg={**EE, "frames": 2}, timeout=90), dict(name="opengl", args=G, cfg={**EE, "frames": 2}, timeout=90),
    dict(name="optix", cfg={**CY, "frames": 1, "samples": 32}, timeout=90),
    dict(name="opengl_xvfb", args=G, wrap=["xvfb-run", "-a"], cfg={**EE, "frames": 2}, timeout=90)])
    for n, e in (("all", {}), ("compute", {"NVIDIA_DRIVER_CAPABILITIES": "compute,utility"}))]

def cycles(): return [dict(flavor=f, tag="cycles", steps=[
    dict(name="optix_cold", cfg=CY), dict(name="optix_again", cfg=CY),
    dict(name="cuda_cold", cfg={**CY, "device": "CUDA"}), dict(name="cuda_again", cfg={**CY, "device": "CUDA"}),
    dict(name="caches", sh="du -sh ~/.cache/* ~/.nv /var/tmp/* 2>/dev/null")]) for f in GPUS]

BUCKET = "hf://buckets/Wauplin/blender-projects/_bench/runtime:/cache"
KERNELS = dict(name="kernels", sh="cp /cache/kernel_sm_*.zst /opt/blender/current/scripts/addons_core/cycles/lib/")

def cache_make(): return [dict(flavor=f, tag="cache-make", volumes=BUCKET, steps=[KERNELS,
    dict(name="warm", sh="blender -b --factory-startup --gpu-backend vulkan -P /tmp/b/warm.py 2>&1 | grep -E 'WARM|Error'"),
    dict(name="again", sh="blender -b --factory-startup --gpu-backend vulkan -P /tmp/b/warm.py 2>&1 | grep -E 'WARM|Error'"),
    dict(name="tar", sh=f"cd /root; du -sh .nv .cache/*; find .cache/nvidia .nv -maxdepth 4 | head -20; tar cf /cache/cache-{f}.tar .cache/nvidia .cache/blender .nv /var/tmp/OptixCache_root; ls -la /cache; gzip -c /cache/cache-{f}.tar | wc -c")]) for f in GPUS]

def cache_use(): return [dict(flavor=f, tag="cache-use", volumes=BUCKET, steps=[KERNELS,
    dict(name="restore", sh=f"tar xf /cache/cache-{f}.tar -C /root; cp -r /root/var/tmp/* /var/tmp/; ls /root/.cache /var/tmp"),
    dict(name="eevee", args=V, cfg={**EE, "frames": 3}), dict(name="eevee_raytracing", args=V, cfg={**EE, "raytracing": True, "frames": 3}),
    dict(name="optix", cfg={**CY, "frames": 2}), dict(name="cuda", cfg={**CY, "frames": 2, "device": "CUDA"})]) for f in GPUS]

def versions():
    old = "/tmp/b45/blender"; s = [dict(name="get45", sh="mkdir /tmp/b45; apt-get update -qq; apt-get install -yqq xz-utils >/dev/null; curl -sf https://mirrors.ocf.berkeley.edu/blender/release/Blender4.5/blender-4.5.18-linux-x64.tar.xz | tar xJ -C /tmp/b45 --strip-components=1; /tmp/b45/blender --version")]
    for k in (1, 2): s += [dict(name=f"cycles_5.2_{k}", cfg=CY), dict(name=f"cycles_4.5_{k}", blender=old, cfg=CY)]
    s += [dict(name="nodenoise_5.2", cfg={**CY, "denoise": False}), dict(name="nodenoise_4.5", blender=old, cfg={**CY, "denoise": False}),
          dict(name="eevee_5.2", args=V, cfg=EE), dict(name="eevee_4.5", blender=old, args=G, cfg=EE)]
    return [dict(flavor=f, tag="versions", timeout="14m", steps=s) for f in ("t4-small", "a10g-small", "l40sx1")]

def start(tag="start", image=None):
    s = [dict(name="blender_version", sh="blender --version | head -1"), dict(name="blender_empty_scene", sh="blender -b --factory-startup --python-expr 'print(1)' >/dev/null")]
    n = {"cpu-basic": 4, "cpu-upgrade": 4, "t4-small": 6, "l4x1": 3, "a10g-small": 6, "l40sx1": 5, "rtx-pro-6000": 5, "a100-large": 3, "h200": 3}
    return [dict(flavor=f, tag=tag, timeout="4m", steps=s) for f, k in n.items() for _ in range(k)]

def baked():
    """First process of a fresh job with the caches baked in the image; also keeps one PNG per engine to look at."""
    return [dict(flavor=f, tag="baked", volumes=BUCKET, steps=[
        dict(name="eevee", args=V, cfg={**EE, "frames": 3, "out": f"/cache/img/{f}-eevee-"}), dict(name="eevee_raytracing", args=V, cfg={**EE, "raytracing": True, "frames": 3, "out": f"/cache/img/{f}-eeveert-"}),
        dict(name="optix", cfg={**CY, "frames": 2, "out": f"/cache/img/{f}-optix-"}), dict(name="eevee_opengl", args=G, cfg={**EE, "frames": 2}),
        dict(name="cuda", cfg={**CY, "frames": 2, "device": "CUDA"})]) for f in GPUS]

def start_cold(): return start("start-cold")

# Two addresses to compare. On 2026-12-24 SPACE was a Docker Space with the same image.
SPACE, REGISTRY = os.environ.get("OTHER_IMAGE", IMAGE), "cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1@sha256:80d88e0068f87ed431c2b1bb119cf2c5cd916fdbb923144e88d973a410481433"
# Two builds of the same Dockerfile that no machine has seen, so both are cold (deleted since)
COLD = dict(space=os.environ.get("COLD_A", ""), registry=os.environ.get("COLD_B", ""))
EMPTY = [dict(name="blender_empty_scene", sh="blender -b --factory-startup --python-expr 'print(1)' >/dev/null")]
FOUR = ["t4-small", "l4x1", "rtx-pro-6000", "cpu-upgrade"]

def registry_cold(tag="cold"): return [dict(flavor=f, tag=f"{tag}-{n}", image=i, timeout="4m", steps=EMPTY) for f in FOUR for _ in range(4) for n, i in COLD.items()]

def registry_warm(): return registry_cold("warm")

def registry_render(): return [dict(flavor=f, tag=f"render-{n}", image=i, volumes=BUCKET, steps=[
    dict(name="eevee", args=V, cfg={**EE, "frames": 2, "out": f"/cache/registry/{f}-{n}-eevee-"}),
    dict(name="optix", cfg={**CY, "frames": 2, "out": f"/cache/registry/{f}-{n}-optix-"})])
    for f in FOUR[:3] for n, i in (("space", SPACE), ("registry", REGISTRY), ("space2", SPACE))]

def registry_fleet(): return [dict(flavor="rtx-pro-6000", tag="fleet-registry", image=REGISTRY, timeout="4m", steps=[dict(name="eevee", args=V, cfg={**EE, "frames": 1})]) for _ in range(10)]

if __name__ == "__main__":
    for n in sys.argv[1:]: launch(n, globals()[n]())
