"""Which way to move an asset: from what it is and what it should do. Standard library only: the command line and the job both use it.

    plan = route.choose("walks in and waves", subject="a tin robot")
    plan.route, plan.why, plan.flavor        # "clips", one sentence for the user, the machine of the job
    route.scene("robot", plan, clips)        # the lines to paste in build(ctx)

Four routes, measured in docs/assets.md:
    clips   a skeleton, then ready clips; a sentence that is not among them goes to a model (bipeds only)
    code    kit.asset moves it: steps on the path, hops, wings, wheels. No model
    video   a video of the motion drives the mesh: what the others cannot do. One clip on the spot, a large GPU
    any     a small model for any skeleton: an animal that grazes, lunges or rears up. Rough, for the background
"""

import math
import re
from typing import NamedTuple

ROUTES = ("clips", "code", "video", "any")
KINDS = ("biped", "quadruped", "bird", "fish", "vehicle", "plush", "object")
FROM_RIG = {"many-legged": "quadruped", "legless": "object"}  # rig.py names shapes
FLAVORS = ("t4-small", "l4x1", "rtx-pro-6000")  # from the smallest to the largest
CLIPS = (
    "idle walk stroll run sneak jump cheer bow point look_around wave dance groove clap sing talk".split()
)  # those of clips.npz that a word can mean; dance2 is one more dance

# What a verb means. The keys of the second table are the values of this one.
MEANS = {
    "walk": "walk pace", "stroll": "stroll wander saunter", "run": "run jog sprint race rush gallop bound dash", "trot": "trot",
    "sneak": "sneak tiptoe creep", "jump": "jump leap hop bounce", "dance": "dance boogie", "groove": "groove sway jiggle wiggle",
    "cheer": "cheer celebrate rejoice", "clap": "clap applaud", "bow": "bow", "wave": "wave greet", "point": "point",
    "talk": "talk speak chat", "sing": "sing", "idle": "idle stand wait breathe", "spin": "spin twirl turn rotate pirouette",
    "nod": "nod", "look": "look watch", "fly": "fly flap", "glide": "glide soar hover float", "swim": "swim", "drive": "drive roll ride",
    "squash": "squash squish",
}  # fmt: skip
VERBS = {word: meaning for meaning, words in MEANS.items() for word in words.split()}
GRAZING = {"graze", "eat", "sniff", "drink", "lunge", "attack", "rear"}  # what the small model does well enough

# What kit.asset does for each kind; a biped has its clips first
_ANIMAL = {"walk": "walk", "stroll": "walk", "run": "bound", "trot": "trot", "sneak": "tiptoe", "jump": "hop", "dance": "groove", "groove": "groove",
           "sing": "sing", "idle": "breathe", "spin": "spin", "nod": "nod", "look": "look"}  # fmt: skip
_THING = {"walk": "walk", "stroll": "walk", "run": "walk", "sneak": "walk", "jump": "hop", "cheer": "hop", "dance": "groove", "groove": "groove", "sing": "sing",
          "talk": "sing", "idle": "breathe", "spin": "spin", "nod": "nod", "bow": "nod", "look": "look", "look_around": "look", "squash": "hop",
          "glide": "glide", "fly": "glide", "drive": "glide"}  # fmt: skip
CODE = {
    "biped": {"spin": "spin", "nod": "nod", "sing": "sing", "look": "look"},
    "quadruped": _ANIMAL,
    "bird": {**_THING, "fly": "flap", "glide": "flap", "wave": "flap", "cheer": "flap", "drive": "walk"},
    "fish": {**{verb: "swim" for verb in ("swim", "walk", "stroll", "run", "fly", "glide", "idle", "sneak")}, **{v: _THING[v] for v in ("jump", "dance", "groove", "sing", "spin")}},
    "vehicle": {**_THING, **{verb: "roll" for verb in ("drive", "walk", "stroll", "run", "glide", "sneak")}},
    "plush": _THING,
    "object": _THING,
}  # fmt: skip
CODED = tuple(CODE["biped"].values())
USUAL = {"biped": "idle", "quadruped": "walk", "bird": "fly", "fish": "swim", "vehicle": "drive", "plush": "groove", "object": "groove"}
TRAVELS = ("walk", "trot", "bound", "tiptoe", "glide", "roll", "flap", "swim")
ADDED = ("sing", "nod", "look", "spin", "breathe")  # on top of what the model does already

