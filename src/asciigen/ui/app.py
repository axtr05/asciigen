import asyncio
import secrets
import sqlite3
import time
from functools import partial

import httpx
from rich.cells import cell_len
from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, ScrollableContainer
from textual.widgets import Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

from asciigen.agent.intent import Intent, resolve_intent
from asciigen.agent.planner import URL
from asciigen.agent.studio import Studio
from asciigen.config import PRESETS, Settings
from asciigen.engine.animation import (
    Cancelled,
    Control,
    RevealCache,
    frame_count,
    reveal_duration,
    typography,
)
from asciigen.engine.evaluate import ANSI, select_render
from asciigen.engine.grid_export import export_notice
from asciigen.engine.precision import PrecisionOptions, Spec
from asciigen.engine.precision import convert as convert_grid
from asciigen.engine.precision import dimensions as precision_dimensions
from asciigen.engine.render import font_file, ratio
from asciigen.ui.artwork import Artwork, ink_styles, margin_shift
from asciigen.ui.importer import Importer
from asciigen.ui.local import copy_grid, inventory

BUSY_COMMANDS = {
    "exit",
    "cancel",
    "skip",
    "motion",
    "help",
    "stats",
    "settings",
    "full",
    "clear",
    "new",
}

COMMANDS = {
    "new": "start a fresh conversation",
    "back": "restore the previous completed artwork",
    "context": "show prompt settings, active artwork and recent edits",
    "rerender": "render the current source again",
    "larger": "increase the active character width to the next canvas size",
    "columns": "rerender at an exact width within the active renderer’s limits",
    "contrast": "use stronger local contrast and tonal separation",
    "tone": "adjust ASCII brightness (dark or light)",
    "palette": "set the printable ASCII palette",
    "help": "show commands",
    "clear": "clear the viewport and session log",
    "exit": "close studio",
    "list": "list recent stored works",
    "fast": "single-step Turbo and fast planner",
    "balanced": "four-step Turbo at 512 pixels",
    "quality": "28-step conventional SDXL at 1024 pixels",
    "variation": "create a fresh image with a new seed",
    "think": "toggle deep planner",
    "mono": "monochrome ASCII",
    "color": "true-color ANSI",
    "ascii": "strict ASCII",
    "gray": "grayscale ANSI",
    "blocks": "Unicode blocks",
    "braille": "Unicode dots",
    **{
        k: f"target {v[0]} columns" if k in ("gallery", "master") else f"target {v[0]}×{v[1]}"
        for k, v in PRESETS.items()
    },
    "animation": "select cinematic, quick, instant or extended",
    "motion": "off for static artwork, on to restore motion",
    "countdown": "on or off for the extended reveal",
    "animate": "toggle live scanline",
    "pause": "pause or resume live scanline",
    "skip": "finish current reveal",
    "regenerate": "repeat previous prompt and seed",
    "classic": "use the classic renderer for new prompts",
    "precision": "choose style, color, grid and generation preset · /precision current reuses a source",
    "image": "[local path] · convert an image to RGB or grayscale ASCII",
    "save": "original/max · precision images also support txt, ansi, png [4k], html, svg",
    "stats": "show device and render statistics",
    "models": "list Ollama models",
    "settings": "show preferences",
    "text": "responsive bold lettering, or /text @slant WORD",
    "history": "browse artwork, reopen by ID, or /history clear",
    "seed": "set integer or random",
    "fit": "toggle fit versus full canvas",
    "speed": "reveal rate, 0 for instant",
    "copy": "copy displayed artwork",
    "full": "toggle full screen",
    "cancel": "cancel active work",
}


def plain_label(value):
    """Render user, service and history labels as text, including intentional line breaks."""
    return "".join(c if c == "\n" or c.isprintable() else " " for c in str(value))


class Viewport(ScrollableContainer):
    def scroll_to(self, *args, **kwargs):
        # Interpolating a page of truecolor cells can queue many full frames.
        if self.is_mounted and self.query_one(Artwork).precision is not None:
            kwargs["animate"] = False
        super().scroll_to(*args, **kwargs)


