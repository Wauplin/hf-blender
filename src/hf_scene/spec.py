"""What to render: `Settings`, `Shot`, `Finish`, `RenderJob`. Pure data, validation and hashing, no network.

A shot is content-addressed: its key is `<name>-<hash8>`, where the hash covers everything that can change a pixel
(source file, assets, the kit modules it uses, settings, context, params). Python counts for what it does: comments,
docstrings and formatting are ignored. Same key = same frames, so finished frames are never paid twice.
"""

import ast
import hashlib
import json
import math
import re
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from .layout import slugify

PACKAGE = Path(__file__).parent
JUST_WRITTEN_NS = 2_000_000_000
# What surrounds every scene: the Blender of the runtime image, PY_DEFAULTS, and what remote/blender_host.py sets before it
# renders. Give it a new name when one of them changes pixels (tests/test_spec.py notices): finished frames are then
# offered for --keep-frames or --new-frames.
ENVIRONMENT = "blender-5.2.6"
UNNAMED = "blender-5.2.6"  # the one of all frames made before it had a name: they are still good
# Kit modules added since the first release. Code that hides its modules counts for these only when it names them: a new
# module must not change the hash of a scene that was finished before it existed.
NEW_KIT_MODULES = ("asset", "measure", "record", "solid", "sunlight")


class UserError(Exception):
    """An error that the user can fix. The message says what to do next."""


@dataclass
class Settings:
    """Render settings. None = keep what the scene says (`.blend`), or the default below (`.py`)."""

    engine: str | None = None  # "cycles" or "eevee"
    width: int | None = None
    height: int | None = None
    fps: int | None = None
    samples: int | None = None
    noise_threshold: float | None = None  # Cycles adaptive sampling; 0 = off
    denoiser: str | None = None  # "oidn", "optix" or "none"
    scale: int | None = None  # percent of the resolution, for quick looks
    format: str | None = None  # "png" (default), "jpg" or "exr"
    color_depth: int | None = None  # 8 (default) or 16 for png

    ENGINES = ("cycles", "eevee")
    DENOISERS = ("oidn", "optix", "none")
    FORMATS = ("png", "jpg", "exr")

    def validate(self) -> None:
        for name, value, allowed in (
            ("engine", self.engine, self.ENGINES),
            ("denoiser", self.denoiser, self.DENOISERS),
            ("format", self.format, self.FORMATS),
        ):
            if value is not None and value not in allowed:
                raise UserError(f"Unknown {name} {value!r}: use one of {', '.join(allowed)}.")
        for name in ("width", "height", "fps", "samples", "scale"):
            value = getattr(self, name)
            if value is not None and value < 1:
                raise UserError(f"{name} must be at least 1, not {value}.")

    def explicit(self) -> dict:
        return {key: value for key, value in asdict(self).items() if value is not None}

    def merged(self, other: "Settings | None") -> "Settings":
        """A copy where the explicit values of `other` win."""
        return Settings(**{**asdict(self), **(other.explicit() if other else {})})


# What a `.py` scene starts from. `build(ctx)` may change these; values given explicitly are applied again after it.
PY_DEFAULTS = Settings(
    engine="cycles", width=1920, height=1080, fps=24, samples=128, noise_threshold=0.02, denoiser="oidn"
)


