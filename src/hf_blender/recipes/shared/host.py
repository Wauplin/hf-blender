"""One recipe, two places. A Space (`app.py`) and a Job (`job.py`) both call `make` here, so they write the same kinds of files, equally good.

A recipe is a module `recipe.py` next to this file, with:

    CARD: dict                                name, what it makes, models (id, revision), default settings
    load()                                    puts the models on "cuda". On ZeroGPU this runs once, before any GPU is there
    prepare(inputs, settings) -> work         on the CPU: read and check the inputs. Raise Refused for a bad one
    gpu_seconds(work, settings) -> int        the longest the GPU part may take: ZeroGPU stops it after that
    generate(work, settings)                  the GPU part, a generator: yields (fraction, "what it does"), returns the result
                                              in CPU memory. It can be stopped at each yield
    finish(result, settings, folder)          on the CPU: writes the files. Returns {file name: path}, and facts about them
"""

import importlib
import json
import os
import time
from pathlib import Path
from typing import NamedTuple

API = 1  # what client and Space agree on: endpoints, names of the arguments, form of the answer
QUOTA_FACTOR = {
    "large": 1.5,
    "xlarge": 2.0,
}  # announced seconds x this = what must be left of the caller's day (spaces 0.52)


class Refused(Exception):
    """The caller must change an input or a setting."""


class Done(NamedTuple):
    result: object
    gpu: dict


def version() -> str:
    """The commit of hf-blender that this folder was copied from (written by the deployment)."""
    file = Path(__file__).with_name("VERSION")
    return file.read_text().strip() if file.is_file() else "dev"


def settings_of(recipe, given: dict) -> dict:
    """The defaults, changed by `given`. Unknown names and wrong types are refused, not ignored."""
    known, result = recipe.CARD["settings"], {}
    if unknown := sorted(set(given) - set(known)):
        raise Refused(f"Unknown setting: {', '.join(unknown)}. Known: {', '.join(known)}.")
    for name, (default, *allowed) in known.items():
        value = given.get(name, default)
        try:
            value = value if isinstance(value, bool) and isinstance(default, bool) else type(default)(value)
        except (TypeError, ValueError):
            raise Refused(f"{name}: {value!r} is not a {type(default).__name__}.") from None
        if len(allowed) == 1 and value not in allowed[0]:
            raise Refused(f"{name}: use one of {', '.join(map(str, allowed[0]))}.")
        if len(allowed) == 2 and not allowed[0] <= value <= allowed[1]:
            raise Refused(f"{name}: between {allowed[0]} and {allowed[1]}.")
        result[name] = value
    return result


def timed(generate):
    """`generate`, whose last step is Done(result, facts about the GPU): ZeroGPU does not pass on what a generator returns.
    Runs inside the GPU process."""

    def run(work, settings):
        import torch

        start = time.time()
        torch.cuda.reset_peak_memory_stats()
        steps, marks, texts = generate(work, settings), [], []
        while True:
            marks.append(time.time())
            try:
                step = next(steps)
            except StopIteration as end:
                result = end.value
                break
            texts.append(step[1])
            yield step
        torch.cuda.synchronize()
        ends = [*marks[2:], time.time()]
        gpu = {
            "name": torch.cuda.get_device_name(),
            "start": start,
            "seconds": round(time.time() - start, 2),
            "steps": {text: round(b - a, 2) for text, a, b in zip(texts, marks[1:], ends)},
            "peak_gb": round(torch.cuda.max_memory_allocated() / 1e9, 1),
        }
        yield Done(result, gpu)

    return run


def make(recipe, generate, inputs: dict, given: dict, folder: Path):
    """A generator: yields (fraction, text), returns (files, facts). `generate` is `timed(recipe.generate)`, maybe wrapped by
    `spaces.GPU`."""
    begin = time.time()
    settings = settings_of(recipe, given)
    yield 0.0, "reading the inputs"
    work = recipe.prepare(inputs, settings)
    asked = time.time()
    for step in generate(work, settings):
        if not isinstance(step, Done):
            yield step
    result, gpu = step
    done = time.time()
    yield 0.95, "writing the files"
    folder.mkdir(parents=True, exist_ok=True)
    files, about = recipe.finish(result, settings, folder)
    facts = {
        "recipe": recipe.CARD["name"],
        "version": version(),
        "models": recipe.CARD["models"],
        "note": "Check the licence of each model for your use.",
        "settings": settings,
        "hardware": gpu["name"],
        "place": "space" if os.environ.get("SPACE_ID") else "job",
        "seconds": {
            "prepare": round(asked - begin, 2),
            "wait_gpu": round(gpu.pop("start") - asked, 2),
            "gpu": gpu["seconds"],
            "finish": round(time.time() - done, 2),
            "total": round(time.time() - begin, 2),
        },
        "gpu_steps": gpu["steps"],
        "gpu_peak_gb": gpu["peak_gb"],
        **about,
    }
    return files, facts


def drain(generator, follow):
    """Runs a generator to its end, gives each step to `follow`, returns its result."""
    while True:
        try:
            follow(*next(generator))
        except StopIteration as end:
            return end.value


def load_recipe():
    return importlib.import_module("recipe")


def write_facts(facts: dict, folder: Path, name: str) -> Path:
    path = folder / name
    path.write_text(json.dumps(facts, indent=1, ensure_ascii=False))
    return path
