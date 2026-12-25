"""Puts one Space together: its own folder, the shared files, and the commit it comes from.

python spaces/build.py hf-blender-assets /tmp/assets && hf upload <you>/hf-blender-assets /tmp/assets . --type space --delete "*"
"""

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent


def build(name: str, target: Path) -> None:
    shutil.rmtree(target, ignore_errors=True)
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(HERE / name, target, ignore=skip)
    shutil.copytree(HERE / "shared", target, ignore=skip, dirs_exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True, text=True, check=True)
    (target / "VERSION").write_text(commit.stdout)


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]))