@dataclass
class Shot:
    """One continuous scene: a `.blend`, or a `.py` that defines `build(ctx)` (or builds the scene when executed).

    With `base`, a `.blend`, the script starts from that scene instead of an empty one, and it keeps its render settings.

    `frames` is the full inclusive range (None: the scene's own). `only` renders a subset of it, for stills and probes,
    and shares its frames with the full render.
    """

    source: str | Path
    name: str = ""
    frames: tuple[int, int] | None = None
    only: list[int] | None = None
    step: int = 1  # one frame in `step`, for drafts
    assets: list[str | Path] = field(default_factory=list)
    settings: Settings | None = None  # wins over the job's settings
    camera: str | None = None
    scene: str | None = None  # scene name inside a .blend
    context: str | None = None  # "module:function(basic_ctx) -> ctx", to give build() a richer ctx
    params: dict = field(default_factory=dict)  # JSON, available as ctx.params
    base: str | Path | None = None  # the .blend that a script opens first
    look: dict | None = None  # of a draft: {"name", "samples"} for remote/raw.py. None: the picture as it is meant
    # a finished picture, not a frame of a video: see images/pictures.py and remote/picture.py
    picture: dict | None = None
    folder: str = (
        ""  # the name in its key, when it is not its own: the same frames under another name are not paid again
    )

    def __post_init__(self):
        self.source = Path(self.source).expanduser()
        self.base = Path(self.base).expanduser() if self.base else None
        self.name = slugify(self.name or self.source.stem)

    @property
    def is_python(self) -> bool:
        return self.source.suffix == ".py"

    def validate(self) -> None:
        if self.source.suffix not in (".py", ".blend"):
            raise UserError(f"{self.source}: a scene is a .blend or a .py file.")
        if not self.source.is_file():
            raise UserError(f"{self.source} does not exist.")
        if self.base and not (self.is_python and self.base.suffix == ".blend"):
            raise UserError(
                f"{self.source} on {self.base}: only a .py script can start from another scene, and only from a .blend."
            )
        if self.base and not self.base.is_file():
            raise UserError(f"{self.base} does not exist.")
        if self.is_python:
            try:
                compile(self.source.read_bytes(), str(self.source), "exec", flags=ast.PyCF_ONLY_AST)
            except (SyntaxError, ValueError) as error:
                raise UserError(f"{self.source} is not valid Python: {error}") from None
            if re.search(r"\bhf_blender\b", python_code(self.source)):  # old name
                raise UserError(f"{self.source}: the module hf_blender is now hf_scene. Replace the name: finished frames stay finished.")  # old name
        if self.frames and self.frames[0] > self.frames[1]:
            raise UserError(f"Frame range {self.frames[0]}-{self.frames[1]} is empty.")
        if self.frames and self.only:
            outside = [f for f in self.only if not self.frames[0] <= f <= self.frames[1]]
            if outside:
                raise UserError(f"Frames {outside} are outside of the range {self.frames[0]}-{self.frames[1]}.")

    def files(self) -> dict[str, Path]:
        """`{path in src/: local file}`. Files next to the source keep their relative path, others go to assets/, and assets/<name>/ for what `hf scene assets`
        made: ctx.asset("<name>") finds it there."""
        root = self.source.resolve().parent
        found = {self.source.name: self.source.resolve()}
        for asset in [*self.assets, *([self.base] if self.base else [])]:
            asset = Path(asset).expanduser().resolve()
            if not asset.exists():
                raise UserError(f"Asset {asset} does not exist.")
            base = root if asset.is_relative_to(root) else None
            for file in [asset] if asset.is_file() else sorted(asset.rglob("*")):
                parts = file.relative_to(asset.parent).parts
                if not file.is_file() or "__pycache__" in parts or any(p.startswith(".") for p in parts):
                    continue
                made = (file.parent.name,) if file.stem == file.parent.name and (file.parent / "asset.json").is_file() and asset == file else ()
                target = file.relative_to(base) if base else Path("assets", *made, *parts)
                found[target.as_posix()] = file
        return found

    def package_code(self) -> list[str]:
        """The files of this package that take part in building the scene: a new version of them means new frames.

        These are the module of `context`, and the kit modules that the script, its helpers or that module use. For a draft,
        what makes it raw.
        """
        raw = ["remote/raw.py"] if self.look else []
        if not self.is_python:
            return raw
        code = "\n".join(python_code(p) for p in self.files().values() if p.suffix == ".py")
        found = []
        if self.frames and self.frames[0] < self.frames[1] and not (self.context or self.picture) and asks_the_scene_for_its_range(code):
            found.append("remote/frame_range.py")
        if self.context and self.context.startswith("hf_scene."):
            found.append(self.context.partition(":")[0].partition(".")[2].replace(".", "/") + ".py")
            if found[0] == "film/runtime_blend.py":
                found.append("film/runtime.py")
            code += "\n" + "\n".join(python_code(PACKAGE / path) for path in found)
        return sorted(raw + found + [f"kit/{name}.py" for name in with_parts(kit_modules(code))])

    def defaults(self) -> dict:
        """What `build(ctx)` starts from. A `.blend` has its own."""
        own = (self.picture or {}).get("defaults", {})
        return {**PY_DEFAULTS.explicit(), **own} if self.is_python and not self.base else {}

    def base_path(self) -> str | None:
        """Where the .blend of `base` is among `files()`."""
        return next(path for path, file in self.files().items() if file == self.base.resolve()) if self.base else None

    def identity(self, settings: Settings) -> dict:
        """Everything that can change a pixel, as JSON."""
        identity = {
            "files": {path: file_hash(file) for path, file in sorted(self.files().items())},
            "source": self.source.name,
            "settings": settings.explicit(),
            "camera": self.camera,
            "scene": self.scene,
            "context": as_before(self.context),
            "params": self.params,
            # build(ctx) may depend on the number of frames; a .blend does not
            "frames": self.frames if self.is_python else None,
        }
        # what most shots do not have stays out: their frames keep their hash
        rare = (("base", self.base_path()), ("look", self.look), ("picture", self.picture))
        identity |= {key: value for key, value in rare if value}
        if (around := environment()) != UNNAMED:
            identity["environment"] = around
        if code := self.package_code():
            identity["package"] = {path: file_hash(PACKAGE / path) for path in code}
        return json.loads(json.dumps(identity))

    def key(self, settings: Settings) -> str:
        """`<name>-<hash8>`, see the module docstring."""
        return self._key(self.identity(settings))

    def _key(self, identity: dict) -> str:
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return f"{self.folder or self.name}-{digest[:8]}"

    def remote(self, settings: Settings) -> dict:
        """The description of this shot that the jobs read. `files` and `package` (hashes) tell later why it changed."""
        identity = self.identity(settings)
        return {
            "name": self.name,
            "key": self._key(identity),
            "files": identity["files"],
            "package": identity.get("package", {}),
            "environment": environment(),
            "source": self.source.name,
            "frames": list(self.frames) if self.frames else None,
            "only": sorted(set(self.only)) if self.only else None,
            "step": self.step,
            "settings": settings.explicit(),
            "defaults": self.defaults(),
            "base": self.base_path(),
            "look": self.look,
            "picture": self.picture,
            "camera": self.camera,
            "scene": self.scene,
            "context": self.context,
            "params": self.params,
        } | ({"seed": slugify(self.source.stem)} if self.picture else {})


