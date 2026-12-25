"""The scenes of examples/ keep the hashes they had: a new version of this package must not render everybody's films again.

example_hashes.json was made with commit 96e8792 (25 December 2026). When an example itself changes: python tests/test_example_hashes.py
"""

import json
import sys
from functools import cache
from pathlib import Path

from hf_blender import spec
from hf_blender.film import shots
from hf_blender.film.spec import load
from hf_blender.spec import Settings, Shot

ROOT = Path(__file__).resolve().parents[1]
KEPT = Path(__file__).with_name("example_hashes.json")


def hashes() -> dict[str, str]:
    scenes = {}
    for film in sorted(ROOT.glob("examples/**/film.toml")):
        for shot in shots.render_shots(load(film.parent)):
            scenes[f"{film.parent.name}/{getattr(shot, 'shot', shot).name}"] = getattr(shot, "shot", shot)
    for script in sorted(ROOT.glob("examples/**/*.py")):
        if not any((folder / "film.toml").is_file() for folder in script.parents) and "def build" in script.read_text():
            scenes[script.relative_to(ROOT / "examples").as_posix()] = Shot(script, frames=(1, 1))
    return {name: shot.key(Settings()) for name, shot in scenes.items()}


def test_the_examples_keep_their_hashes(monkeypatch):
    monkeypatch.setattr(spec, "python_code", cache(spec.python_code))  # the same files, for every scene
    now, kept = hashes(), json.loads(KEPT.read_text())
    assert len(kept) > 60 and {name: key for name, key in now.items() if kept.get(name) != key} == {} and set(now) == set(kept)


if __name__ == "__main__":
    KEPT.write_text(json.dumps(hashes(), indent=0) + "\n")
    print(len(hashes()), "hashes", file=sys.stderr)
