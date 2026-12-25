import spaces  # isort: skip  (before torch: it stands in for CUDA until a GPU is there)

import gradio as gr
import page
import recipe

recipe.load()
service = page.Service(recipe, spaces.GPU)
PRIVATE = {"api_visibility": "private"}


def make(image, settings, progress=gr.Progress()):
    yield from service.make({"image": image}, settings, progress)


def show(image, resolution, faces, texture, seed, progress=gr.Progress()):
    settings = {"resolution": resolution, "faces": faces, "texture": texture, "seed": seed}
    for files, facts in service.make({"image": image}, settings, progress):
        if isinstance(files, list):
            model = next(path for path in files if path.endswith(".glb"))
            yield model, gr.DownloadButton(value=model, interactive=True), words(facts)
        else:
            yield gr.skip(), gr.skip(), gr.skip()


def words(facts: dict) -> str:
    return f"{facts['faces']:,} faces · {facts['bytes'] / 1e6:.1f} MB · {facts['seconds']['gpu']:.0f} s of GPU"


with gr.Blocks(title="hf-blender assets", delete_cache=(300, 60 * page.KEPT_MINUTES)) as demo:
    gr.Markdown(
        "# A photo in, a 3D asset out\nOne object, seen whole, well lit. A plain background helps.", elem_id="title"
    )
    with gr.Row():
        with gr.Column(scale=4):
            image = gr.Image(type="filepath", image_mode="RGBA", format="png", label="Photo", height=320)
            button = gr.Button("Make the asset", variant="primary")
            with gr.Accordion("Settings", open=False):
                card = recipe.CARD["settings"]
                resolution = gr.Radio(list(card["resolution"][1]), value=card["resolution"][0], label="Resolution")
                faces = gr.Slider(*card["faces"][1:], value=card["faces"][0], step=1000, label="Faces, at most")
                texture = gr.Radio(list(card["texture"][1]), value=card["texture"][0], label="Texture, pixels")
                seed = gr.Number(card["seed"][0], precision=0, label="Seed: another number gives another take")
        with gr.Column(scale=6):
            model = gr.Model3D(label="Asset", height=420, clear_color=(0.93, 0.92, 0.9, 1))
            facts = gr.Markdown()
            download = gr.DownloadButton("Download the GLB", interactive=False)
    gr.Markdown(page.credits(recipe), elem_id="foot")
    button.click(
        show, [image, resolution, faces, texture, seed], [model, download, facts], concurrency_limit=4, **PRIVATE
    )
    page.endpoints(service, make, [gr.File(visible=False, type="filepath")])

if __name__ == "__main__":
    page.launch(demo)
