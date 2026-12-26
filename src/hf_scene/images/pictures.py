"""From what somebody asks to a list of pictures: each camera, each variant, each moment, each size. Each picture is a `Shot` of one
frame. Pure data, no network."""

import itertools
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..layout import slugify
from ..spec import Settings, Shot, UserError, python_code
from .sizes import Size, parse_sizes

FORMATS = ("png", "jpg", "webp", "exr")
CUT_OUTS = ("shadow", "clean")
MOST = 200  # pictures of one command
LONGEST = 40  # letters of the name of a shot
# What a script starts from. 256 samples: more makes no difference that one sees at 100%, but for caustics (docs/images.md#samples).
DEFAULTS = {"width": 3840, "height": 2160, "samples": 256, "noise_threshold": 0}
DRAFT = {"short_side": 720, "samples": 64}
SCALED = re.compile(r"[\"']ORTHO[\"']")  # a script that makes such a camera itself: a map or a plan, whose width means something
SHAPE_AWARE = re.compile(r"\bctx\s*\.\s*(width|height)\b|\bdistance_for\b|\bresolution_[xy]\b")


@dataclass
class Request:
    """The options of `hf scene image`, with the same names."""

    scenes: list[str | Path]
    camera: str | None = None  # "Front,Side" or "all"
    at: str | None = None  # "1,60"
    vary: list[str] = field(default_factory=list)  # ["flavour=lemon,lime"]
    params: dict = field(default_factory=dict)
    size: str | None = None  # "a3,square"
    frames: tuple[int, int] | None = None
    settings: Settings = field(default_factory=Settings)  # engine, samples, noise_threshold, denoiser, color_depth
    transparent: str | None = None  # "shadow" or "clean"
    format: str = "png"
    text: str | None = None  # words, or a poster.toml
    assets: list[str | Path] = field(default_factory=list)
    base: str | Path | None = None
    scene: str | None = None
    draft: bool = False
    remembered: dict = field(default_factory=dict)  # {scene: its assets, given now or the last time}

    def assets_of(self, scene: Path) -> list:
        return list(self.remembered.get(scene, self.assets))

    def validate(self) -> None:
        if not self.scenes:
            raise UserError("Give a scene: a .blend, or a .py with build(ctx). Create one: hf scene init my-picture")
        for film in (scene for scene in self.scenes if Path(scene, "film.toml").is_file()):
            raise UserError(f"{film} is a film. Its finished pictures, at moments of your choice: hf scene still {film} --at 0.5,2")
        if self.format not in FORMATS:
            raise UserError(f"Unknown format {self.format!r}: use one of {', '.join(FORMATS)}.")
        if self.transparent and self.transparent not in CUT_OUTS:
            raise UserError(f"--transparent {self.transparent}: use --transparent alone, or --transparent clean.")
        if self.transparent and self.format == "jpg":
            raise UserError("A JPG has no transparency: use --format png or webp with --transparent.")
        if self.settings.color_depth == 16 and self.format in ("jpg", "webp"):
            raise UserError(f"A {self.format.upper()} has 8 bits: use --format png or exr for retouching.")
        if self.text and (self.format == "exr" or self.settings.color_depth == 16 or self.transparent):
            raise UserError(
                "--text is drawn on finished 8-bit pictures: leave out --format exr, --color-depth 16 and --transparent, "
                "or make two pictures."
            )


@dataclass
class Picture:
    """One file to make."""

    name: str
    source: Path
    camera: str | None
    frame: int
    size: Size | None  # None: what the scene says
    params: dict
    folder: str = ""  # its name without its text: the words are drawn later, on the same frame

    def described(self) -> dict:
        """For the finish step."""
        size = {"size": self.size.name, "dpi": self.size.dpi} if self.size else {}
        return {"name": self.name, "camera": self.camera, "frame": self.frame, "params": self.params, "source": self.source.name} | size  # fmt: skip


