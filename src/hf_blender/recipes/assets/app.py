import spaces  # isort: skip  (before torch: it stands in for CUDA until a GPU is there)

import gradio as gr
import page
import recipe

recipe.load()
service = page.Service(recipe, spaces.GPU)
PRIVATE = {"api_visibility": "private"}


# None as default is what lets a program leave an argument out
def make(image=None, text=None, settings=None, progress=gr.Progress()):
    yield from service.make({"image": image, "text": text}, settings, progress)


def from_photo(image, *settings, progress=gr.Progress()):
    yield from show({"image": image}, settings, progress)


def from_sentence(text, *settings, progress=gr.Progress()):
    yield from show({"text": text}, settings, progress)


def show(inputs, settings, progress):
    settings = dict(zip(("quality", "faces", "texture", "seed"), settings))
    for files, facts in service.make(inputs, settings, progress):
        if isinstance(files, list):
            model, preview = (next(path for path in files if path.endswith(end)) for end in (".glb", "preview.jpg"))
            yield model, preview, gr.DownloadButton(value=model, interactive=True), words(facts)
        else:
            yield gr.skip(), gr.skip(), gr.skip(), gr.skip()


def words(facts: dict) -> str:
    line = f"{facts['faces']:,} faces · {facts['bytes'] / 1e6:.1f} MB · {facts['seconds']['gpu']:.0f} s of GPU"
    return "\n".join([line, "", *(f"- {warning}" for warning in facts["warnings"])])


with gr.Blocks(title="hf-blender assets", delete_cache=(300, 60 * page.KEPT_MINUTES)) as demo:
    gr.Markdown(
        "# A photo or a sentence in, a 3D asset out\nOne object, seen whole, from a little above and to the side.",
        elem_id="title",
    )
    with gr.Row():
        with gr.Column(scale=4):
            with gr.Tab("Photo"):
                image = gr.Image(type="filepath", image_mode="RGBA", format="png", label="Photo", height=320)
                photo_button = gr.Button("Make the asset", variant="primary")
            with gr.Tab("Sentence"):
                text = gr.Textbox(label="The object", placeholder="a small red wooden sailing boat", lines=3)
                text_button = gr.Button("Make the asset", variant="primary")
            with gr.Accordion("Settings", open=False):
                card = recipe.CARD["settings"]
                quality = gr.Radio(list(card["quality"][1]), value=card["quality"][0], label="Quality")
                faces = gr.Slider(
                    *card["faces"][1:], value=0, step=1000, label="Faces, at most. 0: as the quality says"
                )
                texture = gr.Radio(
                    [("as the quality says", 0), *((str(n), n) for n in card["texture"][1] if n)],
                    value=0,
                    label="Texture, pixels",
                )
                seed = gr.Number(0, precision=0, label="Seed: another number gives other hidden sides")
        with gr.Column(scale=6):
            model = gr.Model3D(label="Asset", height=420, clear_color=(0.93, 0.92, 0.9, 1))
            facts = gr.Markdown()
            download = gr.DownloadButton("Download the GLB", interactive=False)
            preview = gr.Image(label="From all sides", interactive=False)
    gr.Markdown(page.credits(recipe), elem_id="foot")
    settings, shown = [quality, faces, texture, seed], [model, preview, download, facts]
    photo_button.click(from_photo, [image, *settings], shown, concurrency_limit=4, **PRIVATE)
    text_button.click(from_sentence, [text, *settings], shown, concurrency_limit=4, **PRIVATE)
    page.endpoints(service, make, [gr.File(visible=False, type="filepath"), gr.Textbox(visible=False)])

if __name__ == "__main__":
    page.launch(demo)