class StudioApp(App):
    TITLE = "ASCII//GEN"
    CSS = """
    Screen {background:#101015; color:#d9d7e1}
    #brand, #status, #keys {height:1; padding:0 2; text-wrap:nowrap; text-overflow:ellipsis}
    #brand {background:#191820; color:#c6b2ef}
    #stage {height:1fr; layers:canvas welcome panel}
    #viewport {layer:canvas; align:center middle; scrollbar-size:1 1}
    #art {color:#e6e4eb; text-wrap:nowrap}
    #welcome {layer:welcome; width:100%; height:100%; content-align:center middle; text-align:center}
    .panel {layer:panel; height:100%; width:100%; padding:1 2; background:#14141b; color:#ccc9d7; scrollbar-size:1 1; border:none}
    OptionList:focus, RichLog:focus {border:none; background:#14141b}
    OptionList:focus > .option-list--option-highlighted {background:#383047; color:#ecdefe}
    #status {color:#c8b5ed}
    #keys {color:#aba7bc}
    Input, Input:focus {height:3; border:none; padding:1 2; background:#201e29; color:#f0ebfb}
    Input > .input--placeholder {color:#bbb5cb}
    Input > .input--suggestion {color:#9489ae}
    .compact Input, .compact Input:focus {height:1; padding:0 2}
    .expanded #brand,.expanded #keys,.expanded Input {display:none}
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancel", priority=True),
        Binding("ctrl+k", "skip", "Skip", priority=True),
        ("f11", "full", "Fullscreen"),
        Binding("ctrl+y", "copy", "Copy", priority=True),
        Binding("ctrl+s", "save", "Export", priority=True),
        Binding("ctrl+p", "recall", "Recall", priority=True),
        Binding("ctrl+c", "quit", "Exit", priority=True),
        Binding("ctrl+n", "recall(-1)", "Newer", priority=True),
        Binding("f1", "panel('help')", "Help", priority=True),
        Binding("f2", "panel('conversation')", "Conversation", priority=True),
        Binding("f3", "panel('history')", "History", priority=True),
        Binding("f4", "latest", "Latest", priority=True),
        Binding("f6", "focus_input", "Prompt", priority=True),
        Binding("f8", "fit", "Fit", priority=True),
        Binding("space", "history_mark", show=False, priority=True),
        Binding("ctrl+a", "history_mark_all", show=False, priority=True),
        Binding("ctrl+d", "history_delete", show=False, priority=True),
        Binding("y,Y", "history_confirm", show=False, priority=True),
        Binding("n,N", "history_decline", show=False, priority=True),
    ]

    def __init__(self, studio=None, initial=None, *, initial_spec=None):
        super().__init__()
        self.studio = studio or Studio()
        try:
            self.studio.s = Settings.model_validate(
                {**self.studio.s.model_dump(), **self.studio.store.pref("ui")}
            )
            self.state = ""
        except (TypeError, ValueError):
            self.state = "Invalid saved preferences · using configuration defaults"
        self.reveals = RevealCache()
        self.initial = initial
        self.initial_spec = initial_spec
        self.prompt_precision = initial_spec if isinstance(initial_spec, PrecisionOptions) else None
        self.original_art = ""
        self.result = None
        self.control = Control()
        self.revealing = False
        self.busy = False
        self.revision = 0
        self.tick = 0
        self.trail = []
        self.pending_tone = ""
        self.recall_index = -1
        self.draft = ""
        self.recalled = None
        self.resize_timer = None
        self.resize_control = None
        self.geometry_timer = None
        self.pending_geometry = None
        self.preview_owner = None
        self.previews = {}
        self.display_fit = False
        self.panel = ""
        self.history_rows = []
        self.history_marks: set[int] = set()
        self.history_pending: tuple[int, ...] = ()
        self.history_notice = ""
        self.last_id = None
        self.request_line = ""
        self.active_prompt = ""
        self.grid = ""
        self.device_lines = ("Checking local models and GPU…",)

    def compose(self) -> ComposeResult:
        yield Static(id="brand")
        with Container(id="stage"):
            with Viewport(id="viewport"):
                yield Artwork("", id="art", markup=False)
            yield Static(id="welcome")
            yield RichLog(id="conversation", classes="panel", markup=False, wrap=True, min_width=1)
            yield RichLog(
                id="help", classes="panel", markup=False, wrap=True, min_width=1, auto_scroll=False
            )
            yield OptionList(id="history", classes="panel")
        yield Static(id="status")
        yield Input(
            placeholder="❯  Describe an artwork or type / for commands",
            max_length=800,
            select_on_focus=False,
        )
        yield Static(id="keys")

    def on_mount(self):
        from textual.suggester import SuggestFromList

        for panel in self.query(".panel"):
            panel.display = False
        box = self.query_one(Input)
        box.suggester = SuggestFromList(["/" + k for k in COMMANDS])
        box.focus()
        self.chrome()
        self.check_device()
        self.live_timer = self.set_interval(
            0.8, self.live_tick, pause=not (self.studio.s.live and self.studio.s.motion)
        )
        if self.initial:
            self.call_after_refresh(self.start, *self.initial, spec=self.initial_spec)
            self.initial = None

    def check_device(self):
        self.device_lines = ("Checking local models and GPU…",)
        self.run_worker(self.device, group="inventory", exclusive=True)

    async def device(self):
        self.device_lines = await asyncio.to_thread(inventory, self.studio.s.model_copy())
        # The inventory worker can finish after the screen has been removed.
        if self.is_running and self.query("#brand"):
            self.chrome()

    def bounds(self):
        v = self.query_one("#viewport").content_size
        return (max(1, v.width), max(1, v.height)) if self.studio.s.fit else None

    def prompt_settings(self):
        s = self.studio.s
        renderer = (
            f"Precision · {self.prompt_precision.label}" if self.prompt_precision else "Classic"
        )
        return f"{renderer} · {s.generation.title()}"

    def chrome(self):
        s = self.studio.s
        title = (
            self.panel.capitalize()
            or self.active_prompt
            or (self.result.prompt if self.result else "Local studio")
        )
        brand = Text("ASCII//GEN", style="bold #cbb4f4")
        brand.append("   /   ", "#786e89")
        brand.append(plain_label(title), "#d5d1de")
        self.query_one("#brand", Static).update(brand)
        welcome = self.query_one("#welcome", Static)
        welcome.display = not self.busy and not self.result
        self.screen.set_class(not welcome.display or self.size.height <= 30, "compact")
        if welcome.display:
            card = Text("What shall we draw?\n\n", "bold #e1d5f7")
            mode = s.inference_settings()
            steps = mode.diffusion_steps
            card.append(
                f"Offline  ·  {self.prompt_settings()} ({steps} step{'s' if steps != 1 else ''})\n\n",
                "#bca5e3",
            )
            card.append(plain_label("\n".join(self.device_lines)), "#b9b6c5")
            welcome.update(card)
        label = Text()
        if self.state == "Complete":
            label.append("● Complete", "#96cea9")
        elif self.state:
            label.append(("◌  " if self.busy else "") + self.state)
        if self.panel == "history":
            pending = len(self.history_pending)
            label = Text(
                f"Delete {pending} history entr{'y' if pending == 1 else 'ies'}?"
                if pending
                else self.history_notice,
                "#c8b5ed",
            )
            if pending:
                ids = ", ".join(f"#{i}" for i in self.history_pending[:4])
                suffix = " …" if pending > 4 else ""
                label.append(f"   {ids}{suffix}", "bold #f2d1b0")
            elif self.history_marks:
                label.append(f"   {len(self.history_marks)} marked", "bold #aadebc")
        elif self.panel and not self.busy:
            label = Text()
        if self.grid and not self.panel and (not self.busy or self.revealing):
            fitting = self.display_fit if self.result and self.result.master else s.fit
            label.append("   " + ("Fit" if fitting else "Full") + "  " + self.grid, "#b9b6c5")
        if self.screen.has_class("expanded"):
            label.append("   F8 fit/full   Esc return", "#ada5c2")
        self.query_one("#status", Static).update(label)
        self.hints()

    @on(Input.Changed)
    def hints(self):
        line = self.query_one(Input).value
        if self.panel == "history":
            hint = (
                "Y confirm   N/Esc cancel"
                if self.history_pending
                else "↑↓ move  Enter open  Space mark  Ctrl+A all  Ctrl+D delete  Esc back"
            )
        elif self.panel:
            hint = "↑↓ browse   PgUp/PgDn scroll   Esc return"
        elif line.startswith("/") and " " not in line:
            matches = ["/" + k for k in COMMANDS if ("/" + k).startswith(line)]
            hint = COMMANDS.get(line[1:]) or "   ".join(matches[:6]) or "Unknown command   F1 help"
        elif self.busy:
            hint = (
                "Esc cancel   F1 help"
                if self.revealing
                else "Esc cancel   Ctrl+K skip reveal   F1 help"
            )
        elif self.result:
            hint = "F11 inspect   F8 fit/full   F3 history   Ctrl+S save   /context   F1 help"
        else:
            hint = "Enter send   F1 help   F2 chat   F3 history   Ctrl+P recall"
        self.query_one("#keys", Static).update(Text(hint))

    def status(self, msg):
        self.state = plain_label(msg)
        self.chrome()

    def message(self, msg):
        self.query_one("#conversation", RichLog).write(Text(plain_label(msg)))
        if not self.busy:
            self.status(str(msg).split("\n")[0])

    def show_art(self, art, result=None):
        active = result or self.result
        canvas = self.query_one(Artwork)
        if active is not self.preview_owner:
            self.previews.clear()
            self.preview_owner = active if active and active.master else None
        if active and active.master:
            self.display_fit = self.studio.s.fit and active.image is not None
            if active.preview and active.preview.data.nbytes <= 2**20:
                self.previews[active.preview.spec.size] = active.preview
                if len(self.previews) > 3:
                    del self.previews[next(iter(self.previews))]
            current = active.preview or active.master
            same = canvas.precision is current
            canvas.precision = current
            w, h = current.spec.size
            if not same:
                canvas.styles.width = w
                canvas.styles.height = h
                canvas.update("")
                canvas.refresh()
            self.grid = f"{w}×{h}"
            if active.preview:
                self.grid += f"   master {active.master.spec.width}×{active.master.spec.height}"
            self.chrome()
            return w, h
        canvas.precision = None
        grid = Text.from_ansi(art, no_wrap=True, overflow="ignore")
        rows = grid.plain.splitlines()
        width = max(map(cell_len, rows), default=0)
        grid_size = f"{width}×{len(rows)}" if rows else ""
        changed = self.grid != grid_size
        self.grid = grid_size
        canvas.shades = None
        canvas.shift = 0
        if (
            active
            and (active.image is not None or active.font == "bold")
            and active.settings.mode == "ascii"
            and art.isascii()
        ):
            bounds = self.bounds()
            if bounds and width <= bounds[0]:
                canvas.shift = margin_shift(active.art, width)
            if self.studio.s.terminal_shading:
                canvas.shades = ink_styles(
                    active.settings.font or font_file(), active.settings.font_px
                )
        canvas.styles.width = width
        canvas.styles.height = len(rows)
        canvas.update(grid)
        if changed:
            self.chrome()
        return width, len(rows)

    def close_panel(self):
        if self.panel:
            self.query_one("#" + self.panel).display = False
            if self.panel == "history":
                self.history_marks.clear()
                self.history_pending = ()
            self.panel = ""
        self.chrome()
        self.query_one("#viewport" if self.screen.has_class("expanded") else "Input").focus()

    def action_focus_input(self):
        if self.screen.has_class("expanded"):
            self.action_full()
        self.close_panel()

    def action_panel(self, name):
        previous = self.panel
        self.action_focus_input()
        if previous == name:
            return
        if name == "history":
            self.load_history()
        elif name == "help":
            help_log = self.query_one("#help", RichLog)
            help_log.clear()
            help_log.write(Text("Keyboard", "bold #cbb4f4"))
            help_log.write(
                "Enter send    Ctrl+P / Ctrl+N older / newer prompt    F6 focus input\nF2 conversation    F3 history    F4 latest artwork    F1 help\nF11 inspect    F8 fit/full    Tab focus canvas    Arrows / PgUp / PgDn scroll\nCtrl+K skip    Esc cancel or return    Ctrl+Y copy    Ctrl+S save    Ctrl+C exit"
            )
            help_log.write(
                "In F3 History, Space marks an entry, Ctrl+A marks all, and Ctrl+D requests deletion. "
                "Y confirms. N or Esc cancels."
            )
            help_log.write(Text("\nCommands", "bold #cbb4f4"))
            for key, value in COMMANDS.items():
                entry = Text(f"/{key:<14}", "#cbb4f4")
                entry.append(value, "#ccc9d7")
                help_log.write(entry)
            help_log.scroll_home(animate=False)
        self.panel = name
        view = self.query_one("#" + name)
        view.display = True
        view.focus()
        self.chrome()

    def check_action(self, action, parameters):
        if isinstance(self.screen, Importer) and action != "quit":
            return False
        if action.startswith("history_"):
            if self.panel != "history" or not self.query_one("#history").has_focus:
                return False
            if action in {"history_confirm", "history_decline"}:
                return bool(self.history_pending)
            return bool(self.history_rows) and not self.history_pending
        return super().check_action(action, parameters)

    def history_prompt(self, row):
        idx, prompt, seed, _, _ = row
        marked = idx in self.history_marks
        line = Text("[*]" if marked else "[ ]")
        line.stylize("bold #aadebc" if marked else "#958ea7")
        line.append(f" {idx:4}    {plain_label(prompt)}    ·    {seed}")
        return line

    def load_history(self, index=0):
        self.history_rows = self.studio.store.history(limit=-1)
        self.history_marks.intersection_update(row[0] for row in self.history_rows)
        self.populate_history(index)
        self.history_notice = "" if self.history_rows else "No saved history"

    def populate_history(self, index):
        view = self.query_one("#history", OptionList)
        view.clear_options()
        if self.history_rows:
            view.add_options(
                Option(self.history_prompt(row), id=str(row[0])) for row in self.history_rows
            )
            view.highlighted = min(index, len(self.history_rows) - 1)

    def action_history_mark(self):
        view = self.query_one("#history", OptionList)
        if view.highlighted is None:
            return
        row = self.history_rows[view.highlighted]
        self.history_marks.symmetric_difference_update({row[0]})
        view.replace_option_prompt_at_index(view.highlighted, self.history_prompt(row))
        self.history_notice = ""
        self.chrome()

    def action_history_mark_all(self):
        view = self.query_one("#history", OptionList)
        self.history_marks.update(row[0] for row in self.history_rows)
        self.populate_history(view.highlighted or 0)
        self.history_notice = ""
        self.chrome()

    def action_history_delete(self):
        view = self.query_one("#history", OptionList)
        if self.history_marks:
            self.history_pending = tuple(sorted(self.history_marks))
        elif view.highlighted is not None:
            self.history_pending = (self.history_rows[view.highlighted][0],)
        self.chrome()

    def action_history_decline(self):
        self.history_pending = ()
        self.history_notice = "Deletion cancelled"
        self.chrome()

    def action_history_confirm(self):
        pending = self.history_pending
        self.history_pending = ()
        try:
            count = self.studio.store.delete_history(pending)
        except sqlite3.Error:
            self.history_notice = "Could not delete history · try again"
        else:
            removed = set(pending)
            self.trail = [idx for idx in self.trail if idx not in removed]
            self.recall_index = -1
            if self.last_id in removed:
                self.last_id = self.trail[-1] if self.trail else None
            if self.result and self.result.history_id in removed:
                self.result.history_id = None
            self.history_marks.clear()
            view = self.query_one("#history", OptionList)
            self.load_history(view.highlighted or 0)
            self.history_notice = f"Deleted {count} history entr{'y' if count == 1 else 'ies'}"
        self.chrome()

    @on(OptionList.OptionSelected)
    async def open_selection(self, event):
        if self.panel != "history" or self.history_pending:
            return
        self.close_panel()
        try:
            await self.command("history", event.option.id)
        except (ValueError, OSError) as exc:
            self.message(exc)

    async def action_latest(self):
        self.action_focus_input()
        if (
            self.last_id
            and not self.busy
            and (not self.result or self.last_id != self.result.history_id)
        ):
            try:
                await self.command("history", str(self.last_id))
            except (ValueError, OSError) as exc:
                self.message(exc)

    async def action_fit(self):
        await self.command("fit", "")

    def start(
        self,
        prompt,
        image=None,
        text=False,
        font="bold",
        seed=None,
        fresh=False,
        retained=None,
        edit=False,
        source_key="",
        spec=None,
    ):
        if self.busy:
            self.message("Generation active · Esc to cancel")
            return
        self.busy = True
        self.invalidate_resize()
        self.control = Control()
        self.control.profile = self.studio.s.timing
        self.active_prompt = self.request_line or prompt
        self.status("Matching glyphs" if spec and image else "Understanding concept")
        self.query_one("#conversation", RichLog).write(
            Text("❯ " + plain_label(self.active_prompt), "bold #cbb4f4")
        )
        # Let the compact prompt release its padding before capturing bounds.
        self.call_after_refresh(
            self.run_worker,
            partial(
                self.work, prompt, image, text, font, seed, fresh, retained, edit, source_key, spec
            ),
        )

    async def work(self, prompt, image, text, font, seed, fresh, retained, edit, source_key, spec):
        s = self.studio.s.model_copy()
        if seed is not None:
            s.seed = seed
        revision = self.revision
        worker = Studio(s, self.studio.store, self.studio.slot)
        loop = asyncio.get_running_loop()
        bounds = self.bounds()
        control = self.control

        def progress(message):
            if (
                self.is_running
                and self.busy
                and self.control is control
                and not control.stop.is_set()
            ):
                stages = {
                    "Understanding": "Understanding concept",
                    "Planning": "Designing composition",
                    "Cache lookup": "Checking local cache",
                    "Loading model": "Preparing local model",
                    "Generating image": "Generating image",
                    "Rendering": "Refining ASCII" if s.mode == "ascii" else "Rendering characters",
                    "Validating": "Checking artwork",
                }
                if message == "Rendering" and spec:
                    self.status("Matching glyphs")
                elif message in stages:
                    self.status(stages[message])
                elif message.startswith("Diffusion ·"):
                    self.status(message.replace("Diffusion", "Generating image"))
                elif spec:
                    self.status(message)

        try:
            if isinstance(spec, Spec) and not source_key:
                result = await asyncio.to_thread(
                    worker.precision,
                    image,
                    spec,
                    self.control,
                    lambda m: loop.call_soon_threadsafe(progress, m),
                    bounds,
                )
            else:
                result = await asyncio.to_thread(
                    worker.run,
                    prompt,
                    image=image,
                    text=text,
                    bounds=bounds,
                    font=font,
                    control=self.control,
                    record=False,
                    precision=spec,
                    retained=retained,
                    edit=edit,
                    source_key=source_key,
                    fresh=fresh,
                    log=lambda m: loop.call_soon_threadsafe(progress, m),
                )
            self.query_one("#viewport").scroll_home(animate=False)
            reveal_start = time.perf_counter()
            if (
                (result.master is None or (result.plan and image is None))
                and reveal_duration(s)
                and not self.control.skip.is_set()
            ):
                self.revealing = True
                try:
                    await self.play_reveal(result, s)
                finally:
                    self.revealing = False
            self.control.check()
            if self.control.profile:
                self.control.timings["reveal_wall"] = time.perf_counter() - reveal_start
            self.studio.remember(result)
            self.last_id = result.history_id
            self.trail.append(result.history_id)
            if result.plan:
                self.message(
                    f"{result.plan.subject} · {result.plan.composition} · {result.plan.lighting}"
                )
            self.result = result
            self.original_art = result.art
            self.show_art(result.art)
            details = f"  #{result.history_id}   {self.grid}"
            if result.plan or result.master is None:
                details += f"   ·   seed {result.seed}"
            self.message(details + "\n")
            if result.plan and not result.plan.recognized:
                self.message("No suitable visual representation identified · typography")
            self.status("Complete")
            self.query_one(Input).placeholder = "❯  Refine this artwork or describe a new subject"
        except Cancelled:
            self.status("Cancelled")
            self.show_art(self.result.art if self.result else "")
        except Exception as e:
            self.message(str(e))
            self.status("Failed · " + str(e).split("\n")[0])
            self.show_art(self.result.art if self.result else "")
        finally:
            self.busy = False
            self.active_prompt = ""
            if self.is_running and self.query("#viewport"):
                self.chrome()
                if not self.panel and not self.screen.has_class("expanded"):
                    self.query_one(Input).focus()
            if self.query("#viewport") and (self.bounds() != bounds or self.revision != revision):
                self.schedule_resize()

    async def play_reveal(self, result, s):
        control = self.control
        self.status("Revealing artwork · Ctrl+K to skip")
        if result.master:
            canvas = self.query_one(Artwork)
            canvas.formation = 0.0
            self.show_art(result.art, result)
            try:
                await self.reveal_frames(control, s, canvas=canvas)
            finally:
                canvas.formation = None
                canvas.refresh()
        else:
            sequence = self.reveals.play(result.art_key, result.image, result.art, s, control)
            await self.reveal_frames(control, s, sequence=sequence, result=result)

    async def reveal_frames(self, control, s, *, canvas=None, sequence=None, result=None):
        count = frame_count(s)
        period = reveal_duration(s) / (count - 1)
        start = time.monotonic()
        index = 0
        last_frame = None
        shown = 0
        while index < count and not control.skip.is_set():
            control.check()
            index = min(count - 1, max(index, int((time.monotonic() - start) / period)))
            control.frame_floor = index
            if canvas is not None:
                if index == count - 1:
                    break
                canvas.formation = index / (count - 1)
                canvas.refresh()
                shown += 1
            else:
                with control.measure("animation_preparation"):
                    frame = await asyncio.to_thread(next, sequence, None)
                if frame is None or control.skip.is_set():
                    break
                control.check()
                if index == count - 1:
                    # Finish the cache transaction. work() paints the exact final.
                    next(sequence, None)
                    break
                if frame != last_frame and time.monotonic() - start < reveal_duration(s):
                    self.show_art(frame, result)
                    shown += 1
                    last_frame = frame
            index += 1
            if s.animation == "extended" and s.countdown and count - index in (6, 4, 2):
                self.status(f"Reveal · {(count - index) // 2}")
            deadline = start + index * period
            with control.measure("animation_playback"):
                while not control.skip.is_set():
                    control.check()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    await asyncio.sleep(min(0.025, remaining))
        if control.profile:
            control.timings["frames_shown"] = shown

    def action_cancel(self):
        if self.panel == "history" and self.history_pending:
            self.action_history_decline()
        elif self.panel:
            self.close_panel()
        elif self.busy:
            self.control.stop.set()
            self.status("Cancelling · waiting for current operation to release resources")
        elif self.screen.has_class("expanded"):
            self.action_full()

    def action_skip(self):
        self.control.skip.set()

    def action_full(self):
        if self.panel:
            self.close_panel()
        self.screen.toggle_class("expanded")
        self.chrome()
        if self.screen.has_class("expanded"):
            self.query_one("#viewport").focus()
        if not self.screen.has_class("expanded"):
            self.query_one(Input).focus()
        self.schedule_resize()

    async def action_copy(self):
        if self.result and not self.busy:
            plain = self.result.art if self.result.master else Text.from_ansi(self.result.art).plain
            self.message(await copy_grid(plain, self.copy_to_clipboard))
        elif not self.busy:
            self.message("Create or reopen an artwork first")

    def export(self, art):
        try:
            path = self.studio.store.export(art)
        except (OSError, sqlite3.Error) as exc:
            self.message(f"Save failed · {exc}")
        else:
            self.message(f"Saved {path}")

    def export_precision(self, arg):
        parts = arg.lower().split()
        if len(parts) > 2:
            raise ValueError("Use /save png [native|1080p|4k|8k|WxH]")
        fmt = parts[0] if parts else "txt"
        if fmt in {"max", "original"} and len(parts) == 1:
            fmt = "txt"
        pixels = parts[1] if len(parts) > 1 else ""
        notice = export_notice(self.result.master.spec, self.result.settings, fmt, pixels)
        self.busy = True
        self.control = Control()
        self.status(f"Exporting · {notice}" if notice else "Exporting master · Esc cancel")
        self.run_worker(self.write_master(self.result, fmt, pixels))

    async def write_master(self, result, fmt, pixels):
        try:
            path = await asyncio.to_thread(
                self.studio.store.export_master, result, fmt, pixels, self.control.check
            )
            self.status(f"Saved {path}")
        except Cancelled:
            self.status("Export cancelled")
        except Exception as exc:
            self.status(f"Save failed · {exc}")
        finally:
            self.busy = False
            if self.is_running and self.query("#viewport"):
                self.chrome()
                self.schedule_resize()

    def action_save(self):
        if self.result and not self.busy:
            if self.result.master:
                self.export_precision("")
            else:
                self.export(self.result.art)
        elif not self.busy:
            self.message("Create or reopen an artwork first")

    def action_recall(self, direction=1):
        self.action_focus_input()
        hist = self.studio.store.history()
        box = self.query_one(Input)
        if self.recalled != box.value:
            self.recall_index = -1
            self.draft = box.value
        self.recall_index = max(-1, min(len(hist) - 1, self.recall_index + direction))
        self.recalled = (
            plain_label(hist[self.recall_index][1]) if self.recall_index >= 0 else self.draft
        )
        box.value = self.recalled
        box.cursor_position = len(box.value)

    async def on_event(self, event):
        # Textual otherwise performs layout and sends a complete screen for
        # every intermediate SIGWINCH. Keep input flowing during the burst.
        if (
            isinstance(event, events.Resize)
            and self.result
            and self.result.master
            and not self.revealing
            and not self.panel
            and not isinstance(self.screen, Importer)
        ):
            self.invalidate_resize()
            self.pending_geometry = event
            if self.geometry_timer:
                self.geometry_timer.stop()
            self.geometry_timer = self.set_timer(0.075, self.flush_geometry)
            return
        if isinstance(event, events.Resize) and self.geometry_timer:
            self.geometry_timer.stop()
            self.pending_geometry = self.geometry_timer = None
        await super().on_event(event)

    async def flush_geometry(self):
        event = self.pending_geometry
        self.pending_geometry = self.geometry_timer = None
        if event:
            await super().on_event(event)

    def on_resize(self, event):
        self.screen.set_class(
            self.busy or self.result is not None or event.size.height <= 30, "compact"
        )
        if self.revealing and self.studio.s.fit:
            self.action_skip()
        self.schedule_resize()

    def invalidate_resize(self):
        self.revision += 1
        if self.resize_control:
            self.resize_control.stop.set()
        if self.resize_timer:
            self.resize_timer.stop()
            self.resize_timer = None

    def schedule_resize(self):
        self.invalidate_resize()
        if self.result and self.result.master:
            if self.studio.s.fit or self.result.preview or self.display_fit:
                self.resize_timer = self.set_timer(0.035, self.start_preview)
            return
        self.resize_timer = self.set_timer(0.15, self.resize_art)

    def start_preview(self):
        if self.pending_geometry is None:
            self.run_worker(self.resize_art, group="preview", exclusive=True)

    async def resize_art(self):
        r = self.result
        if self.busy or r is None or isinstance(self.screen, Importer):
            return
        revision = self.revision
        self.resize_control = Control()
        bounds = self.bounds()
        s = r.settings.model_copy(update={"terminal_shading": self.studio.s.terminal_shading})
        try:
            await self.refit(r, s, bounds, revision, self.resize_control)
        except Cancelled:
            return
        except Exception as exc:
            if revision == self.revision:
                self.message(f"Resize failed · {exc}")

    async def refit(self, r, s, bounds, revision, control):
        if r.master:
            preview = None
            if bounds and r.image is not None:
                # A later SIGWINCH may already have updated ioctl while Textual
                # is still composing the previous window. Never mix snapshots.
                terminal_size = None if self.is_headless else (self.size.width, self.size.height)
                aspect = ratio(s, terminal_size=terminal_size)
                if aspect is None:
                    return
                frozen = s.model_copy(update={"cell_ratio": aspect})
                spec = precision_dimensions(
                    r.image,
                    frozen,
                    r.master.spec.mode,
                    bounds=bounds,
                    style=r.master.spec.style,
                    ink_revision=r.master.spec.ink_revision,
                    background=r.master.spec.background,
                )
                if spec.size != r.master.spec.size:
                    preview = self.previews.get(spec.size) if self.preview_owner is r else None
                    if preview is None:
                        preview = await asyncio.to_thread(
                            convert_grid, r.image, frozen, spec, control.check
                        )
                if terminal_size and ratio(s, terminal_size=terminal_size) != aspect:
                    return
            art = r.art
        elif r.image is None:
            art = await asyncio.to_thread(
                typography,
                r.prompt,
                (bounds or s.canvas)[0],
                r.font,
                (bounds or s.canvas)[1],
                s.font,
            )
        else:
            art, report = await asyncio.to_thread(select_render, r.image, s, bounds, control.check)
        if revision == self.revision and r is self.result and not self.busy:
            if r.master:
                r.preview = preview
            elif r.image is not None:
                r.report = report
            r.art = art
            width, height = self.show_art(art)
            if bounds:
                # Cancel any outstanding animated pan from the full canvas.
                view = self.query_one("#viewport")
                view.scroll_home(
                    animate=False,
                    immediate=True,
                    x_axis=width <= bounds[0],
                    y_axis=height <= bounds[1],
                )

    def live_tick(self):
        if isinstance(self.screen, Importer):
            return
        if (
            self.result
            and not self.result.master
            and self.studio.s.motion
            and self.studio.s.live
            and not self.busy
        ):
            t = Text.from_ansi(self.result.art, no_wrap=True, overflow="ignore")
            rows = t.plain.splitlines(keepends=True)
            if not rows:
                return
            y = self.tick % len(rows)
            self.tick += 1
            start = sum(map(len, rows[:y]))
            t.stylize("dim", start, start + len(rows[y]))
            self.query_one("#art", Static).update(t)

    def on_unmount(self):
        self.invalidate_resize()
        if self.geometry_timer:
            self.geometry_timer.stop()
        self.live_timer.stop()
        self.control.stop.set()
        self.studio.slot.close()

    @on(Input.Submitted)
    async def submit(self, event):
        line = event.value.strip()
        if self.busy and line.partition(" ")[0].lower() not in {"/" + cmd for cmd in BUSY_COMMANDS}:
            self.query_one("#keys", Static).update(
                "Draft kept   ·   Enter sends after completion   ·   Esc cancels"
            )
            return
        self.recalled = None
        event.input.value = ""
        if not line:
            return
        try:
            await self.interact(line)
        except Exception as exc:
            self.message(str(exc))

    async def interact(self, line):
        self.request_line = line
        try:
            await self.route(line)
        finally:
            self.request_line = ""

    async def route(self, line):
        r = self.result
        reply = line.strip().casefold().rstrip(".")
        if self.pending_tone and reply in {
            "ascii",
            "rendering",
            "the ascii",
            "lighting",
            "scene",
            "the scene",
        }:
            line = self.pending_tone + (
                " the ASCII" if reply in {"ascii", "rendering", "the ascii"} else " the lighting"
            )
        self.pending_tone = ""
        master = r.master if r else None
        decision = resolve_intent(
            line,
            bool(r and (r.image is not None or (master and r.plan))),
            precision=bool(master or (r is None and self.prompt_precision)),
        )
        if decision.intent in (Intent.CLARIFY, Intent.INVALID):
            if r and reply in {"make it darker", "make it brighter"}:
                self.pending_tone = "darken" if "darker" in reply else "brighten"
            self.message(decision.argument)
        elif decision.intent == Intent.PRECISION:
            options = PrecisionOptions.from_spec(master.spec) if master else PrecisionOptions()
            if decision.action == "mode":
                updates = {"mode": decision.argument}
            else:
                style = decision.argument
                updates = {
                    "style": "photographic" if style == "photographic" else "ascii",
                    "background": "neutral" if style == "neutral" else "black",
                    "ink_revision": 2,
                }
            self.render_source(options.model_copy(update=updates))
        elif r is None and self.prompt_precision and decision.action == "columns":
            self.message("Generate or reopen an artwork with a retained image first")
        elif decision.intent in (Intent.EDIT, Intent.STYLE):
            if not r.plan:
                self.message("This source has no artistic plan. Describe a new visual scene.")
                return
            self.start(
                line,
                retained=r.plan,
                edit=True,
                seed=r.seed,
                spec=PrecisionOptions.from_spec(master.spec) if master else None,
            )
        elif decision.intent == Intent.VISUAL:
            self.start(line, spec=self.prompt_precision)
        elif decision.intent == Intent.TEXT and not line.startswith("/"):
            if decision.argument == line:
                self.message("Standalone nonvisual concept · typography")
            self.start(decision.argument, text=True)
        else:
            await self.command(decision.action, decision.argument)

    def imported(self, selection):
        if selection:
            image, spec = selection
            self.start("Local image", image, spec=spec)
        else:
            self.schedule_resize()

    def configured_precision(self, selection):
        if selection:
            generation, self.prompt_precision = selection
            if generation != self.studio.s.generation:
                self.set_generation(generation)
                self.save_preferences()
            self.message(f"New prompts · {self.prompt_settings()}")
        self.schedule_resize()

    def converted_source(self, selection):
        if selection and self.result and self.result.image is selection[0]:
            self.render_source(selection[1])
        else:
            self.schedule_resize()

    def render_source(self, spec):
        r = self.result
        if not r or r.image is None:
            self.message(
                "Source image unavailable · the saved master can still be viewed or exported"
                if r and r.master
                else "Generate or reopen an artwork with a retained image first"
            )
            return
        self.start(
            r.prompt,
            r.image,
            seed=r.seed,
            retained=r.plan,
            source_key=r.image_key,
            spec=spec,
        )

    def reopen(self, result):
        self.result = result
        self.original_art = result.art
        session = self.studio.s.model_dump(
            include={
                "animation",
                "motion",
                "live",
                "speed",
                "countdown",
                "terminal_shading",
                "generation",
                "deep",
                "fit",
                "seed",
            }
        )
        self.studio.s = result.settings.model_copy(update=session)
        self.query_one("#viewport").scroll_home(animate=False)
        if result.master and self.studio.s.fit and result.image is not None:
            self.invalidate_resize()
            self.start_preview()
        else:
            self.show_art(result.art)
        self.query_one(Input).placeholder = "❯  Refine this artwork or describe a new subject"
        self.status(
            f"Restored #{result.history_id}"
            + (" · source unavailable" if result.master and result.image is None else "")
        )
        if not result.master:
            self.schedule_resize()

    def rerender(self):
        r = self.result
        if r and r.master and r.image is None:
            self.render_source(r.master.spec)
        elif r:
            self.start(
                r.prompt,
                r.image,
                r.image is None,
                r.font,
                r.seed,
                retained=r.plan,
                source_key=r.image_key,
            )
        else:
            self.message("Create or reopen an artwork first.")

    def set_generation(self, generation):
        self.studio.s.generation = generation
        if generation == "fast":
            self.studio.s.deep = False
        self.check_device()

    def save_preferences(self):
        self.studio.store.pref(
            "ui",
            self.studio.s.model_dump(
                include={
                    "fit",
                    "live",
                    "generation",
                    "preset",
                    "mode",
                    "quality",
                    "deep",
                    "speed",
                    "animation",
                    "motion",
                    "countdown",
                    "seed",
                }
            ),
        )

    async def command(self, cmd, arg):
        s = self.studio.s
        if cmd not in COMMANDS:
            self.message("Unknown command · F1 for help")
            return
        if self.busy and cmd not in BUSY_COMMANDS:
            self.message("Generation active · Esc to cancel")
            return
        if (
            self.result
            and self.result.master
            and (
                cmd in {"rerender", "columns", "larger"}
                or (cmd == "regenerate" and not self.result.plan)
            )
        ):
            r = self.result
            width = r.master.spec.width
            if cmd == "columns":
                width = int(arg)
            elif cmd == "larger":
                width *= 2
            self.render_source(PrecisionOptions.from_spec(r.master.spec, resolution=width))
            return
        if cmd == "exit":
            self.control.stop.set()
            self.exit()
        elif cmd == "help":
            self.action_panel("help")
        elif cmd == "copy":
            await self.action_copy()
        elif cmd == "full":
            if arg not in {"", "on"}:
                raise ValueError("Use /full or /full on")
            if not arg or not self.screen.has_class("expanded"):
                self.action_full()
        elif cmd in ("cancel", "skip"):
            getattr(self, "action_" + cmd)()
        elif cmd == "context":
            r = self.result
            self.message(f"New prompts · {self.prompt_settings()}")
            self.message(
                f"{r.plan.subject if r.plan else r.prompt} · seed {r.seed}"
                + (
                    f" · {r.plan.generation_mode.title()}"
                    if r.plan and r.plan.generation_mode
                    else ""
                )
                if r
                else "New conversation"
            )
            if r and r.master:
                self.message(
                    f"Artwork · {PrecisionOptions.from_spec(r.master.spec).label}"
                    + (" · source unavailable" if r.image is None else "")
                )
            if r and r.plan:
                self.message(r.plan.image_prompt)
                for instruction in r.plan.modifications:
                    self.message(instruction)
        elif cmd == "back":
            current_is_last = bool(
                self.trail and self.result and self.trail[-1] == self.result.history_id
            )
            previous = -2 if current_is_last else -1
            if len(self.trail) < -previous:
                self.message("No earlier artwork in this conversation")
            else:
                result = await asyncio.to_thread(self.studio.restore, self.trail[previous])
                if current_is_last:
                    self.trail.pop()
                self.reopen(result)
        elif cmd in ("clear", "new"):
            self.trail.clear()
            self.action_cancel()
            self.result = None
            self.show_art("")
            self.original_art = ""
            self.last_id = None
            self.query_one(Input).placeholder = "❯  Describe an artwork or type / for commands"
            self.query_one("#conversation", RichLog).clear()
            self.check_device()
            self.status("New conversation")
        elif cmd == "classic":
            if arg:
                raise ValueError("Use /classic")
            self.prompt_precision = None
            self.message(f"New prompts · {self.prompt_settings()}")
        elif cmd == "precision":
            self.invalidate_resize()
            if not arg:
                self.push_screen(
                    Importer("", s.model_copy(), for_prompts=True, options=self.prompt_precision),
                    self.configured_precision,
                )
            elif arg == "current" and self.result and self.result.image is not None:
                r = self.result
                options = (
                    PrecisionOptions.from_spec(r.master.spec) if r.master else self.prompt_precision
                )
                self.push_screen(
                    Importer("", s.model_copy(), image=r.image, options=options),
                    self.converted_source,
                )
            elif arg == "current":
                self.render_source(self.prompt_precision)
            else:
                raise ValueError("Use /precision or /precision current")
        elif cmd == "image":
            self.invalidate_resize()
            self.push_screen(Importer(arg, s.model_copy()), self.imported)
        elif cmd == "save":
            if self.result and self.result.master:
                self.export_precision(arg)
                return
            if arg not in {"", "original", "max"}:
                raise ValueError("Use /save, /save original or /save max")
            if arg == "max" and self.result and self.result.image is None:
                self.message("480-column export requires an image · use /save for lettering")
                return
            if arg == "original" and self.result:
                self.export(self.original_art)
            elif arg == "max" and self.result and self.result.image:
                art, _ = await asyncio.to_thread(
                    select_render,
                    self.result.image,
                    self.result.settings.model_copy(
                        update={"preset": "master", "canvas_width": 480, "canvas_height": None}
                    ),
                )
                self.export(art)
            else:
                self.action_save()
        elif cmd in ("list", "history"):
            if cmd == "history" and arg == "clear":
                if self.panel != "history":
                    self.action_panel("history")
                else:
                    self.load_history()
                    self.query_one("#history").focus()
                self.history_pending = tuple(row[0] for row in self.history_rows)
                self.chrome()
            elif arg:
                if not arg.isdecimal():
                    raise ValueError("Use /history, /history ID or /history clear")
                result = await asyncio.to_thread(self.studio.restore, int(arg))
                self.reopen(result)
                self.trail.append(result.history_id)
                if self.last_id is None:
                    self.last_id = result.history_id
            else:
                self.action_panel("history")
        elif cmd in {"variation", "regenerate"}:
            r = self.result
            if not r:
                self.message("Create or reopen an artwork first.")
            elif r.plan and r.plan.recognized:
                fresh = cmd == "variation"
                self.start(
                    r.prompt,
                    seed=secrets.randbits(32) if fresh else r.seed,
                    fresh=fresh,
                    retained=r.plan,
                    spec=PrecisionOptions.from_spec(r.master.spec) if r.master else None,
                )
            elif cmd == "regenerate":
                self.rerender()
            else:
                self.message("A new variation needs a generated visual plan.")
        elif cmd == "larger":
            if self.result:
                width = max(map(len, ANSI.sub("", self.result.art).splitlines()))
                await self.command(
                    "columns",
                    str(next((n for n in (100, 160, 240, 320, 400, 480) if n > width), 480)),
                )
            else:
                self.message("Create or reopen an artwork first.")
        elif cmd in {"rerender", "columns", "palette", "contrast", "tone"}:
            if cmd == "columns":
                width = int(arg)
                if not 1 <= width <= 480:
                    raise ValueError("Choose 1–480 columns")
                s.canvas_width = width
                s.canvas_height = None
                s.fit = False
            elif cmd == "palette":
                s.palette = arg
                s.mode = "ascii"
            elif cmd == "contrast":
                s.local_contrast = True
                s.contrast_strength = min(2, s.contrast_strength * 1.25)
            elif cmd == "tone":
                if arg not in {"dark", "light"}:
                    raise ValueError("Use /tone dark or /tone light")
                s.gamma = min(2, s.gamma * 1.2) if arg == "dark" else max(0.4, s.gamma / 1.2)
            self.rerender()
        elif cmd == "text":
            font = "bold"
            if arg.startswith("@"):
                font, _, arg = arg[1:].partition(" ")
            if font not in {"bold", "slant", "big", "small", "standard"} or not arg:
                raise ValueError("Use /text [@bold|@slant|@big|@small|@standard] WORD")
            self.start(arg, text=True, font=font)
        elif cmd == "stats":
            await self.device()
            self.message(" · ".join(self.device_lines))
            self.message(self.result.report if self.result else "No artwork yet")
            if self.control.timings:
                self.message(self.control.timings)
        elif cmd == "models":
            async with httpx.AsyncClient(base_url=URL, trust_env=False, timeout=3) as c:
                r = await c.get("/api/tags")
                self.message(
                    "\n".join(
                        m["name"] for m in r.json()["models"] if not m["name"].endswith(":cloud")
                    )
                )
        elif cmd == "settings":
            self.message(s.model_dump_json(indent=2))
        else:
            if cmd in PRESETS:
                s.canvas_width = None
                s.canvas_height = None
                s.preset = cmd
            elif cmd in ("mono", "ascii", "color", "gray", "blocks", "braille"):
                s.mode = "ascii" if cmd == "mono" else cmd
            elif cmd in ("fast", "balanced", "quality"):
                self.set_generation(cmd)
            elif cmd == "think":
                s.deep = not s.deep
                self.check_device()
            elif cmd == "fit":
                if arg not in {"", "on", "off"}:
                    raise ValueError("Use /fit, /fit on or /fit off")
                fit = not s.fit if not arg else arg == "on"
                if fit and self.result and self.result.master and self.result.image is None:
                    self.message("Source image unavailable · pan the saved master in Full view")
                    return
                if fit == s.fit:
                    return
                s.fit = fit
            elif cmd == "animation":
                if arg not in {"quick", "cinematic", "extended", "instant"}:
                    raise ValueError("Use /animation cinematic, quick, extended or instant")
                s.animation = arg
            elif cmd in {"motion", "countdown"}:
                if arg not in {"on", "off"}:
                    raise ValueError(f"Use /{cmd} on or off")
                if cmd == "countdown":
                    s.countdown = arg == "on"
                else:
                    s.motion = arg == "on"
                    if not s.motion:
                        self.action_skip()
                        if self.result and not self.busy:
                            self.show_art(self.result.art)
            elif cmd in ("animate", "pause"):
                s.live = not s.live
                if not s.live and self.result:
                    self.show_art(self.result.art)
            elif cmd == "speed":
                s.speed = float(arg)
            elif cmd == "seed":
                s.seed = None if arg == "random" else int(arg)
            if cmd in {"motion", "pause", "animate"}:
                if s.live and s.motion:
                    self.live_timer.resume()
                else:
                    self.live_timer.pause()
            self.save_preferences()
            if not self.busy:
                self.status(
                    "Complete"
                    if cmd == "fit" and self.result
                    else f"/{cmd} {arg}".strip() + " applied"
                )
            if self.result and (
                cmd in PRESETS or cmd in {"mono", "ascii", "gray", "color", "blocks", "braille"}
            ):
                self.rerender()
            elif cmd == "fit":
                if self.result and self.result.master:
                    self.invalidate_resize()
                    self.start_preview()
                else:
                    self.schedule_resize()
        if cmd in {"context", "settings", "stats", "models"} and not self.panel:
            self.action_panel("conversation")
            if not self.busy:
                self.status("Complete" if self.result else "")
