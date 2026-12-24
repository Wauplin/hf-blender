"""Local side: launch(plan) starts jobs in parallel, waits, and appends logs + API timings to a JSON file. Used by the plans in plans.py."""
import base64, gzip, io, json, pathlib, sys, tarfile, time
from concurrent.futures import ThreadPoolExecutor
from huggingface_hub import HfApi

HERE = pathlib.Path(__file__).parent; DATA = HERE.parents[1] / "benchmarks/data"; api = HfApi()
IMAGE = "cr.hf.co/wauplin/hf-blender-runtime:5.2.6-1@sha256:80d88e0068f87ed431c2b1bb119cf2c5cd916fdbb923144e88d973a410481433"


def payload():
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w") as t: [t.add(HERE / f, f) for f in ("bench.py", "scene.py", "warm.py")]
    return base64.b64encode(gzip.compress(b.getvalue())).decode()


def vol(spec):
    from huggingface_hub import Volume
    src, mnt = spec[len("hf://buckets/"):].rsplit(":", 1); a, b, *path = src.split("/")
    return Volume(type="bucket", source=f"{a}/{b}", path="/".join(path) or None, mount_path=mnt)


def run(flavor, steps, tag, timeout="10m", env=None, image=IMAGE, volumes=None, attempt_wait=900):
    t = time.time()
    kw = dict(volumes=[vol(volumes)]) if volumes else {}
    cmd = "export T_SHELL=$(date +%s.%N); mkdir -p /tmp/b && cd /tmp/b && echo $PAYLOAD | base64 -d | tar xz && python3 bench.py \"$STEPS\""
    j = api.run_job(image=image, command=["bash", "-c", cmd], flavor=flavor, timeout=timeout,
                    env={"PAYLOAD": payload(), "STEPS": json.dumps(steps), "BENCH_FLAVOR": flavor, **(env or {})},
                    labels={"hf-blender": "1", "group": "bench-runtime", "agent": "runtime", "role": tag, "name": f"rt-{tag}-{flavor}"}, **kw)
    submitted = time.time(); seen = {}
    while True:
        i = api.inspect_job(job_id=j.id); s = str(i.status.stage).split(".")[-1]
        if s not in seen: seen[s] = time.time()
        if s in ("COMPLETED", "ERROR", "CANCELED", "DELETED", "TIMEOUT"): break
        if s != "RUNNING" and time.time() - t > attempt_wait: api.cancel_job(job_id=j.id)
        time.sleep(3)
    logs = list(api.fetch_job_logs(job_id=j.id))
    iso = lambda x: x.timestamp() if hasattr(x, "timestamp") else x
    rec = dict(tag=tag, flavor=flavor, job=j.id, stage=s, submit_call=t, submit_done=submitted, seen=seen,
               created=iso(i.created_at), started=iso(getattr(i, "started_at", None)), finished=iso(getattr(i, "finished_at", None)),
               results=[json.loads(l[7:]) for l in logs if l.startswith("RESULT ")])
    if not rec["results"] or s != "COMPLETED": rec["log_tail"] = logs[-15:]
    return rec


def launch(name, jobs):
    """jobs: list of kwargs for run(). Appends to benchmarks/data/runtime_<name>.json"""
    f = DATA / f"runtime_{name}.json"; recs = json.loads(f.read_text()) if f.exists() else []
    with ThreadPoolExecutor(48) as ex:
        for fut in [ex.submit(run, **k) for k in jobs]:
            try: recs.append(fut.result()); r = recs[-1]; print(r["flavor"], r["tag"], r["stage"], "%.0fs" % ((r["finished"] or 0) - (r["started"] or 0)))
            except Exception as e: print("FAILED", repr(e)[:300])
    f.write_text(json.dumps(recs, indent=1)); return recs
