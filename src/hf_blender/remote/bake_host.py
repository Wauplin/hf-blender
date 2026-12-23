"""Runs inside Blender in a `hf blender bake` job: `blender -b --python bake_host.py -- <bake folder>`.

.py     calls bake(ctx); what it writes in ctx.out is the result
.blend  bakes every physics cache and simulation of the file and saves it with the results inside: a normal .blend
"""

import contextlib
import json
import shutil
import sys
import time
from pathlib import Path

import bpy

from hf_blender.remote import blender_host as host

LOCAL = Path("/tmp/bake")


class Tee:
    """Prints of the script also go to bake.json: numbers that a bake reports are read by whoever launched it."""

    def __init__(self, stream):
        self.stream, self.lines = stream, []

    def write(self, text: str) -> int:
        self.lines.append(text)
        return self.stream.write(text)

    def flush(self) -> None:
        self.stream.flush()


def bake_script(shot: dict, source: Path, out: Path) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    host.apply_settings(bpy.context.scene, {**shot["defaults"], **shot["settings"]})
    host.run_script(shot, source, function="bake", out=out)


def bake_blend(shot: dict, source: Path, out: Path) -> None:
    bpy.ops.wm.open_mainfile(filepath=str(source / shot["source"]), load_ui=False)
    scenes = list(bpy.data.scenes)
    if shot["frames"]:
        for scene in scenes:
            scene.frame_start, scene.frame_end = shot["frames"]
    for scene in scenes:
        with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            bpy.ops.ptcache.free_bake_all()
            bpy.ops.ptcache.bake_all(bake=True)
            bpy.ops.object.simulation_nodes_cache_bake(selected=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(out / shot["source"]), compress=True)


def main(folder: Path) -> int:
    shot = json.loads((folder / "shot.json").read_text())
    source, out = LOCAL / "src", LOCAL / "out"
    shutil.copytree(folder / "src", source)
    out.mkdir()
    started, tee = time.monotonic(), Tee(sys.stdout)
    result = {"ok": True, "error": None}
    try:
        with contextlib.redirect_stdout(tee):
            (bake_script if shot["source"].endswith(".py") else bake_blend)(shot, source, out)
        if not any(path.is_file() for path in out.rglob("*")):
            raise RuntimeError("bake(ctx) wrote nothing: put the result in ctx.out.")
    except (Exception, SystemExit) as error:
        result = {"ok": False, "error": host.short_traceback(error)}
        print(result["error"], flush=True)
    files = {path.relative_to(out).as_posix(): path.stat().st_size for path in sorted(out.rglob("*")) if path.is_file()}
    if result["ok"]:
        shutil.rmtree(folder / "out", ignore_errors=True)
        shutil.copytree(out, folder / "out", copy_function=shutil.copyfile)
    result |= {"files": files, "bake_seconds": round(time.monotonic() - started, 1), "blender": bpy.app.version_string}
    result["log"] = [line for line in "".join(tee.lines).splitlines() if line.strip()][-200:]
    (folder / "bake.json").write_text(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    code = main(Path(sys.argv[sys.argv.index("--") + 1]))
    sys.stdout.flush()
    sys.exit(code)
