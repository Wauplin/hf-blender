"""Files that come with Blender: a scene names them by their place in the installation of whoever saved it.

`Shade Auto Smooth`, the hair nodes, the studio HDRIs... On another machine, system or version, that place does not exist,
but the same file does. The scene gets the one of this Blender.
"""

import re
from pathlib import Path

DATAFILES = re.compile(r".*/datafiles/", re.IGNORECASE)


def in_datafiles(path: str) -> str | None:
    """`C:\\...\\5.1\\datafiles\\assets\\x.blend` -> `assets/x.blend`. None for a file that does not come with Blender."""
    path = path.replace("\\", "/")
    return DATAFILES.sub("", path) if DATAFILES.match(path) else None


def equivalent(path: str, datafiles: Path) -> Path | None:
    """The same file in this Blender: at the same place, else by its name, since folders change between versions."""
    if (inside := in_datafiles(path)) is None:
        return None
    if (same := datafiles / inside).is_file():
        return same
    return next((p for p in sorted(datafiles.rglob(Path(inside).name)) if p.is_file()), None)


def missing_from(library) -> list:
    """What a scene needs from a library and does not have. Blender 5.2 keeps a copy of most of it in the scene."""
    return [item for item in library.users_id if item.is_missing]


def relink() -> list[str]:
    """Repair the scene that is open. Returns what was done, in words."""
    import bpy

    datafiles = Path(bpy.utils.system_resource("DATAFILES"))
    done = []
    for image in bpy.data.images:
        if image.filepath and not image.packed_file and not Path(bpy.path.abspath(image.filepath)).exists():
            if found := equivalent(image.filepath, datafiles):
                image.filepath = str(found)
                done.append(f"{image.name}: {found.name} of this Blender")
    for font in list(bpy.data.fonts):  # a text whose font is missing is drawn as empty boxes, without an error
        if (
            not font.users
            or font.packed_file
            or font.filepath.startswith("<")
            or Path(bpy.path.abspath(font.filepath)).exists()
        ):
            continue
        if found := equivalent(font.filepath, datafiles):
            font.user_remap(bpy.data.fonts.load(str(found)))  # a new path alone does not read the file
            done.append(f"{font.name}: {found.name} of this Blender")
    for library in list(bpy.data.libraries):
        if Path(bpy.path.abspath(library.filepath)).exists() or not (missing := missing_from(library)):
            continue
        if in_datafiles(library.filepath) is None:
            continue
        found = equivalent(library.filepath, datafiles) or _holding(missing, datafiles)
        if found:
            names = ", ".join(item.name for item in missing)
            library.filepath = str(found)
            library.reload()
            done.append(f"{names}: {found.name} of this Blender")
    return done


def _holding(missing: list, datafiles: Path) -> Path | None:
    """The shipped file with these node groups: files are split and merged between versions, their content keeps its name."""
    import bpy

    names = {item.name for item in missing}
    for path in sorted((datafiles / "assets").rglob("*.blend")):
        with bpy.data.libraries.load(str(path), link=True) as (inside, _):
            if names <= set(inside.node_groups):
                return path
    return None
