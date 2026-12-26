"""The recipe on a GPU Job, with the code of the version of hf-blender that asks for it.

    image ghcr.io/astral-sh/uv:python3.12-bookworm, the project's folder of the bucket at /project, the package at /project/runs/<run>/code
    bash /project/runs/<run>/code/hf_blender/recipes/shared/job.sh <recipe> /project/runs/<run>/requests.json

requests.json: one request or a list, {"inputs": {"image": "photo.jpg"}, "settings": {"seed": 1}, "out": "/project/assets/lamp/takes/1"}.
Relative paths start at its folder. The models are loaded once: more takes in one Job cost little. `out` gets the files of the recipe and
`result.json`: the facts, or {"error": ...}; a request that fails does not stop the others.
"""

import json
import os
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import host
import sheet
import takes

FILES = ("image", "audio")  # the inputs that are files
AT_ONCE = 3  # requests: one on the GPU, while the files of the ones before are written


def main(request_file: str) -> int:
    start = time.time()
    path = Path(request_file)
    requests = json.loads(path.read_text())
    requests = requests if isinstance(requests, list) else [requests]
    recipe = host.load_recipe()
    recipe.load()
    loaded = round(time.time() - start, 1)
    print(f"ready after {loaded} s", flush=True)
    generate = one_by_one(host.timed(recipe.generate))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        numbers = range(1, len(requests) + 1)
        done = list(pool.map(lambda n: one(recipe, generate, requests[n - 1], n, path.parent, loaded), numbers))
    for folder in {(path.parent / request.get("out", ".")).parent for request in requests}:
        sheet.write(folder)
    return 0 if all(done) else 1


def one_by_one(generate):
    """`generate`, which waits until no other request is on the GPU."""
    gpu = threading.Lock()

    def run(work, settings):
        with gpu:
            return (yield from generate(work, settings))

    return run


def one(recipe, generate, request: dict, number: int, folder: Path, loaded: float) -> bool:
    inputs = {k: folder / v if k in FILES and v else v for k, v in request["inputs"].items()}
    out = folder / request.get("out", ".")
    try:
        with tempfile.TemporaryDirectory() as made:
            steps = host.make(recipe, generate, inputs, request.get("settings", {}), Path(made))
            files, facts = host.drain(steps, lambda share, text: print(f"[{number}] {share:.0%} {text}", flush=True))
            facts["seconds"]["load"] = loaded
            takes.spread(files.values(), facts, out)
    except host.Refused as error:
        facts = {"error": str(error)}
    except Exception as error:  # one bad request must not lose the others
        traceback.print_exc()
        facts = {"error": f"{type(error).__name__}: {error}"}
    if "error" in facts:
        out.mkdir(parents=True, exist_ok=True)
        host.write_facts(facts, out, "result.json")
    print(json.dumps(facts), flush=True)
    return "error" not in facts


if __name__ == "__main__":
    code = main(sys.argv[1])
    sys.stdout.flush()
    os._exit(code)  # taking the models down properly would only cost seconds
