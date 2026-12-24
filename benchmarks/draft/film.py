"""Writes the test film: 12 shots of the benchmark scenes, texts, transitions, composed music. `python3 film.py <folder> <seconds> <blend folder>`"""

import shutil
import sys
from pathlib import Path

SHOTS = ("motion_graphics", "isometric_room", "product", "glass_caustics", "interior", "volumetrics") * 2  # not the forest: see docs/draft.md


def main(folder, seconds, blends):
    folder, each = Path(folder), float(seconds) / len(SHOTS)
    folder.mkdir(parents=True)
    lines = ["[film]", f'title = "Draft bench {seconds}"', "fps = 24", 'formats = ["16:9"]', "", "[audio]", 'mood = "upbeat"', ""]
    for i, scene in enumerate(SHOTS):
        if not (folder / f"{scene}.blend").exists():
            shutil.copy(Path(blends) / f"{scene}.blend", folder)
        lines += ["[[shot]]", f'id = "s{i:02d}"', f'blend = "{scene}.blend"', f"blend_start = {20 if i < 6 else 70}", f"duration = {each:.4f}"]
        if i % 3 == 1:
            lines.append('transition = { type = "crossfade", duration = "6f" }')
        style = "title" if i % 4 == 0 else "caption"
        lines += ["", "[[text]]", f'style = "{style}"', f'text = "Shot {i + 1}, {scene.replace("_", " ")}"', f'shot = "s{i:02d}"', "at = 0.1", f"duration = {min(each - 0.2, 3):.3f}", ""]
    (folder / "film.toml").write_text("\n".join(lines))


main(*sys.argv[1:])
