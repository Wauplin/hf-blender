import spaces  # isort: skip  (before torch: it stands in for CUDA until a GPU is there)

import gradio as gr
import page
import recipe

recipe.load()
service = page.Service(recipe, spaces.GPU)
PRIVATE = {"api_visibility": "private"}
TAKES = recipe.CARD["settings"]["takes"][2]
LYRICS = "[verse]\nMorning on the paper sea\nA little boat is leaving\n[chorus]\nFold the light and follow me\nNobody is sleeping"
STYLE = "warm indie folk, female voice, fingerpicked guitar, soft drums, hopeful"


def make(style, lyrics, settings, progress=gr.Progress()):
    yield from service.make({"style": style, "lyrics": lyrics}, settings, progress)


def show(style, lyrics, duration, takes, language, bpm, seed, progress=gr.Progress()):
    settings = {"duration": duration, "takes": takes, "language": language, "bpm": bpm, "seed": seed}
    for files, facts in service.make({"style": style, "lyrics": lyrics}, settings, progress):
        if isinstance(files, list):
            songs = [gr.Audio(value=path, visible=True) for path in files]
            songs += [gr.Audio(value=None, visible=False)] * (TAKES - len(files))
            yield *songs, f"{len(files)} × {duration:.0f} s · {facts['seconds']['gpu']:.0f} s of GPU"
        else:
            yield (gr.skip(),) * (TAKES + 1)


with gr.Blocks(title="hf-blender songs", delete_cache=(300, 60 * page.KEPT_MINUTES)) as demo:
    gr.Markdown("# Words in, songs out\nWrite the lyrics, describe the style, keep the best take.", elem_id="title")
    with gr.Row():
        with gr.Column(scale=5):
            style = gr.Textbox(STYLE, label="Style", lines=2, max_length=recipe.STYLE_LETTERS)
            lyrics = gr.Textbox(
                LYRICS, label="Lyrics", lines=11, max_length=recipe.LYRICS_LETTERS,
                info="[verse], [chorus], [bridge]... on their own lines. Empty: instrumental.",
            )  # fmt: skip
            button = gr.Button("Make the songs", variant="primary")
        with gr.Column(scale=5):
            card = recipe.CARD["settings"]
            duration = gr.Slider(*card["duration"][1:], value=card["duration"][0], step=1, label="Length, seconds")
            takes = gr.Slider(*card["takes"][1:], value=card["takes"][0], step=1, label="Takes")
            with gr.Accordion("Settings", open=False):
                language = gr.Textbox(card["language"][0], label="Language of the lyrics", info="en, fr, es, ja...")
                bpm = gr.Number(card["bpm"][0], precision=0, label="Beats per minute, 0 to let the model choose")
                seed = gr.Number(card["seed"][0], precision=0, label="Seed of the first take")
            songs = [gr.Audio(label=f"Take {n + 1}", interactive=False, visible=n == 0) for n in range(TAKES)]
            facts = gr.Markdown()
    gr.Markdown(page.credits(recipe), elem_id="foot")
    button.click(
        show, [style, lyrics, duration, takes, language, bpm, seed], [*songs, facts], concurrency_limit=4, **PRIVATE
    )
    page.endpoints(service, make, [gr.Textbox(visible=False), gr.Textbox(visible=False)])

if __name__ == "__main__":
    page.launch(demo)