@dataclass
class Finish:
    """What the coordinator does with the frames: `module:function` called with a `hf_scene.remote.finish.FinishContext`.

    It starts with the run, not after it, so it can encode while frames arrive. It returns a JSON dict, kept in the run.
    """

    function: str = "hf_scene.remote.finish:video"
    params: dict = field(default_factory=dict)
    # For the estimate, when the step is heavy: CPU seconds for all frames, spread over the cores while frames arrive...
    cpu_seconds: float = 0.0
    last_seconds: float = 0.0  # ... and seconds that it still takes after the last frame, on any machine


@dataclass
class RenderJob:
    """Everything `render()` needs."""

    project: str
    shots: list[Shot]
    settings: Settings = field(default_factory=Settings)
    fleet: list[tuple[str, int]] | None = None  # [(flavor, jobs)]. None: from the estimate, else a default
    finish: Finish = field(default_factory=Finish)
    coordinator: str | None = None  # its CPU flavor. None: cpu-upgrade, or no separate job when there is one worker
    slug: str = ""  # readable part of the run id
    kind: str = "render"  # "render", "image", "draft", "still" or "estimate"
    publish: str = ""  # what it becomes in the latest/ folder of the project: "film", "images", "draft" or "stills"
    project_files: dict[str, str | Path] = field(default_factory=dict)  # {path in the project: local file}
    procs: int | None = None  # Blender processes on each GPU. None: from the estimate, else 1
    timeout: str | float | None = (
        None  # hard limit of every job. None: 3 times the estimate, at least 20 minutes, else 1h
    )
    queue_timeout: str | float = "5m"  # give up on a GPU that is not available after that (waiting is free)
    max_attempts: int = 3  # per frame
    allow_cpu: bool = False
    command: str = ""  # what somebody typed to start this, to be repeated when the run was stopped
    on_request: bool = False  # render only what the finish step asks for (FinishContext.request); see remote/probe.py
    files: dict[str, str | Path] = field(default_factory=dict)  # extra {path in the run folder: local file} for finish

    def __post_init__(self):
        self.project = slugify(self.project)
        self.slug = slugify(self.slug or (self.shots[0].name if self.shots else self.kind))
        self.timeout = None if self.timeout is None else parse_duration(self.timeout)
        self.queue_timeout = parse_duration(self.queue_timeout)

    @property
    def workers(self) -> int:
        return sum(count for _, count in self.fleet or [])

    def settings_of(self, shot: Shot) -> Settings:
        return self.settings.merged(shot.settings)

    def validate(self) -> None:
        if not self.shots:
            raise UserError("Nothing to render: give at least one scene.")
        names = [shot.name for shot in self.shots]
        if len(set(names)) != len(names):
            raise UserError(f"Shot names must be unique, got {', '.join(names)}.")
        if self.fleet is not None and (not self.fleet or any(count < 1 for _, count in self.fleet)):
            raise UserError("The fleet needs at least one worker, for example --flavor l4x1 --workers 4.")
        if self.procs is not None and self.procs < 1:
            raise UserError("--procs must be at least 1, or auto.")
        if self.workers > 99:
            raise UserError(
                f"{self.workers} workers: a network group holds 100 jobs, so at most 99 workers. "
                "Use fewer, faster GPUs (hf scene hardware), or split the shots over several runs."
            )
        for shot in self.shots:
            shot.validate()
            settings = self.settings_of(shot)
            settings.validate()
            if settings.format == "exr" and self.finish.function == Finish.function:
                raise UserError("EXR frames cannot be encoded directly: use --finish none, or your own finish step.")


