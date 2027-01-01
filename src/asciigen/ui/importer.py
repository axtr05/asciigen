"""Keyboard-only local image chooser."""

import asyncio

from rich.text import Text
from textual import events, on, work
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from asciigen.agent.studio import local_path, read_image
from asciigen.engine.precision import dimensions


class Importer(ModalScreen):
    DEFAULT_CSS = """
    Importer {align:center middle; background:#101015}
    Importer Static {width:70; max-width:96%; height:auto; color:#cbb4f4}
    Importer Input {width:70; max-width:96%}
    """

    def __init__(self, path, settings):
        super().__init__()
        self.path = path
        self.settings = settings
        self.image = None
        self.field = 0
        self.mode = 0
        self.style = 0
        self.resolution = 0
        self.columns = ""
        self.spec = None

    def compose(self):
        yield Static("ASCII//GEN   /   Local image\n", id="title")
        yield Input(value=self.path, placeholder="Paste an image path and press Enter", id="path")
        yield Static("Enter open   Esc cancel", id="options")

    def on_mount(self):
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
        screen = Text(f"{im.width}×{im.height} pixels\n\n", "#aba7bc")
        selection = ["Automatic", "Maximum", "Custom  " + (self.columns or "type columns")][
            self.resolution
        ]
        for i, (label, value) in enumerate(
            (
                ("Color", ("RGB Color", "Grayscale")[self.mode]),
                ("Style", ("ASCII · Black", "Photographic", "ASCII · Neutral")[self.style]),
                ("Resolution", selection),
            )
        ):
            screen.append(
                f"{'❯' if i == self.field else ' '} {label:<14} ‹ {value} ›\n",
                "bold #cbb4f4" if i == self.field else "#c8c5d0",
            )
        screen.append(
            "\n"
            + (
                "Ink and background colors preserve photographic tones."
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
                self.spec = dimensions(
                    im,
                    self.settings,
                    ("rgb", "gray")[self.mode],
                    ("auto", "maximum", self.columns)[self.resolution],
                    style="photographic" if self.style == 1 else "ascii",
                    background="neutral" if self.style == 2 else "black",
                )
                info = self.spec.estimate
                if self.spec.width * self.spec.height > 1_000_000:
                    info += " · large grid"
            except ValueError as exc:
                info = str(exc)
        screen.append(
            "\n" + info + "\n\n↑↓ select   ←→ change   Enter convert   Esc cancel", "#b9b6c5"
        )
        self.query_one("#options", Static).update(screen)

    def on_key(self, event: events.Key):
        key = event.key
        if key == "escape":
            event.stop()
            self.dismiss(None)
            return
        if self.image is None:
            return
        event.stop()
        if key == "enter" and self.spec:
            self.dismiss((self.image, self.spec))
            return
        if key in {"up", "down"}:
            self.field = (self.field + (1 if key == "down" else -1)) % 3
        elif key in {"left", "right"}:
            if self.field == 1:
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
