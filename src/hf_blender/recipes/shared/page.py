"""What the pages of all our Spaces share: the two endpoints that the command line calls, the look, the words on privacy."""

import tempfile
from pathlib import Path

import gradio as gr
import host

THEME = gr.themes.Base(
    primary_hue="orange", neutral_hue="stone", radius_size="md", font=[gr.themes.GoogleFont("Inter"), "sans-serif"]
)
CSS = """
.gradio-container {max-width: min(1060px, 100vw) !important; margin: auto}
#title h1 {font-size: 1.7rem; margin-bottom: .1rem}
#title p, #foot {opacity: .75}
#foot {font-size: .85rem}
"""
KEPT_MINUTES = 15
WAITING = 20  # calls in the queue. More are told to come back


def credits(recipe) -> str:
    models = " · ".join(f"[{m['id']}](https://huggingface.co/{m['id']})" for m in recipe.CARD["models"])
    return (
        f"Models: {models}. Check the licence of each model for your use.  \n"
        f"Your files are deleted within about {KEPT_MINUTES + 5} minutes. Nothing else is kept, and the log has no names, words or "
        "pictures. The GPU time is taken from your own [ZeroGPU day](https://huggingface.co/docs/hub/spaces-zerogpu#usage-tiers).  \n"
        f"Part of [hf-blender](https://github.com/Wauplin/hf-blender), version {host.version()[:7]}. "
        "Your own copy: *Duplicate this Space*, then set `HF_BLENDER_SPACE_OWNER` to your user name."
    )


class Service:
    """The recipe behind the page and behind the API."""

    def __init__(self, recipe, gpu, size: str = "large"):
        """`gpu` is `spaces.GPU`, given by app.py, which must import `spaces` before anything else."""
        self.recipe, self.size = recipe, size
        self.generate = gpu(host.timed(recipe.generate), duration=recipe.gpu_seconds, size=size)

    def plan(self, settings: dict | None = None) -> dict:
        """What the client asks before a call: is it the version it knows, how much ZeroGPU time must be left."""
        try:
            full = host.settings_of(self.recipe, settings or {})
        except host.Refused as error:
            raise gr.Error(str(error), title="Refused", print_exception=False) from None
        seconds = self.recipe.gpu_seconds(None, full)
        return {
            "api": host.API,
            "version": host.version(),
            "recipe": self.recipe.CARD["name"],
            "settings": full,
            "gpu_seconds": seconds,
            "quota_seconds": seconds * host.QUOTA_FACTOR[self.size],
            "models": self.recipe.CARD["models"],
        }

    def make(self, inputs: dict, settings: dict | None, progress: gr.Progress):
        """A generator, so that a caller who leaves stops the GPU at the next step. Its last value: (files, facts)."""
        with tempfile.TemporaryDirectory() as folder:
            steps = host.make(self.recipe, self.generate, inputs, settings or {}, Path(folder))
            try:
                while True:
                    try:
                        share, text = next(steps)
                    except StopIteration as end:
                        files, facts = end.value
                        break
                    progress(share, desc=text)
                    yield gr.skip(), gr.skip()
            except host.Refused as error:
                raise gr.Error(str(error), title="Refused", print_exception=False) from None
            finally:
                steps.close()
            yield [str(path) for path in files.values()], facts


def endpoints(service: Service, make, inputs: list) -> None:
    """`/plan` and `/make`, without anything to see."""
    settings, files, facts = (
        gr.JSON(visible=False),
        gr.File(visible=False, file_count="multiple"),
        gr.JSON(visible=False),
    )
    gr.Button(visible=False).click(service.plan, settings, facts, api_name="plan", queue=False)
    gr.Button(visible=False).click(make, [*inputs, settings], [files, facts], api_name="make", concurrency_limit=4)


def launch(demo: gr.Blocks) -> None:
    demo.queue(max_size=WAITING).launch(theme=THEME, css=CSS, max_file_size="25mb", show_error=True)