# Words that change nothing: "waves hello to the camera" is the clip wave
FILLER = set(
    "a an the it he she they and in on into to at of its his her their your you me us we hello hi goodbye bye everybody everyone people "
    "camera viewer viewers audience crowd forward forwards along across around about scene screen frame stage place spot path room happily "
    "slowly quickly gently softly calmly bit little lightly once twice again times time hand arm both music song beat beats rhythm tune up down off away "
    "from side sides there here with air floor ground table desk while then normally please right words lyrics loudly like that this is are be "
    "over again some few steps step out by past himself herself itself".split()
)

SUBJECTS = {
    "quadruped": "dog puppy beagle poodle cat kitten fox wolf lion tiger bear horse pony cow sheep lamb goat pig deer elephant rhino hippo giraffe zebra "
    "donkey camel rabbit bunny mouse rat hamster squirrel hedgehog raccoon badger beaver otter panda koala lizard crocodile turtle tortoise frog dinosaur "
    "spider ant beetle crab quadruped unicorn leopard cheetah bull moose llama alpaca boar",
    "bird": "bird parrot owl eagle duck goose swan pigeon crow raven sparrow robin seagull flamingo butterfly bat bee moth dragonfly canary hummingbird",
    "fish": "fish shark whale dolphin eel tadpole snake worm caterpillar goldfish ray seahorse carp salmon tuna",
    "vehicle": "car truck van bus train locomotive tractor pickup taxi jeep lorry wagon cart racecar bulldozer firetruck",
    "plush": "plush plushie teddy",
    "biped": "robot astronaut boy girl man woman person child kid hero knight wizard witch scout human android pirate chef king queen prince princess dancer singer "
    "gnome elf dwarf goblin troll ninja soldier clown farmer pilot doctor explorer zombie skeleton character biped mannequin doll santa superhero viking musician",
    "object": "lamp toaster box chair armchair sofa table desk mug cup bottle teapot kettle book clock guitar piano drum radio phone laptop computer hammer drill tree plant "
    "cactus flower mushroom ball balloon house tower vase candle bag suitcase shoe hat umbrella fridge oven pan pot spoon fork pumpkin apple banana cake "
    "donut burger rock stone bin can jar crate barrel lantern globe camera television tv speaker microphone trophy gift present statue door bed shelf object "
    "stool bench pen pencil brush bucket broom basket",
}  # fmt: skip
STIFF = set("robot android mannequin nutcracker tin metal metallic steel iron brass wooden wood plastic porcelain ceramic statue".split())  # characters that do not bend
SUBJECT_KINDS = {word: kind for kind, words in SUBJECTS.items() for word in words.split()}


class Step(NamedTuple):
    do: str  # a clip (its name), a move of kit.asset, or the name of the clip that a model will make
    text: str = ""  # for a model: the sentence
    loop: bool = False  # for a model: does it go round


class Plan(NamedTuple):
    route: str
    kind: str  # "" when nothing tells it: the skeleton will
    steps: tuple[Step, ...]
    why: str
    flavor: str  # the smallest machine that does it
    rig: bool  # a model must draw the skeleton first
    warnings: tuple[str, ...] = ()


def _main_words(text: str) -> list[str]:
    """The words for the thing itself, not for what it holds, wears or sits on."""
    main = re.split(r"\b(?:with|on|in|holding|wearing|who|that|which|and|of|made|from|under|next)\b|[,.;(]", text.lower().replace("_", " ").replace("-", " "))[0]
    return re.findall(r"[a-z]+", main)


def is_stiff(subject: str = "", name: str = "") -> bool:
    """A tin robot keeps the shape of its body and bends at its joints only; a boy or a plush toy is soft."""
    words = {w for text in (subject, name) for word in _main_words(text) for w in (word, word.removesuffix("s"))}
    return (bool(words & STIFF) or any(word.endswith("bot") for word in words)) and not words & {"soft", "plush", "knitted", "rubber"}


UPRIGHT = re.compile(r"\b(on|with) (its |his |her )?two (hind |back )?legs\b|\bupright\b|\blike a (person|human)\b")
ON_FOUR = re.compile(r"\bon (all fours|(its |his |her )?four (legs|paws))\b")


