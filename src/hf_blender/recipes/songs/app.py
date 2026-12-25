import spaces  # isort: skip  (before torch: it stands in for CUDA until a GPU is there)

import json
from html import escape
from pathlib import Path

import gradio as gr
import page
import recipe

recipe.load()
service = page.Service(recipe, spaces.GPU)
PRIVATE = {"api_visibility": "private"}
TAKES = recipe.CARD["settings"]["takes"][2]
LYRICS = "[verse]\nMorning on the paper sea\nA little boat is leaving\n[chorus]\nFold the light and follow me\nNobody is sleeping"
STYLE = "warm indie folk, female voice, fingerpicked guitar, soft drums, hopeful"


def make(style, lyrics, audio, settings, progress=gr.Progress()):
    yield from service.make({"style": style, "lyrics": lyrics, "audio": audio}, settings, progress)


def show(style, lyrics, audio, duration, takes, language, bpm, seed, singer, progress=gr.Progress()):
    settings = {"duration": duration, "takes": takes, "language": language, "bpm": bpm, "seed": seed, "singer": singer}
    for files, facts in service.make({"style": style, "lyrics": lyrics, "audio": audio}, settings, progress):
        if isinstance(files, list):
            songs = [path for path in files if path.endswith(".flac")]
            players = [
                gr.Audio(value=path, label=label(take), visible=True) for path, take in zip(songs, facts["takes"])
            ]
            players += [gr.Audio(value=None, visible=False)] * (TAKES - len(songs))
            yield *players, timed_lyrics(files, facts), remarks(facts), files
        else:
            yield (gr.skip(),) * (TAKES + 3)


def label(take: dict) -> str:
    words = f", {take['sung']:.0%} of the words" if take["words"] else ""
    return f"Take {take['take']}: {take['seconds']:g} s, {take['bpm']:.0f} BPM{words}"


def remarks(facts: dict) -> str:
    lines = [f"Take {take['take']}: {text}" for take in facts["takes"] for text in take["warnings"]]
    best = f"Measured best: take {facts['best']}. Nobody listened: you choose. {facts['seconds']['gpu']:.0f} s of GPU."
    again = "No take has all its words. The other singer, sft in the settings, skips fewer and takes longer."
    more = [] if facts["enough"] or facts["settings"]["singer"] == "sft" else [again]
    return "  \n".join([best, *more, *facts["warnings"], *lines])


def timed_lyrics(files: list, facts: dict) -> str:
    """The lines of the best take with their times. Words that were not heard are struck."""
    path = next((Path(name) for name in files if name.endswith(f"take-{facts['best']}.captions.json")), None)
    if not path:
        return ""
    rows, timed = [], json.loads(path.read_text())
    for number, line in enumerate(timed["lines"]):
        words = [(word["start"], escape(word["text"])) for word in timed["words"] if word["line"] == number]
        lost = " ".join(escape(word["text"]) for word in timed["missing"] if word["line"] == number)
        start = "" if line["start"] is None else f"{line['start'] // 60:.0f}:{line['start'] % 60:04.1f}"
        sung = " ".join(f'<span title="{at:.2f} s">{text}</span>' for at, text in words)
        rows.append(f"<tr><td>{start}</td><td>{sung} {f'<s>{lost}</s>' if lost else ''}</td></tr>")
    return f"<b>Words of take {facts['best']}</b><table>{''.join(rows)}</table>"


with gr.Blocks(title="hf-blender songs", delete_cache=(300, 60 * page.KEPT_MINUTES)) as demo:
    gr.Markdown("# Words in, songs out\nWrite the lyrics, describe the style, keep the best take.", elem_id="title")
    with gr.Row():
        with gr.Column(scale=5):
            style = gr.Textbox(STYLE, label="Style", lines=2, max_length=recipe.fit.STYLE_LETTERS)
            lyrics = gr.Textbox(
                LYRICS, label="Lyrics", lines=11, max_length=recipe.fit.LYRICS_LETTERS,
                info="[verse], [chorus], [bridge]... on their own lines. Empty: instrumental.",
            )  # fmt: skip
            with gr.Accordion("Or bring a song: only its words and beats are found", open=False):
                audio = gr.Audio(type="filepath", sources=["upload"], label="A song made elsewhere")
            button = gr.Button("Make the songs", variant="primary")
        with gr.Column(scale=5):
            card = recipe.CARD["settings"]
            duration = gr.Slider(
                *card["duration"][1:], value=card["duration"][0], step=1, label="Length, seconds. 0: from the lyrics"
            )
            takes = gr.Slider(*card["takes"][1:], value=card["takes"][0], step=1, label="Takes")
            with gr.Accordion("Settings", open=False):
                language = gr.Textbox(card["language"][0], label="Language of the lyrics", info="en, fr, es, ja...")
                bpm = gr.Number(card["bpm"][0], precision=0, label="Beats per minute, 0 to let the model choose")
                seed = gr.Number(card["seed"][0], precision=0, label="Seed of the first take")
                singer = gr.Dropdown(
                    list(recipe.singer.SINGERS),
                    value="turbo",
                    label="Singer",
                    info="sft skips fewer lines, 7 times slower",
                )
            songs = [gr.Audio(label=f"Take {n + 1}", interactive=False, visible=n == 0) for n in range(TAKES)]
            facts = gr.Markdown()
            words = gr.HTML()
            files = gr.File(label="Files", file_count="multiple", interactive=False)
    gr.Markdown(page.credits(recipe), elem_id="foot")
    button.click(
        show,
        [style, lyrics, audio, duration, takes, language, bpm, seed, singer],
        [*songs, words, facts, files],
        concurrency_limit=4,
        **PRIVATE,
    )
    page.endpoints(
        service, make, [gr.Textbox(visible=False), gr.Textbox(visible=False), gr.File(visible=False, type="filepath")]
    )

if __name__ == "__main__":
    page.launch(demo)
