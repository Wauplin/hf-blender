"""The tests that need Blender, inside of the Blender that renders. On a CPU job, from a checkout:

    blender -b --python-exit-code 1 -P tests/in_blender.py                                    # all of them
    blender -b --python-exit-code 1 -P tests/in_blender.py -- tests/test_kit_measure.py -k sun

pytest must be in Blender's python: `python3 -m pip install pytest` in the image of the jobs."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
chosen = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
usual = sorted(str(path) for path in (ROOT / "tests").glob("test_*.py") if 'importorskip("bpy")' in path.read_text())
sys.exit(pytest.main(["-q", "-p", "no:cacheprovider", *chosen, *([] if any(".py" in word for word in chosen) else usual)]))
