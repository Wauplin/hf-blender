"""Runs in the job: executes blocks one after the other (one block = one or several Blender processes on this machine) and samples
the hardware twice a second. Prints `HFS {json}` lines, which are all that leaves the job."""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

BLENDS = "/blend"
CORES = int(os.environ.get("CPU_CORES", "0"))


def say(event, **k):
    print("HFS " + json.dumps({"event": event, **k}), flush=True)


def smi(fields):
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
        return [[x.strip() for x in line.split(",")] for line in out.splitlines()]
    except (OSError, subprocess.TimeoutExpired):
        return []


def usage(pids):
    """(CPU seconds, resident MB) of these processes."""
    cpu = ram = 0
    for pid in pids:
        try:
            parts = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
            cpu += (int(parts[11]) + int(parts[12])) / os.sysconf("SC_CLK_TCK")
            ram += int(parts[21]) * os.sysconf("SC_PAGE_SIZE") / 1e6
        except (OSError, IndexError):
            pass
    return cpu, ram


def number(x):
    try:
        return float(x)
    except ValueError:
        return 0.0


def run_block(block):
    name, procs = block["block"], block.get("procs", 1)
    gpus = max(1, len(smi("index")))
    barrier = f"/tmp/barrier-{name}"
    shutil.rmtree(barrier, ignore_errors=True)
    os.makedirs(barrier)
    children, spans, tails = [], [], []

    def reader(p, tail):
        for line in p.stdout:
            if line.startswith("HFS "):
                print(line, end="", flush=True)
                d = json.loads(line[4:])
                if d["event"] == "frame" and not d["first"]:
                    spans.append((d["t"], d["t"] + d["s"]))
            elif not re.match(r"\s*$|Fra:|Saved|.*\| (Rendering|Sample|Sync|Updating)|Time:", line):
                tail.append(line.rstrip()[:200])

    for i in range(procs):
        steps = block["steps"]
        if procs > 1:  # each process starts elsewhere in the list
            steps = [{**s, "frames": s["frames"][i * len(s["frames"]) // procs :] + s["frames"][: i * len(s["frames"]) // procs]} for s in steps]
        args = {**block, "steps": steps, "proc": i, "procs": procs, "t0": time.time(), "blend": f"{BLENDS}/{block['scene']}.blend"}
        if procs > 1:
            args["barrier"] = barrier
        env, cmd = dict(os.environ), ["blender", "-b", "-t", str(block.get("threads") or CORES), "--factory-startup", "-noaudio", "--disable-crash-handler"]
        if block.get("pin"):  # one process per GPU
            env["CUDA_VISIBLE_DEVICES"], args["gpu"] = str(i % gpus), i % gpus
            if block["engine"] == "eevee":
                cmd.remove("--factory-startup")
                env["BLENDER_USER_CONFIG"] = vulkan_config(i % gpus)
        cmd += ["--gpu-backend", "vulkan", "-P", "/tmp/hw/cell.py", "--", json.dumps(args)]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=env)
        tail = []
        t = threading.Thread(target=reader, args=(p, tail), daemon=True)
        t.start()
        children.append((p, t))
        tails.append(tail)
    began, samples, killed = time.time(), [], False
    while any(p.poll() is None for p, _ in children):
        samples.append((time.time(), smi("utilization.gpu,memory.used,power.draw"), *usage([p.pid for p, _ in children])))
        if time.time() - began > block.get("kill_s", 1e9) and not killed:
            killed = True
            [p.kill() for p, _ in children]
        time.sleep(0.5)
    [t.join(5) for _, t in children]
    codes = [p.returncode for p, _ in children]
    row = dict(block=name, codes=codes, killed=killed, wall_s=round(time.time() - began, 1))
    if spans and samples:  # averages over the steady frames only
        a, b = min(x for x, _ in spans), max(y for _, y in spans)
        inside = [s for s in samples if a <= s[0] <= b] or samples[-1:]
        row |= dict(gpu_util=[round(sum(number(s[1][g][0]) for s in inside if len(s[1]) > g) / len(inside)) for g in range(len(inside[0][1]))],
                    power_w=[round(sum(number(s[1][g][2]) for s in inside if len(s[1]) > g) / len(inside)) for g in range(len(inside[0][1]))])  # fmt: skip
        if len(inside) > 1:
            row["cpu_cores"] = round((inside[-1][2] - inside[0][2]) / (inside[-1][0] - inside[0][0]), 2)
    row["ram_mb"] = round(max((s[3] for s in samples), default=0))
    row["vram_mb"] = [max(int(number(s[1][g][1])) for s in samples if len(s[1]) > g) for g in range(len(samples[0][1]))] if samples else []
    if any(codes):
        row["tail"] = [t[-8:] for t in tails]
    say("block", **row)


def vulkan_config(gpu):
    """A user configuration folder whose preferences choose one Vulkan device."""
    folder = f"/tmp/config-{gpu}"
    if not os.path.exists(folder):
        os.makedirs(folder)
        code = (
            "import bpy, gpu; gpu.init(); p = bpy.context.preferences.system;"
            f"d = [d for d in gpu.platform.devices_get() if 'llvmpipe' not in d.name][{gpu}];"
            "p.gpu_backend = 'VULKAN';"
            "ids = [i.identifier for i in p.bl_rna.properties['gpu_preferred_device'].enum_items];"
            "print('IDS', ids, d.identifier);"
            "p.gpu_preferred_device = d.identifier;"
            "bpy.ops.wm.save_userpref()"
        )
        out = subprocess.run(["blender", "-b", "--gpu-backend", "vulkan", "--python-expr", code], capture_output=True, text=True,
                             env={**os.environ, "BLENDER_USER_CONFIG": folder})  # fmt: skip
        print("vulkan_config", gpu, os.listdir(folder), out.stdout[-900:], out.stderr[-600:], flush=True)
    return folder


os.makedirs("/tmp/out", exist_ok=True)
info = smi("name,memory.total,driver_version,pcie.link.gen.max")
cpu = next((x.split(":")[1].strip() for x in open("/proc/cpuinfo") if x.startswith("model name")), "")
say("machine", gpus=info, cpu=cpu, cores=CORES, flavor=os.environ.get("HF_JOB_FLAVOR"), t=time.time())
for b in json.loads(sys.argv[1]):
    try:
        run_block(b)
    except Exception as e:
        say("block", block=b["block"], codes=["driver"], error=repr(e)[:300])
say("end", t=time.time())