def environment() -> str:
    """ENVIRONMENT, and the image when it is not ours."""
    from .jobs import DEFAULT_IMAGE, IMAGE

    return ENVIRONMENT if IMAGE == DEFAULT_IMAGE else f"{ENVIRONMENT} in {IMAGE}"


def kit_modules(code: str) -> set[str]:
    """The modules of hf_scene.kit that some Python code uses: all of them when it hides which ones.

    A module of NEW_KIT_MODULES counts only where its name appears: scripts from before it must keep their frames."""
    known = {path.stem for path in (PACKAGE / "kit").glob("[a-z]*.py")}
    known -= {name for name in known & set(NEW_KIT_MODULES) if not _names_module(code, name)}
    if not re.search(r"\bkit\b", code):
        return set()
    names = set(re.findall(r"\bkit\.(\w+)", code))
    for imported in re.findall(r"from\s+hf_scene\.kit\s+import\s+(\([^)]*\)|[^\n]*)", code):
        names |= set(re.findall(r"\w+", imported)) or known
    if "rgb" in names:
        names.add("material")
    aliases = re.findall(r"(\w+)\s*=\s*(?:\w+\.)*kit\b(?!\s*\.)", code) + re.findall(r"\bkit\s+as\s+(\w+)", code)
    hidden = set(aliases) - {"kit"} or re.search(r"getattr\([^)]*\bkit\b", code)
    return known if hidden or not names & known else names & known