def kind_of(subject: str = "", name: str = "") -> str:
    """biped, quadruped, bird, fish, vehicle, plush, object, or "" when the words do not say. "a fox lamp" is a lamp."""
    for text in (subject, name):
        words = _main_words(text)
        found = [kind for word in words for w in (word, word[:-1] if word.endswith("s") else word) if (kind := SUBJECT_KINDS.get(w))]
        if found:
            kind = "plush" if "plush" in found else found[-1]
            if kind in ("biped", "quadruped", "plush"):  # a fox standing on two legs moves like a person
                kind = "biped" if UPRIGHT.search(text.lower()) else "quadruped" if ON_FOUR.search(text.lower()) else kind
            return kind
    return ""


def verb_of(word: str) -> str:
    """The meaning of a word such as walks, walking, danced; "" when it is no verb of ours."""
    roots = [word]
    for end, replaced in (("ies", "y"), ("es", ""), ("s", ""), ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e")):
        if word.endswith(end) and len(word) > len(end) + 1:
            roots.append(word[: -len(end)] + replaced)
            if replaced == "" and roots[-1][-1:] == roots[-1][-2:-1]:  # hopping, spinning
                roots.append(roots[-1][:-1])
    return next((VERBS.get(r) or r for r in roots if r in VERBS or r in GRAZING), "")


def read(motion: str, subject: str = "", name: str = "") -> list[tuple[str, str]]:
    """The sentence as [(meaning, words)], one per action, in order. The meaning is "" for what is not one of our verbs."""
    own = set(re.findall(r"[a-z]+", f"{subject} {name}".lower()))
    text = re.sub(r"\s+", " ", motion.strip().strip(".!").lower())
    parts = [p.strip() for p in re.split(r"[;,]\s*(?:and\s+then\s+|and\s+|then\s+)?|\s+and\s+then\s+|\s+and\s+|\s+then\s+", text) if p.strip()]
    found: list[tuple[str, str]] = []
    for part in parts:
        meaning = _meaning(part, own)
        if meaning is None:  # "up and down": no action of its own
            if found and not found[-1][0]:
                found[-1] = ("", f"{found[-1][1]} and {part}")
        elif not meaning and found and not found[-1][0]:  # "picks up a hat and puts it on" is one sentence
            found[-1] = ("", f"{found[-1][1]} and {part}")
        else:
            found.append((meaning, part))
    return found


def _meaning(part: str, own: set[str]) -> str | None:
    words = re.findall(r"[a-z_]+", part)
    if part in ("look_around", "dance2"):
        return part
    if re.search(r"\blook\w*\s+(around|left|right|from side)", part):
        return "look_around" if set(words[1:]) <= FILLER | own | {"left"} else ""
    if re.search(r"\b(says?|saying)\s+(hello|hi|goodbye|bye)", part):
        return "wave"
    verbs = [(i, v) for i, w in enumerate(words) if w not in own and (v := verb_of(w))]
    if not verbs:
        return None if set(words) <= FILLER else ""
    two = [v for _, v in verbs[1:] if v != verbs[0][1]]
    others = {w for i, w in enumerate(words) if i != verbs[0][0] and not verb_of(w)} - FILLER - own
    if two or others or (verbs[0][1] in ("wave", "point") and "left" in words):
        return ""  # more than a word can say: "walks like an old man"
    return verbs[0][1]


def _loose(part: str, own: set[str]) -> str:
    """The first verb of ours in it, whatever is around: moves made by code know no nuances."""
    return next((v for w in re.findall(r"[a-z_]+", part) if w not in own and (v := verb_of(w))), "")


def choose(motion: str, kind: str = "", subject: str = "", name: str = "", route: str | None = None, rigged: bool = False) -> Plan:
    """The route for this sentence. `route` is the wish of the user, `rigged`: the asset has its skeleton already."""
    kind = FROM_RIG.get(kind, kind) or kind_of(subject, name)
    if route and route not in ROUTES:
        raise ValueError(f"unknown route {route!r}: {', '.join(ROUTES)}")
    if kind and kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}: {', '.join(KINDS)}")
    if not motion.strip():
        raise ValueError('say what it should do, for example "walks in and waves"')
    if route == "video":
        return _video(motion, kind, "you asked for it")
    if route == "any":
        return _any(motion, kind, "you asked for it", rigged)
    if route == "clips" and kind and kind != "biped":
        raise ValueError(f"ready clips are for what has two arms and two legs, this is {a_kind(kind)}: leave --route out")
    if kind in ("", "biped") and route != "code":
        return _clips(motion, kind, subject, name, rigged)
    return _code(motion, kind or "object", subject, name, bool(route), rigged)