def expand(request: Request, known: dict[Path, dict] | None = None) -> list[Picture]:
    """`known`: {scene: what Blender said of it}, for its cameras and its current frame. A name holds what was asked and no
    more, so that the same command gives the same names."""
    sizes, variants, pictures = parse_sizes(request.size), parse_variants(request.vary), []
    kinds = _kinds(request)
    for scene in map(Path, request.scenes):
        said = (known or {}).get(scene) or {}
        cameras = _cameras(request.camera, scene, said)
        moments = parse_moments(request.at)
        usual = said.get("current", 1) if not request.frames else request.frames[0]
        for camera, variant, frame, size in itertools.product(
            cameras or [None], variants, moments or [None], sizes or [None]
        ):
            parts = [camera and slugify(camera)] if camera else []
            parts += [_word(key, value) for key, value in variant.items()]
            parts += [f"{frame:04d}"] if frame is not None else []
            end = [size.name] if size else []
            name = _name(title_of(scene), parts + kinds + end)
            plain = _name(title_of(scene), parts + [kind for kind in kinds if kind != "text"] + end)
            moment, params = usual if frame is None else frame, {**request.params, **variant}
            pictures.append(Picture(name, scene, camera, moment, size, params, plain))
    if len(pictures) > MOST:
        raise UserError(f"{len(pictures)} pictures: at most {MOST} for one command.")
    return _unique(pictures)


def to_shots(pictures: list[Picture], request: Request) -> list[Shot]:
    aware = {picture.source: shape_aware(picture.source, request.assets_of(picture.source)) for picture in pictures}
    scaled = {source: _says(SCALED, source, request.assets_of(source)) for source in aware}
    master = "exr" if request.format == "exr" else "png"
    shots = []
    for picture in pictures:
        python = picture.source.suffix == ".py"
        size = {"width": picture.size.width, "height": picture.size.height} if picture.size else {}
        keep = bool(size) and not aware[picture.source]
        look = {
            "keep": "perspective" if keep and scaled[picture.source] else keep,
            "transparent": request.transparent,
            "defaults": DEFAULTS if python and not request.base else None,
            "draft": DRAFT if request.draft else None,
        }
        shots.append(
            Shot(
                source=picture.source,
                name=picture.name,
                folder=picture.folder,
                frames=request.frames,
                only=[picture.frame],
                assets=request.assets_of(picture.source),
                settings=Settings(**size, format=master),
                camera=picture.camera,
                scene=request.scene,
                params=picture.params,
                base=request.base,
                picture={"finished": True} | {key: value for key, value in look.items() if value},
            )
        )
    return shots


def lookup(scene: Path, request: Request) -> Shot:
    """The scene as it is, opened on a CPU to know its cameras, its size and its samples. With the first variant: a script may
    not run without a value."""
    return Shot(
        source=scene,
        name=f"{slugify(scene.stem, 34)}-info",
        assets=request.assets_of(scene),
        scene=request.scene,
        params={**request.params, **parse_variants(request.vary)[0]},
        base=request.base,
        picture={"lookup": True} | ({"defaults": DEFAULTS} if scene.suffix == ".py" and not request.base else {}),
    )


def check_params(scene: Path, request: Request) -> None:
    """A name that the scene never reads would give the same picture several times."""
    asked = [(name, "--vary") for variant in parse_variants(request.vary)[:1] for name in variant]
    asked += [(name, "--params") for name in request.params]
    if not asked:
        return
    if scene.suffix != ".py":
        raise UserError(
            f"{asked[0][1]} {asked[0][0]}: a .blend has no parameters. Write a build(ctx) that reads ctx.params and changes "
            f"the scene, then: hf scene image change.py --blend {scene} {asked[0][1]} ..."
        )
    code = "\n".join(python_code(file) for file in _scripts(scene, request.assets_of(scene)))
    known = sorted(set(re.findall(r"\bparams\s*(?:\[|\.get\(|\.setdefault\()\s*['\"](\w+)", code)))
    words = set(re.findall(r"\w+", code))
    for name, option in asked:
        if name not in words and (known or "params" not in words):
            raise UserError(
                f"{option} {name}: {scene.name} never reads ctx.params[{name!r}]"
                + (f". It reads: {', '.join(known)}." if known else ".")
            )


def versions_of(scene: Path, request: Request) -> list[tuple[str, dict]]:
    """`--vary` for a video: the name and the values of each version of one scene."""
    check_params(scene, request)
    variants = parse_variants(request.vary)
    names = [_name(title_of(scene), [_word(key, value) for key, value in one.items()]) for one in variants]
    if len(set(names)) < len(names):
        raise UserError("--vary: two versions would have the same name. Give shorter values, and look for them in the scene.")
    return list(zip(names, variants))


def title_of(scene: str | Path) -> str:
    """The name of a scene, for its project and its files. `my-picture/scene.py`, as `hf scene init` writes it: my-picture."""
    scene = Path(scene).expanduser()
    return slugify(scene.resolve().parent.name if scene.stem == "scene" else scene.stem)


