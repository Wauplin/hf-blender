"""What every recipe has in common. A recipe is a module `recipe.py` with:

    CARD: dict                                name, what it makes, models (id, revision), default settings
    load()                                    puts the models on "cuda". Runs once for all the requests of a Job
    prepare(inputs, settings) -> work         on the CPU: read and check the inputs. Raise Refused for a bad one
    generate(work, settings)                  the GPU part, a generator: yields (fraction, "what it does"), returns the result
                                              in CPU memory
    finish(result, settings, folder)          on the CPU: writes the files. Returns {file name: path}, and facts about them
"""

import importlib
import json
import time
from pathlib import Path


class Refused(Exception):
    """The caller must change an input or a setting."""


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
    """`generate`, which returns (result, facts about the GPU)."""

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
        return result, gpu

    return run


def make(recipe, generate, inputs: dict, given: dict, folder: Path):
    """A generator: yields (fraction, text), returns (files, facts). `generate` is `timed(recipe.generate)`."""
    begin = time.time()
    settings = settings_of(recipe, given)
    yield 0.0, "reading the inputs"
    work = recipe.prepare(inputs, settings)
    asked = time.time()
    result, gpu = yield from generate(work, settings)
    done = time.time()
    yield 0.95, "writing the files"
    folder.mkdir(parents=True, exist_ok=True)
    files, about = recipe.finish(result, settings, folder)
    facts = {
        "recipe": recipe.CARD["name"],
        "models": recipe.CARD["models"],
        "note": "Check the licence of each model for your use.",
        "settings": settings,
        "hardware": gpu["name"],
        "place": "job",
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