def _clips(motion, kind, subject, name, rigged) -> Plan:
    steps, ready, made, coded = [], [], [], []
    for meaning, words in read(motion, subject, name):
        if meaning in CLIPS and meaning != "sing" or meaning == "dance2":
            steps.append(Step(meaning))
            ready.append(meaning)
        elif meaning in CODE["biped"]:
            steps.append(Step(CODE["biped"][meaning]))
            coded.append(CODE["biped"][meaning])
        else:
            who = {"a", "an", "the", "it", "he", "she", "they", "person", *re.findall(r"[a-z]+", f"{subject} {name}".lower())}
            words = re.sub(rf"^(?:(?:{'|'.join(sorted(who))})\s+)+", "", words)
            steps.append(Step(_clip_name(words), f"A person {words}.", _goes_round(words)))
            made.append(words)
    parts = [f"ready clips ({', '.join(ready)})"] if ready else []
    parts += [f"a model makes {_quoted(made)}"] if made else []
    parts += [f"kit.asset does {', '.join(coded)}"] if coded else []
    who = "Two arms and two legs" if kind else "Nothing says what it is: its skeleton will tell, and"
    why = f"{who}{': ' if kind else ' '}{'; '.join(parts)}."
    warnings = () if kind else ("say what it is with --subject if the choice is wrong",)
    return Plan("clips", kind, tuple(steps), why, FLAVORS[0] if rigged else FLAVORS[1], not rigged, warnings)


def _code(motion, kind, subject, name, forced, rigged) -> Plan:
    table = {**_ANIMAL, **CODE["biped"]} if kind == "biped" else CODE[kind]
    own, steps, lost, asked = set(re.findall(r"[a-z]+", f"{subject} {name}".lower())), [], [], []
    for meaning, words in read(motion, subject, name):
        meaning = meaning or _loose(words, own)
        if meaning in table:
            steps.append(Step(table[meaning]))
        else:
            lost.append(words)
            asked.append(meaning)
    if lost and not forced and kind in ("quadruped", "plush"):  # what code cannot do, a model can
        if kind == "quadruped" and set(asked) <= GRAZING:
            return _any(motion, kind, f"code has no way to do {_quoted(lost)}, a small model for any skeleton has", rigged)
        stays = " It stays on the spot: for a walk before it, cut between two shots." if steps else ""
        return _video(motion, kind, f"code has no way to do {_quoted(lost)}, a video that drives the mesh has.{stays}")
    warnings = [f"nothing here can make {a_kind(kind)} do {_quoted(lost)}. It can: {', '.join(sorted(table))}"] if lost else []
    steps = steps or [Step(table[USUAL[kind]] if USUAL[kind] in table else "walk")]
    steps = list(dict.fromkeys(steps))
    rig = kind in ("biped", "quadruped") and not rigged
    legs = "Its feet stay where they step: the best walk for animals." if kind in ("biped", "quadruped") else "It needs no skeleton of a model."
    why = f"{a_kind(kind).capitalize()}: kit.asset does it ({', '.join(s.do for s in steps)}), free and exact. {legs}"
    return Plan("code", kind, tuple(steps), why, FLAVORS[1] if rig else FLAVORS[0], rig, tuple(warnings))


def _video(motion, kind, reason) -> Plan:
    words = motion.strip().rstrip(".")
    warnings = () if kind not in ("object", "vehicle") else ("rigid things bend like rubber on this route: look at the strip",)
    return Plan("video", kind, (Step(_clip_name(words.lower()), words, _goes_round(words)),), f"A video of the motion drives the mesh: {reason}", FLAVORS[2], False, warnings)


def _any(motion, kind, reason, rigged) -> Plan:
    words = motion.strip().rstrip(".")
    step = Step(_clip_name(words.lower()), words, _goes_round(words))
    return Plan("any", kind, (step,), f"A small model moves the skeleton: {reason}.", FLAVORS[0] if rigged else FLAVORS[1], not rigged, ("paws slip a little: for the background, not for a close-up",))


