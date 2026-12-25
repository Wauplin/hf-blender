"""The recipe on a GPU Job, with the image of the Space: the same code, the same libraries.

    hf jobs run --flavor rtx-pro-6000 -v hf://buckets/<you>/blender-projects/<project>:/project \
        hf.co/spaces/Wauplin/hf-blender-assets python job.py /project/assets/robot/request.json

request.json: one request or a list: {"inputs": {"image": "photo.jpg"}, "settings": {"seed": 1}, "out": "take-1"}. Paths are
relative to its folder. The models are loaded once: several takes in one job cost little more than one.
"""

import json
import sys
import time
import traceback
from pathlib import Path

import host

FILES = ("image", "audio")  # the inputs that are files


def main(request_file: str) -> int:
    start = time.time()
    path = Path(request_file)
    requests = json.loads(path.read_text())
    requests = requests if isinstance(requests, list) else [requests]
    recipe = host.load_recipe()
    recipe.load()
    loaded = round(time.time() - start, 1)
    print(f"models ready after {loaded} s", flush=True)
    failed = 0
    for number, request in enumerate(requests, 1):
        inputs = {k: path.parent / v if k in FILES and v else v for k, v in request["inputs"].items()}
        out = path.parent / request.get("out", ".")
        steps = host.make(recipe, host.timed(recipe.generate), inputs, request.get("settings", {}), out)
        try:
            _, facts = host.drain(
                steps, lambda share, text, number=number: print(f"[{number}] {share:.0%} {text}", flush=True)
            )
            facts["seconds"]["load"] = loaded
        except host.Refused as error:
            facts, failed = {"error": str(error)}, failed + 1
        except Exception as error:  # one bad request must not lose the others
            traceback.print_exc()
            facts, failed = {"error": f"{type(error).__name__}: {error}"}, failed + 1
        out.mkdir(parents=True, exist_ok=True)
        host.write_facts(facts, out, "result.json")
        print(json.dumps(facts), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