def asks_the_scene_for_its_range(code: str) -> bool:
    """Whether a script depends on scene.frame_start and frame_end, which it did not set: itself, or through a camera or a model of the kit
    that was not told its frames. `ctx.frame_start` is no question to the scene."""
    try:
        nodes = list(ast.walk(ast.parse(code)))
    except SyntaxError:
        return False
    ranges = [node for node in nodes if isinstance(node, ast.Attribute) and node.attr in ("frame_start", "frame_end")]
    if any(isinstance(node.ctx, ast.Store) for node in ranges):
        return False
    of_a_scene = [node for node in ranges if ast.unparse(node.value).rpartition(".")[2] in ("scene", "sc")]
    places = {"Rig": 3, "from_matrices": 2}  # where `frames` is among their arguments
    for call in (node for node in nodes if isinstance(node, ast.Call)):
        name = ast.unparse(call.func).rpartition(".")[2]
        if name in places and "kit" in code and len(call.args) < places[name] and "frames" not in [word.arg for word in call.keywords]:
            return True
    return bool(of_a_scene) or "asset" in kit_modules(code)


def _names_module(code: str, name: str) -> bool:
    """Whether code that hides the kit can mean this module. "record" or "solid" are common words: they need one of its functions."""
    if name == "asset":
        return bool(re.search(rf"\.{name}\.\w|[\"']{name}[\"']|\bimport\b.*\b{name}\b", code))
    functions = "|".join(re.findall(r"^def ([a-z]\w*)", (PACKAGE / "kit" / f"{name}.py").read_text(), re.M))
    return bool(re.search(rf"\.{name}\.({functions})\b|getattr\([^)]*[\"']{name}[\"']|\bimport\b.*\b{name}\b", code))


def with_parts(modules: set[str]) -> set[str]:
    """These modules of the kit and those that they import from it."""
    found, waiting = set(), set(modules)
    while waiting:
        found.add(name := waiting.pop())
        code = python_code(PACKAGE / "kit" / f"{name}.py")
        names = re.findall(r"^\s*from \.(\w+) import", code, re.M)
        names += re.findall(r"\w+", " ".join(re.findall(r"^\s*from \. import (.*)", code, re.M)))
        waiting |= set(names) - found
    return found


def changes(before: dict, now: dict) -> list[str]:
    """What differs between two identities of a shot, in words: files, settings, parameters."""
    names = {
        "files": "{}",
        "package": "hf_scene/{} (new version of hf-scene)",
        "settings": "{}",
        "params": "params.{}",
    }

    def flat(values: dict) -> dict:  # the params of a film shot are all under "film"
        nested = {
            f"{key}.{name}": x for key, inner in values.items() if isinstance(inner, dict) for name, x in inner.items()
        }
        return {key: value for key, value in values.items() if not isinstance(value, dict)} | nested

    found = []
    for part in sorted(before.keys() | now.keys()):
        old, new = before.get(part) or {}, now.get(part) or {}
        if part in names:
            old, new = flat(old), flat(new)
            for name in sorted(old.keys() | new.keys()):
                if old.get(name) != new.get(name):
                    values = f" {old.get(name, 'default')} -> {new.get(name, 'default')}" if part == "settings" else ""
                    found.append(names[part].format(name) + values)
        elif old != new:
            found.append(part)
    return found


def as_before(text: str | None, ours: bool = False) -> str | None:
    """A text for a hash, with the names that this package had until 26 December 2026: the rename changes no pixel, so finished frames stay finished.
    In a scene only the module is meant: "hf scene" may be a text that it draws. `ours`: a file of this package."""
    names = [("hf_scene", "hf_blender")]  # old name
    names += [("hf scene assets animate", "hf blender asset animate"), ("hf scene", "hf blender")] * ours  # old name
    for new, old in names if text else ():
        text = text.replace(new, old)
    return text


def file_hash(path: Path) -> str:
    """Hash of the content. Of its syntax tree for Python. Read once: the shots of a film may share a large .blend."""
    state = path.stat()
    if time.time_ns() - state.st_mtime_ns < JUST_WRITTEN_NS:  # it may change again without a new time nor a new size
        return _file_hash.__wrapped__(path)
    return _file_hash(path, state.st_mtime_ns, state.st_size)


