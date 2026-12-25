"""The files of a recipe, put in the folders of their takes. Standard library only: the Job and the command line both use it.

A recipe that makes one thing gives `model.glb`; one that makes several in one call gives `take-1.song.flac`, `take-2.song.flac`...,
and `takes`, a list with the facts of each. Every take gets its own folder with plain names, and its own `result.json`.
"""

import json
import re
import shutil
from pathlib import Path


def spread(files: list[Path], facts: dict, out: Path) -> list[Path]:
    """Copies `files` to `out`, and the ones of the takes after the first next to it: `takes/3`, `takes/4`... Returns the folders."""
    folders = [out] if "takes" not in facts else [out.with_name(str(int(out.name) + i)) for i in range(len(facts["takes"]))]
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
    for path in map(Path, files):
        found = re.fullmatch(r"take-(\d+)\.(.+)", path.name)
        shutil.copyfile(path, folders[int(found[1]) - 1] / found[2] if found else out / path.name)
    for number, folder in enumerate(folders):  # last: it says that the files are there
        (folder / "result.json").write_text(json.dumps(of_take(facts, number), indent=1, ensure_ascii=False))
    return folders


def of_take(facts: dict, number: int) -> dict:
    """The facts of one take: what they share, then its own. `timing`: what the work took, `seconds`: the length of the take."""
    if "takes" not in facts:
        return facts
    shared = {key: value for key, value in facts.items() if key not in ("takes", "best")}
    own = facts["takes"][number]
    timing = {**shared.get("seconds", {}), "takes": len(facts["takes"])}
    warnings = [*shared.get("warnings", []), *own.get("warnings", [])]
    return {**shared, **own, "timing": timing, "warnings": warnings, "best": facts.get("best") == number + 1}
