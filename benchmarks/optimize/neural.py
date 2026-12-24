"""Fewer pixels, fewer frames: upscaling and frame interpolation models on already rendered frames. Runs in a PyTorch GPU job.

python neural.py <frames root> <scene> <task> ...      task = <method>:<source variant>[:<step>]

  x2plus, general, swinir   Real-ESRGAN x2plus, realesr-general-x4v3 (both BSD-3), SwinIR-M classical x2 (Apache-2.0): enlarge to 1920x1080
  rife                      RIFE 4.25 (MIT): keep 1 frame out of <step>, make the others
Output: <root>/<scene>/<source>+<method>[<step>]/NNNN.png, one `OPT` JSON line with seconds per frame (GPU work only, and with PNG files).
"""

import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.request

import cv2
import torch

URL = {
    "x2plus": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth",
    "general": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth",
    "swinir": "https://github.com/JingyunLiang/SwinIR/releases/download/v0.0/001_classicalSR_DF2K_s64w8_SwinIR-M_x2.pth",
    "rife": "https://github.com/HolyWu/vs-rife/releases/download/model/flownet_v4.25.pkl",
}
RIFE = "https://raw.githubusercontent.com/HolyWu/vs-rife/master/vsrife/"
W, H = map(int, os.environ.get("OUT_SIZE", "1920x1080").split("x"))


def fetch(url):
    path = "/tmp/m/" + url.split("/")[-1]
    os.makedirs("/tmp/m", exist_ok=True)
    if not os.path.exists(path):
        urllib.request.urlretrieve(url, path)
    return path


def load(path):
    return torch.from_numpy(cv2.cvtColor(cv2.imread(path), cv2.COLOR_BGR2RGB)).cuda().permute(2, 0, 1)[None].half() / 255


def save(t, path):
    x = (t[0].float().clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy()
    if x.shape[:2] != (H, W):
        x = cv2.resize(x, (W, H), interpolation=cv2.INTER_AREA)
    cv2.imwrite(path, cv2.cvtColor(x, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 1])


def upscaler(kind):
    from spandrel import ModelLoader

    m = ModelLoader().load_from_file(fetch(URL[kind])).model.cuda().eval()
    return m.half() if kind != "swinir" else m


def rife():
    os.makedirs("/tmp/m", exist_ok=True)
    open("/tmp/m/warplayer.py", "wb").write(urllib.request.urlopen(RIFE + "warplayer.py").read())
    src = urllib.request.urlopen(RIFE + "IFNet_HDv3_v4_25.py").read().decode().replace("from .warplayer", "from warplayer")
    open("/tmp/m/ifnet.py", "w").write(src)
    sys.path.insert(0, "/tmp/m")
    spec = importlib.util.spec_from_file_location("ifnet", "/tmp/m/ifnet.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    state = torch.load(fetch(URL["rife"]), map_location="cpu", weights_only=True)
    state = {k.replace("module.", ""): v for k, v in state.items()}
    net, enc = mod.IFNet(), mod.Head()
    net.load_state_dict(state, strict=False)
    enc.load_state_dict({k[7:]: v for k, v in state.items() if k.startswith("encode.")})
    net, enc = net.cuda().eval().half(), enc.cuda().eval().half()
    pw, ph = -(-W // 64) * 64, -(-H // 64) * 64
    div = torch.tensor([(pw - 1) / 2, (ph - 1) / 2], device="cuda")
    gx, gy = torch.linspace(-1, 1, pw, device="cuda"), torch.linspace(-1, 1, ph, device="cuda")
    grid = torch.stack(torch.meshgrid(gx, gy, indexing="xy"))[None]

    def between(a, b, t):
        a, b = (torch.nn.functional.pad(x, (0, pw - W, 0, ph - H)) for x in (a, b))
        return net(a, b, torch.full((1, 1, ph, pw), t, device="cuda").half(), div, grid, enc(a), enc(b))[:, :, :H, :W]

    return between


def sync():
    torch.cuda.synchronize()
    return time.perf_counter()


@torch.inference_mode()
def main():
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "spandrel"], check=True)
    root, scene, *tasks = sys.argv[1:]
    models = {}
    for task in tasks:
        kind, src, step = (task.split(":") + ["1"])[:3]
        step = int(step)
        try:
            if kind not in models:
                models[kind] = rife() if kind == "rife" else upscaler(kind)
            net = models[kind]
            files = sorted(f for f in os.listdir(f"{root}/{scene}/{src}") if f.endswith(".png"))
            name = f"{src}+{kind}" + (str(step) if kind == "rife" else "")
            out = f"{root}/{scene}/{name}"
            os.makedirs(out, exist_ok=True)
            pics = [load(f"{root}/{scene}/{src}/{f}") for f in files]
            spent, made, t_all = 0.0, 0, time.perf_counter()
            if kind == "rife":
                net(pics[0], pics[1], 0.5)
                for k in range(0, len(pics) - step, step):
                    save(pics[k], f"{out}/{files[k]}")
                    for j in range(1, step):
                        t = sync()
                        y = net(pics[k], pics[k + step], j / step)
                        spent, made = spent + sync() - t, made + 1
                        save(y, f"{out}/{files[k + j]}")
                    save(pics[k + step], f"{out}/{files[k + step]}")
            else:
                pics = [p.float() for p in pics] if kind == "swinir" else pics
                net(pics[0])
                for p, f in zip(pics, files):
                    t = sync()
                    with torch.autocast("cuda", dtype=torch.bfloat16, enabled=kind == "swinir"):
                        y = net(p)
                    spent, made = spent + sync() - t, made + 1
                    save(y, f"{out}/{f}")
            print("OPT " + json.dumps({"scene": scene, "variant": name, "gpu_s_per_new_frame": round(spent / made, 4), "all_s_per_frame": round((time.perf_counter() - t_all) / len(files), 3),
                                       "gpu": torch.cuda.get_device_name(), "peak_vram_gb": round(torch.cuda.max_memory_allocated() / 1e9, 1)}), flush=True)  # fmt: skip
        except Exception as e:  # noqa: BLE001
            print("OPT " + json.dumps({"scene": scene, "task": task, "error": repr(e)[:400]}), flush=True)


main()