def _goes_round(words: str) -> bool:
    return bool(re.search(r"walk|run|jog|danc|step|march|swim|clap|sway|graz|skip|crawl|play", words.lower()))


def _clip_name(words: str) -> str:
    kept = [w for w in re.findall(r"[a-z]+", words) if w not in FILLER or w in ("up", "down")]
    return "_".join(kept[:3]) or "move"


def a_kind(kind: str) -> str:
    return {"biped": "a character with two arms and two legs", "quadruped": "an animal on four legs", "plush": "a plush toy", "object": "a thing"}.get(kind, f"a {kind}")


def _quoted(parts: list[str]) -> str:
    return ", ".join(f'"{p}"' for p in parts)


def flavor(plans: list[Plan]) -> str:
    """The machine for these plans together. Video wants its own job: split them with `apart`."""
    return max((p.flavor for p in plans), key=FLAVORS.index)


def apart(plans: list[Plan]) -> list[list[int]]:
    """The requests that can share a job, as lists of their numbers: the video route needs another machine than the rest."""
    groups = [[i for i, p in enumerate(plans) if (p.route == "video") == video] for video in (False, True)]
    return [g for g in groups if g]


# ---------------------------------------------------------------- the lines for the scene

HEIGHTS = {"biped": 1.2, "quadruped": 0.6, "bird": 0.4, "fish": 0.3, "vehicle": 0.5, "plush": 0.4, "object": 0.4}
GAITS = ("trot", "bound", "tiptoe")


def variable(name: str) -> str:
    """A Python name for an asset: "old-lamp 2" -> "old_lamp_2"."""
    word = re.sub(r"\W+", "_", name.lower()).strip("_") or "asset"
    taken = word in {"ctx", "kit", "bpy", "there", "def", "class", "import", "from", "is", "in", "for"}
    return f"the_{word}" if taken or word[0].isdigit() else word


def scene(name: str, plan: Plan, clips: dict[str, dict] | None = None, height: float | None = None, kind: str = "") -> list[str]:
    """The exact lines for build(ctx). `clips` are those of the file: {name: {"seconds", "loop", "speed"}}, as in motion.json."""
    clips, it, kind = clips or {}, variable(name), kind or plan.kind or "object"
    height = height or HEIGHTS[kind]
    lines = [f'{it} = kit.asset.load(ctx.asset("{name}"), height={height:g})']
    if plan.route == "code" and (bones := {"bird": "wings", "fish": "long", "vehicle": "wheels"}.get(kind)):
        if any(s.do in ("flap", "swim", "roll") for s in plan.steps):
            lines.append(f'kit.asset.rig({it}, "{bones}")')
    travels = [s for s in plan.steps if _travels(s, plan, clips)]
    played, now, seconds, legs = [], None, 0.0, kind == "quadruped"
    for i, step in enumerate(plan.steps):
        coded = plan.route == "code" or not step.text and step.do in CODED
        clip = None if coded else clips.get(step.do)
        if step in travels:
            lines += _play(it, played)
            played = []
            path = _path(height, i, plan.steps, step.do in ("flap", "swim"), clip and clip.get("speed"))
            tail = f", first={now or f'ctx.frame({seconds:g})'}" if i and (now or seconds) else ""
            if step.do in ("flap", "swim"):
                lines += [f"kit.asset.glide({it}, {path}{tail})", f"kit.asset.{step.do}({it}{', glide=0.3' if step.do == 'flap' else ''})"]
            elif step.do in ("glide", "roll"):
                lines.append(f"kit.asset.{step.do}({it}, {path}{tail})")
            else:
                gait = f', gait="{step.do}"' if step.do in GAITS else ""
                clip_name = f', clip="{step.do}"' if clip and step.do != "walk" else ""
                lines.append(f"there = kit.asset.walk({it}, {path}{clip_name}{gait}{tail})")
                now = "there"
        elif not coded:
            clip = clip or {"seconds": 3.0, "loop": False}
            length = clip["seconds"] if not clip.get("loop") else max(4.0, clip["seconds"])
            wait = f"{now} + round({seconds:g} * ctx.fps)" if now and seconds else now or (f"ctx.frame({seconds:g})" if seconds else "")
            played.append((wait, step.do))
            seconds = round(seconds + length, 1)
        else:
            if plan.route == "clips" and not played and not i and step.do != "sing":  # sing stands at ease by itself
                played = [("", "idle")]
            lines += _play(it, played)
            played = []
            lines.append(_coded(it, step.do, height, now, i + 1 < len(plan.steps)))
    lines += _play(it, played)
    if legs and plan.route == "code":
        lines.append(f"kit.asset.springs({it})  # tail and ears follow: always last")
    return lines


