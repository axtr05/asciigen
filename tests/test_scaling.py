import asyncio
import struct

from textual.widgets import Input

from asciigen.agent.studio import Studio
from asciigen.config import Settings
from asciigen.engine import render
from asciigen.engine.evaluate import select_render
from asciigen.engine.store import Store
from asciigen.ui.app import StudioApp


def test_geometry_snapshot_during_candidate_scoring(monkeypatch, tmp_path):
    # 240 columns at these pixel ratios produce 92 and 103 rows. The old
    # scorer multiplied their incompatible 368x480 and 412x480 rasters.
    widths = iter([768, 768, 858, 858])

    def ioctl(*_):
        return struct.pack("HHHH", 40, 100, next(widths), 800)

    monkeypatch.setattr(render, "terminal_geometry", ioctl)
    im = render.demo()
    settings = Settings()
    first, _ = select_render(im, settings)
    assert len(first.splitlines()) == 92
    engine = Studio(settings, Store(tmp_path))
    small = engine.run("sphere", image=im)
    large = engine.run("sphere", image=im)
    assert small.art == first and len(large.art.splitlines()) == 103
    assert large.art_key != small.art_key
    assert engine.run("sphere", image=im).cache_hit
    assert large.settings.cell_ratio is None and settings.cell_ratio is None


async def wait_for(predicate):
    async with asyncio.timeout(8):
        while not predicate():
            await asyncio.sleep(0.02)


def check_center(app):
    view = app.query_one("#viewport").scrollable_content_region
    art = app.query_one("#art").region
    assert abs((art.x - view.x) - (view.right - art.right)) <= 1
    assert abs((art.y - view.y) - (view.bottom - art.bottom)) <= 1


def test_font_scale_bursts(tmp_path, monkeypatch):
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Local test",))

    async def run():
        engine = Studio(Settings(speed=0, seed=17), Store(tmp_path))
        app = StudioApp(engine)
        ratio = [0.45]
        original = render.ratio
        monkeypatch.setattr(render, "ratio", lambda s: original(s) if s.cell_ratio else ratio[0])
        async with app.run_test(size=(140, 50)) as p:
            box = app.query_one(Input)
            box.value = "draft"

            async def burst():
                for n in [*range(1, 11), *range(9, -1, -1)]:
                    ratio[0] = 0.38 if n % 2 else 0.43
                    await p.resize_terminal(140 + 14 * n, 50 + 7 * n)
                await p.pause(0.2)
                assert box.value == "draft"
                assert not app.state.startswith("Resize failed")
                assert app.control.llm_calls == app.control.image_calls == 0

            app.start("sphere", render.demo())
            await wait_for(lambda: not app.busy)
            first = app.result.history_id
            await burst()
            await wait_for(lambda: app.grid == "107×46")
            await p.pause()
            check_center(app)

            await p.press("f8")
            await wait_for(lambda: app.grid == "240×103")
            viewport = app.query_one("#viewport")
            # The grid label changes before Textual lays out the new scroll region.
            await wait_for(lambda: viewport.max_scroll_x >= 50 and viewport.max_scroll_y >= 15)
            viewport.scroll_to(x=50, y=15, animate=False)
            await wait_for(lambda: viewport.scroll_x == 50 and viewport.scroll_y == 15)
            await burst()
            await wait_for(lambda: app.grid == "240×103")
            assert viewport.max_scroll_x > 0 and viewport.max_scroll_y > 0

            await p.press("f11", "f8")
            await burst()
            await wait_for(lambda: app.grid == "114×49")
            await p.pause()
            check_center(app)
            await p.press("escape")
            engine.s.speed = 1
            app.start("again", render.demo())
            await wait_for(lambda: app.revealing)
            await burst()
            await wait_for(lambda: not app.busy and app.grid == "107×46")
            assert app.result.prompt == "again"

            engine.s.speed = 0
            await app.interact("extraordinary")
            await wait_for(lambda: not app.busy)
            await burst()
            assert app.result.image is None
            check_center(app)
            await app.interact(f"/history {first}")
            await burst()
            await wait_for(lambda: app.grid == "107×46")
            await p.pause()
            check_center(app)
            assert app.result.history_id == first and box.has_focus
            assert all(
                "Resize failed" not in line.text for line in app.query_one("#conversation").lines
            )

    asyncio.run(run())


def test_late_refit_and_fitted_blank_columns(tmp_path, monkeypatch):
    import threading

    from asciigen.ui import app as ui

    monkeypatch.setattr(ui, "inventory", lambda _: ("Local test",))
    started = threading.Event()
    release = threading.Event()
    padded = " " * 22 + "XX  XX" + "  "

    def select(image, settings, bounds, check):
        if bounds == (100, 36):
            started.set()
            assert release.wait(5)
            # Simulate a last candidate that finished after cancellation.
            return "obsolete", {}
        return padded, {"width": bounds[0] if bounds else None}

    async def run():
        app = StudioApp(Studio(Settings(speed=0, candidates=1), Store(tmp_path)))
        async with app.run_test(size=(100, 40)) as p:
            app.start("sphere", render.demo())
            await wait_for(lambda: not app.busy)
            original = app.original_art
            app.invalidate_resize()
            monkeypatch.setattr(ui, "select_render", select)
            first = asyncio.create_task(app.resize_art())
            try:
                await wait_for(started.is_set)
                control = app.resize_control
                assert app.result.art == original
                await p.resize_terminal(120, 40)
                await wait_for(lambda: app.result.art == padded)
                assert control.stop.is_set()
            finally:
                release.set()
                await first
            await p.pause()
            assert app.result.report == {"width": 120}
            assert app.result.art == padded and app.original_art == original
            check_center(app)
            canvas = app.query_one("#art")
            assert canvas.render_line(0).text == " " * 12 + "XX  XX" + " " * 12
            await p.press("f8")
            await wait_for(lambda: app.result.report["width"] is None)
            await p.pause()
            assert canvas.render_line(0).text == padded

    asyncio.run(run())


def test_responsive_lettering(tmp_path, monkeypatch):
    from asciigen.engine.animation import typography

    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Local test",))

    async def run():
        studio = Studio(Settings(speed=0), Store(tmp_path))
        app = StudioApp(studio)
        async with app.run_test(size=(142, 65)) as p:
            for prompt, grid in [
                ("extraordinary", "129×10"),
                ("/text hello", "132×27"),
                ("/text zyxwvutsrqponmlkjihgfedcba", "129×21"),
                ("/text @slant extraordinary", "69×6"),
            ]:
                await app.interact(prompt)
                await wait_for(lambda: not app.busy)
                await p.pause()
                check_center(app)
                assert app.grid == grid
                assert app.control.llm_calls == app.control.image_calls == 0
                assert all(32 <= ord(c) <= 126 or c == "\n" for c in app.result.art)
            await p.resize_terminal(80, 24)
            await app.interact("/history 1")
            await wait_for(lambda: app.grid == "77×7")
            assert app.result.font == "bold"
            assert app.result.art == typography("extraordinary", 80, height=20)
            long = "xqjz" * 200
            lines = typography(long, 80, height=20).splitlines()
            assert "".join(lines) == long and max(map(len, lines)) <= 80

    asyncio.run(run())