@lru_cache(4096)
def _file_hash(path: Path, *_) -> str:
    if path.suffix == ".py" and (tree := python_tree(path)):
        return hashlib.sha256(as_before(json.dumps(_plain(tree)), ours=path.is_relative_to(PACKAGE)).encode()).hexdigest()
    with open(path, "rb") as file:
        digest = hashlib.sha256()
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def python_tree(path: Path) -> ast.Module | None:
    """The syntax tree without docstrings. None when the file is not valid Python."""
    try:
        tree = ast.parse(path.read_bytes())
    except (SyntaxError, ValueError):
        return None
    if any(isinstance(node, ast.Name) and node.id == "__doc__" for node in ast.walk(tree)):
        return tree  # this script reads its docstring
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and ast.get_docstring(node, clean=False) is not None:
                del node.body[0]
    return tree


def python_code(path: Path) -> str:
    """The code of a Python file without its comments and docstrings."""
    tree = python_tree(path)
    return ast.unparse(tree) if tree else path.read_text(errors="replace")


def _plain(node) -> object:
    """A syntax tree as JSON. Unlike ast.dump, empty fields are left out: Python versions do not have the same ones."""
    if isinstance(node, ast.AST):
        fields = {name: _plain(value) for name, value in ast.iter_fields(node) if value not in (None, [])}
        return [type(node).__name__, dict(sorted(fields.items()))]
    if isinstance(node, list):
        return [_plain(item) for item in node]
    return repr(node)


def parse_duration(text: str | float) -> float:
    """`90s`, `5m`, `1h`, `1m30s` -> seconds. A text with a bare number is minutes, a number is seconds already."""
    if isinstance(text, str):
        match = re.fullmatch(r"(?:(\d+)h)?(?:(\d+(?:\.\d+)?)(?:m|$))?(?:(\d+)s)?", text.strip())
        if not match or not any(match.groups()):
            raise UserError(f"{text!r} is not a duration: use 90s, 5m, 1m30s or 1h.")
        hours, minutes, seconds = (float(group or 0) for group in match.groups())
        total = hours * 3600 + minutes * 60 + seconds
    else:
        total = float(text)
    if not 0 < total < math.inf:
        raise UserError(f"{text!r}: a duration must be more than nothing.")
    return total


def check_dollars(value: float | None, name: str = "--max-usd") -> None:
    """A cap that is not a number, or infinite, would stop nothing."""
    if value is not None and not 0 < value < math.inf:
        raise UserError(f"{name} must be more than nothing and finite, not {value:g}.")


def parse_frames(text: str) -> tuple[int, int]:
    """`1-120` or `7` -> an inclusive range."""
    first, _, last = text.partition("-")
    try:
        return int(first), int(last or first)
    except ValueError:
        raise UserError(f"Frames {text!r}: use a range like 1-120.") from None


def parse_params(text: str) -> dict:
    """`--params`: a JSON object."""
    try:
        params = json.loads(text)
    except ValueError as error:
        raise UserError(f"--params is not valid JSON: {error}") from None
    if not isinstance(params, dict):
        raise UserError(f'--params {text}: write a JSON object, like --params \'{{"cap": "red"}}\'.')
    return params


def parse_fleet(flavors: str, workers: int | None) -> list[tuple[str, int]]:
    """`l4x1` + 8 workers, or a mixed fleet `l4x1:6,t4-small:4`."""
    fleet = []
    for part in flavors.split(","):
        name, _, count = part.strip().partition(":")
        if count and not count.isdigit():
            raise UserError(f"Fleet {part!r}: use flavor:count, like l4x1:6.")
        fleet.append((name, int(count) if count else (workers or 1)))
    if workers and any(":" in part for part in flavors.split(",")):
        raise UserError("Give the counts either in --flavor (l4x1:6,t4-small:4) or with --workers, not both.")
    return fleet