def _travels(step, plan, clips) -> bool:
    if plan.route == "code":
        return step.do in TRAVELS
    return clips.get(step.do, {}).get("speed", 0) > 0 or step.do in ("walk", "stroll", "run", "sneak")


def _play(it: str, played: list[tuple[str, str]]) -> list[str]:
    if not played:
        return []
    if len(played) == 1 and not played[0][0]:
        return [f'kit.asset.play({it}, "{played[0][1]}")']
    plan = ", ".join(f'({wait or "ctx.frame(0)"}, "{clip}")' for wait, clip in played)
    return [f"kit.asset.play({it}, [{plan}])"]


def _coded(it: str, move: str, height: float, now: str | None, follows: bool) -> str:
    if move == "hop" and (follows or now):  # three hops; alone, it hops through the whole scene
        times = [f"{now} + round({t} * ctx.fps)" for t in (0, 0.7, 1.4)] if now else [f"ctx.frame({t})" for t in (0, 0.7, 1.4)]
        return f"kit.asset.hop({it}, [{', '.join(times)}])"
    if move == "groove":
        return f"kit.asset.groove({it}, ctx.beats)  # the beats of the song; without music: kit.asset.groove({it})"
    if move == "sing":
        return f"kit.asset.sing({it}, ctx.words)  # the sung words"
    if move == "nod":
        return f"kit.asset.nod({it}, [{f'{now} + 6, {now} + 20' if now else 'ctx.frame(0.5), ctx.frame(1.1)'}])"
    if move == "look":
        return f"kit.asset.look({it}, ({2 * height:g}, {-2 * height:g}, {height:g}))  # a place, or an object"
    if move == "spin":
        return f"kit.asset.spin({it}, first={now or 'ctx.frame(0.5)'}, last={f'{now} + ctx.fps' if now else 'ctx.frame(1.7)'})"
    return f"kit.asset.{move}({it})"


def _path(height: float, number: int, steps, flies: bool, speed: float | None) -> str:
    """Comes in and turns to the camera when something follows; crosses the picture when it is alone; leaves when it is last.
    About three seconds long at the speed of its clip: short legs take a short way."""
    follows = any(s.do not in ADDED for s in steps[number + 1 :])
    if flies:
        points = [(-2.2, 0.4, 0.5), (0, -0.4, 1.0), (2.2, 0.4, 0.6)]
    elif follows:
        points = [(-2.0, 1.6), (-0.7, 1.0), (0, 0)]
    elif number:
        points = [(0, 0), (0.9, -0.3), (2.4, 0)]
    else:
        points = [(-1.4, 0.3), (1.4, 0)]
    if speed:
        length = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
        size = min(1.0, max(0.45, 3 * speed / length))
        points = [tuple(v * size for v in p) for p in points]
    return "[" + ", ".join("(" + ", ".join(f"{round(v * height, 2):g}" for v in p) + ")" for p in points) + "]"


def described(plan: Plan, clips: list[dict] | None = None, lines: list[str] | None = None, warnings: list[str] | None = None, file: str = "rigged.glb") -> dict:
    """The `motion` block of asset.json, which the job writes as motion.json. `file` is what the scene loads.

    {"file": "rigged.glb", "kind": "biped", "route": "clips", "why": "...", "steps": ["walk", "wave"], "warnings": [],
     "clips": [{"name": "walk", "seconds": 1.1, "loop": true, "speed": 0.9}],   speed: in heights of the model per second; 0 on the spot
     "scene": ["robot = kit.asset.load(...)", "..."]}
    """
    return {
        "file": file, "kind": plan.kind, "route": plan.route, "why": plan.why, "steps": [s.do for s in plan.steps], "clips": clips or [],
        "scene": lines or [], "warnings": [*plan.warnings, *(warnings or [])],
    }  # fmt: skip
