"""Keyboard-only local image chooser."""

import asyncio

from rich.text import Text
from textual import events, on, work
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from asciigen.agent.studio import local_path, read_image
from asciigen.engine.precision import PrecisionOptions


class Importer(ModalScreen):
    PRESETS = ("configured", "fast", "balanced", "quality")
    DEFAULT_CSS = """
    Importer {align:center middle; background:#101015}
    Importer Static {width:70; max-width:96%; height:auto; color:#cbb4f4}
    Importer Input {width:70; max-width:96%}
    """

    def __init__(self, path, settings, *, for_prompts=False, image=None, options=None):
        super().__init__()
        self.path = path
        self.settings = settings
        self.image = image
        self.for_prompts = for_prompts
        self.preset = self.PRESETS.index(settings.generation)
        self.ink_revision = options.ink_revision if options and options.style == "ascii" else 2
        self.field = 0
        self.mode = int(options is not None and options.mode == "gray")
        self.style = (
            1
            if options and options.style == "photographic"
            else 2
            if options and options.background == "neutral"
            else 0
        )
        resolution = options.resolution if options else "auto"
        self.resolution = 2 if isinstance(resolution, int) else int(resolution == "maximum")
        self.columns = str(resolution) if self.resolution == 2 else ""
        self.spec = None

    def compose(self):
        title = (
            "Precision prompts"
            if self.for_prompts
            else "Retained source"
            if self.image
            else "Local image"
        )
        yield Static(f"ASCII//GEN   /   {title}\n", id="title")
        if not self.for_prompts and self.image is None:
            yield Input(
                value=self.path, placeholder="Paste an image path and press Enter", id="path"
            )
        yield Static("Enter open   Esc cancel", id="options")

    def on_mount(self):
        if self.for_prompts or self.image is not None:
            self.describe()
            return
        self.query_one(Input).focus()
        if self.path:
            self.load(self.path)

    @on(Input.Submitted)
    def open_image(self, event):
        event.stop()
        self.load(event.value)

    @work(exclusive=True)
    async def load(self, value):
        field = self.query_one(Input)
        options = self.query_one("#options", Static)
        field.disabled = True
        options.update("Decoding local image…")
        try:
            self.image = await asyncio.to_thread(read_image, local_path(value))
        except Exception as exc:
            field.disabled = False
            field.focus()
            options.update(Text(str(exc) + "\nEnter retry   Esc cancel"))
            return
        field.display = False
        self.describe()

    def describe(self):
        im = self.image
        source = (
            f"{im.width}×{im.height} pixels"
            if im
            else "Character grid follows the generated source"
        )
        screen = Text(f"{source}\n\n", "#aba7bc")
        selection = ["Automatic", "Maximum", "Custom  " + (self.columns or "type columns")][
            self.resolution
        ]
        fields = (
            ("Color", ("RGB Color", "Grayscale")[self.mode]),
            ("Style", ("ASCII · Black", "Photographic", "ASCII · Neutral")[self.style]),
            ("Resolution", selection),
        )
        if self.for_prompts:
            mode = self.settings.model_copy(update={"generation": self.PRESETS[self.preset]})
            model = mode.inference_settings()
            fields += (
                (
                    "Generation",
                    f"{mode.generation.title()} · {model.resolution}px · {model.diffusion_steps} steps",
                ),
            )
        for i, (label, value) in enumerate(fields):
            screen.append(
                f"{'❯' if i == self.field else ' '} {label:<14} ‹ {value} ›\n",
                "bold #cbb4f4" if i == self.field else "#c8c5d0",
            )
        screen.append(
            "\n"
            + (
                "Hybrid ANSI · stroke and cell background colors depict the image."
                if self.style == 1
                else "Colored strokes form the image on a uniform canvas."
            ),
            "#aba7bc",
        )
        self.spec = None
        if self.resolution == 2 and not self.columns:
            info = "Enter a column count"
        else:
            try:
                options = PrecisionOptions(
                    mode=("rgb", "gray")[self.mode],
                    resolution=("auto", "maximum", self.columns)[self.resolution],
                    style="photographic" if self.style == 1 else "ascii",
                    background="neutral" if self.style == 2 else "black",
                    ink_revision=2 if self.style == 2 else self.ink_revision,
                )
                self.spec = options if self.for_prompts else options.grid(im, self.settings)
                if self.for_prompts:
                    info = "New visual prompts · /classic restores Classic"
                else:
                    info = self.spec.estimate
                    if self.spec.width * self.spec.height > 1_000_000:
                        info += " · large grid"
            except ValueError as exc:
                info = str(exc)
        action = "apply" if self.for_prompts else "convert"
        screen.append(f"\n{info}\n\n↑↓ select   ←→ change   Enter {action}   Esc cancel", "#b9b6c5")
        self.query_one("#options", Static).update(screen)

    def on_key(self, event: events.Key):
        key = event.key
        if key == "escape":
            event.stop()
            self.dismiss(None)
            return
        if not self.for_prompts and self.image is None:
            return
        event.stop()
        if key == "enter" and self.spec:
            self.dismiss((self.PRESETS[self.preset] if self.for_prompts else self.image, self.spec))
            return
        if key in {"up", "down"}:
            self.field = (self.field + (1 if key == "down" else -1)) % (
                4 if self.for_prompts else 3
            )
        elif key in {"left", "right"}:
            if self.field == 3:
                self.preset = (self.preset + (1 if key == "right" else -1)) % len(self.PRESETS)
            elif self.field == 1:
                self.style = (self.style + (1 if key == "right" else -1)) % 3
            elif self.field == 2:
                self.resolution = (self.resolution + (1 if key == "right" else -1)) % 3
            else:
                self.mode = 1 - self.mode
        elif self.field == 2 and self.resolution == 2:
            if key == "backspace":
                self.columns = self.columns[:-1]
            elif len(key) == 1 and key in "0123456789" and len(self.columns) < 5:
                self.columns += key
        self.describe()
