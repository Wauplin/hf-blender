"""Puts one Space together: its recipe, the shared files, the audio tools, and the commit it comes from.

python spaces/build.py hf-blender-assets /tmp/assets && hf upload <you>/hf-blender-assets /tmp/assets . --type space --delete "*"
"""

import shutil
import subprocess
import sys
from pathlib import Path

PACKAGE = Path(__file__).parents[1] / "src" / "hf_blender"
SPACES = {"hf-blender-assets": "assets", "hf-blender-songs": "songs"}  # name of the Space: folder in recipes/


def build(name: str, target: Path) -> None:
    shutil.rmtree(target, ignore_errors=True)
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(PACKAGE / "recipes" / SPACES[name], target, ignore=skip)
    shutil.copytree(PACKAGE / "recipes" / "shared", target, ignore=skip, dirs_exist_ok=True)
    shutil.copytree(PACKAGE / "audio", target / "hf_blender" / "audio", ignore=skip)
    shutil.copy(PACKAGE / "__init__.py", target / "hf_blender")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PACKAGE, capture_output=True, text=True, check=True)
    (target / "VERSION").write_text(commit.stdout)


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
