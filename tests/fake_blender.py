#!/usr/bin/env python3
"""Stands in for Blender in tests: speaks the protocol of blender_host.py and writes tiny PNG files.

Behaviour comes from the params of the shot: `crash_at` (once), `loses_gpu_at` (once), `fail_at` (always), `range`, `broken`, `no_gpu`, `delay`,
`dies_loading` (so many loads are killed),
`crowded` (so many processes find the memory full),
`paces`,
`made_of` (its record), `printed` and `warnings` (what the scene says when it is opened).
"""

import json
import os
import signal
import struct
import sys
import time
import zlib
from pathlib import Path


def take(path: Path) -> bool:
    """Whether this process is the one that created the file."""
    try:
        path.touch(exist_ok=False)
        return True
    except FileExistsError:
        return False


def png(value: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes([value % 256, 80, 160] * 32) for _ in range(18))
    header = struct.pack(">IIBBBBB", 32, 18, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


commands_fd, answers_fd = map(int, sys.argv[sys.argv.index("--") + 1 :])
params, folder = {}, None
with os.fdopen(commands_fd) as commands, os.fdopen(answers_fd, "w") as answers:
    for line in commands:
        command = json.loads(line)
        if command["cmd"] == "load":
            params, folder = command["shot"]["params"], Path(command["folder"])
            assert (folder / command["shot"]["source"]).exists()
            if any(take(folder / f"killed-{n}") for n in range(params.get("dies_loading", 0))):
                os.kill(os.getpid(), signal.SIGKILL)
            info = {"frames": command["shot"]["frames"] or params["range"], "device": "FAKE", "engine": "CYCLES"}
            info |= {"width": 32, "height": 18, "fps": 24, "samples": 1}
            info |= {"blender": "5.2.6", "camera": "Camera"}
            if command["shot"].get("picture"):
                info["picture"] = {"cameras": ["Camera"], "current": 1, "seed": 0, "noise": 0, "own": {}, "view": {}}
            info |= {"warnings": params.get("warnings", []), "printed": params.get("printed", [])}
            info |= {"made_of": params["made_of"]} if "made_of" in params else {}
            answer = {"ok": True, "seconds": 0.0, "info": info}
            full = [folder / f"full-{n}" for n in range(params.get("crowded", 0))]
            if place := next((path for path in full if take(path)), None):
                answer = {"ok": False, "kind": "scene", "error": f"{place.name}: Out of memory in CUDA queue"}
            if params.get("no_gpu"):
                answer = {"ok": False, "kind": "gpu", "error": "Cycles found no OPTIX or CUDA device"}
            if params.get("broken"):
                answer = {"ok": False, "kind": "scene", "error": "NameError: broken"}
        else:
            frame = command["frame"]
            time.sleep(params.get("delay", 0))
            marker = folder / "crashed"
            if frame == params.get("crash_at") and not marker.exists():
                marker.touch()
                print("Segmentation fault, says Blender", flush=True)
                os._exit(11)
            if frame == params.get("loses_gpu_at") and not (folder / "lost").exists():
                (folder / "lost").touch()
                lost = {"ok": False, "kind": "render", "error": "OPTIX_ERROR_UNKNOWN in optixDeviceContextCreate"}
                print(json.dumps(lost), file=answers, flush=True)
                params["frames_after_the_loss_are_black"] = True
                continue
            answer = {"ok": True, "seconds": 0.01}
            if paces := params.get("paces"):  # seconds per frame when 1, 2, 3... processes render
                (folder / f"pid-{os.getpid()}").touch()
                others = [Path("/proc", path.name[4:], "cmdline") for path in folder.glob("pid-*")]
                answer["seconds"] = paces[sum(other.exists() and other.read_text() != "" for other in others) - 1]
            if frame == params.get("fail_at"):
                answer = {"ok": False, "kind": "render", "error": "CUDA error: out of memory"}
            else:
                Path(command["path"]).write_bytes(png(0 if "frames_after_the_loss_are_black" in params else frame * 7))
        print(json.dumps(answer), file=answers, flush=True)
