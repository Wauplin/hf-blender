"""Runs inside a job: python3 bench.py '<json list of steps>'. Prints one 'RESULT {json}' line per step.
Step: {"name", "blender": path, "args": [blender args], "env": {}, "cfg": {scene config}, "sh": "shell command instead"}."""
import json, os, re, subprocess, sys, threading, time

T_START = time.time()
HERE = os.path.dirname(os.path.abspath(__file__))


def out(**k): print("RESULT " + json.dumps(k), flush=True)


def smi(q):
    try: return subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip()
    except FileNotFoundError: return ""


out(step="start", t=T_START, t_shell=float(os.environ.get("T_SHELL", 0)), gpu=smi("name,driver_version"), cpus=os.cpu_count(),
    cpu=(re.search(r"model name\s*: (.*)", open("/proc/cpuinfo").read()) or [0, ""])[1], flavor=os.environ.get("BENCH_FLAVOR"),
    boot=open("/proc/sys/kernel/random/boot_id").read()[:8], node_uptime_s=float(open("/proc/uptime").read().split()[0]))
for st in json.loads(sys.argv[1]):
    env = {**os.environ, **st.get("env", {})}; t0 = time.time(); env["T0"] = str(t0)
    if "sh" in st:
        p = subprocess.run(["bash", "-c", st["sh"]], env=env, capture_output=True, text=True)
        out(step=st["name"], wall_s=round(time.time() - t0, 3), rc=p.returncode, out=(p.stdout + p.stderr)[-1500:]); continue
    samples, stop = [], threading.Event()

    def watch():
        while not stop.wait(.4):
            v = smi("utilization.gpu,memory.used,power.draw").split(",")
            if len(v) == 3: samples.append(v)
    th = threading.Thread(target=watch, daemon=True); th.start()
    cmd = [*st.get("wrap", []), st.get("blender", "blender"), "-b", "--factory-startup", *st.get("args", []), "-P", HERE + "/scene.py", "--", json.dumps(st["cfg"])]
    try: p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=st.get("timeout", 300)); log = p.stdout + p.stderr; rc = p.returncode
    except subprocess.TimeoutExpired as e: log = str(e.stdout)[-3000:]; rc = "timeout"
    except OSError as e: log = repr(e); rc = "missing"
    stop.set(); th.join()
    m = re.search(r"^SCENE (.*)$", log, re.M)
    r = dict(step=st["name"], rc=rc, wall_s=round(time.time() - t0, 3))
    if m: r.update(json.loads(m[1]))
    else: r["log"] = log[-1500:]
    if samples:
        num = lambda s: float(s) if re.match(r"^\s*[\d.]+\s*$", s) else 0.
        r.update(gpu_util_max=max(num(s[0]) for s in samples), gpu_mem_max_mb=max(num(s[1]) for s in samples), gpu_power_max_w=max(num(s[2]) for s in samples))
    out(**r)
out(step="end", t=time.time())