def shape_aware(scene: Path, assets: list) -> bool:
    """Whether a script looks at the size of the picture: it then frames each shape itself."""
    return _says(SHAPE_AWARE, scene, assets)


def _says(words: re.Pattern, scene: Path, assets: list) -> bool:
    if scene.suffix != ".py" or not scene.is_file():
        return False
    return any(words.search(python_code(file)) for file in _scripts(scene, assets))


def _scripts(scene: Path, assets: list) -> list[Path]:
    """The scene and its helpers, those in a folder too."""
    return [file for file in Shot(scene, assets=assets).files().values() if file.suffix == ".py"]


# ---- what is typed


def parse_variants(texts: list[str]) -> list[dict]:
    """`["cap=red,blue", "size=1,2"]` -> four dicts. A value is JSON when it can be, else a text."""
    keys, lists = [], []
    for text in texts:
        key, equal, values = text.partition("=")
        key = key.strip()
        if not equal or not key.isidentifier() or not values.strip():
            raise UserError(f"--vary {text}: write name=value,value, like --vary flavour=lemon,lime.")
        if key in keys:
            raise UserError(f"--vary {key} is there twice: give its values together, --vary {key}=a,b.")
        keys.append(key)
        lists.append(_values(values))
        if not lists[-1]:
            raise UserError(
                f"--vary {text}: there is no value. Write name=value,value, like --vary flavour=lemon,lime."
            )
    return [dict(zip(keys, chosen)) for chosen in itertools.product(*lists)]


def _values(text: str) -> list:
    if text.strip().startswith("["):  # values with commas in them
        try:
            return json.loads(text)
        except ValueError as error:
            raise UserError(f"--vary: {text} is not a JSON list: {error}") from None
    return [_value(part.strip()) for part in text.split(",") if part.strip()]


def _value(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return text


def _kinds(request: Request) -> list[str]:
    """A cut-out, a poster and the plain picture are different files: one does not replace the other."""
    cut = {"shadow": "cutout", "clean": "clean"}.get(request.transparent or "")
    deep = "16bit" if request.settings.color_depth == 16 and request.format == "png" else None
    return [word for word in (cut, deep, "text" if request.text else None) if word]


def _word(key: str, value) -> str:
    """A variant in a name: `lemon`, but `width-3`."""
    if isinstance(value, str) and re.search("[a-zA-Z]", value):
        return slugify(value)
    return slugify(f"{key}-{value if isinstance(value, str) else json.dumps(value)}")


def parse_moments(text: str | None) -> list[int]:
    try:
        return sorted({int(part) for part in (text or "").split(",") if part.strip()})
    except ValueError:
        raise UserError(f"--at {text}: write frames, like 1,60.") from None


def _cameras(asked: str | None, scene: Path, said: dict) -> list[str]:
    known = said.get("cameras")
    if not asked:
        return []
    if asked.strip().lower() == "all" and "all" not in (known or []):
        if known == []:
            raise UserError(f"{scene.name} has no camera. Add one in Blender (Shift+A, Camera).")
        return known or []
    names = [asked] if asked in (known or []) else [part.strip() for part in asked.split(",") if part.strip()]
    by_lower = {name.lower(): name for name in known or []}
    if known is not None and (unknown := [name for name in names if name.lower() not in by_lower]):
        raise UserError(f"{scene.name} has no camera {', '.join(map(repr, unknown))}. It has: {', '.join(known) or 'none'}.")  # fmt: skip
    return [by_lower.get(name.lower(), name) for name in names]


def _name(scene: str, parts: list[str]) -> str:
    """At most LONGEST letters: the name of the scene gives way first."""
    rest = "-".join(parts)
    room = max(8, LONGEST - len(rest) - 1)
    return slugify("-".join([scene[:room].strip("-"), *([rest] if rest else [])]), LONGEST)


def _unique(pictures: list[Picture]) -> list[Picture]:
    """Two scenes with the same file name, or names too long to differ: they get a number."""
    taken = {"contact"}  # contact.jpg is the page with all of them
    for picture in pictures:
        name, number = picture.name, 1
        while picture.name in taken:
            number += 1
            picture.name = f"{name[: LONGEST - 1 - len(str(number))].strip('-')}-{number}"
            picture.folder = ""  # two pictures of one run never share a folder
        taken.add(picture.name)
    return pictures
