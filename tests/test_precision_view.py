"""Precision display regression tests, all with isolated history."""

import asyncio
import struct
import threading

import numpy as np
from rich.text import Text
from textual.widgets import Input

from asciigen.agent.studio import Studio
from asciigen.config import Settings
from asciigen.engine import render
from asciigen.engine.animation import Control
from asciigen.engine.precision import dimensions
from asciigen.engine.store import Store
from asciigen.ui import app as ui
from asciigen.ui.artwork import Artwork, TrueColorRow, terminal_row


async def until(predicate):
    async with asyncio.timeout(6):
        while not predicate():
            await asyncio.sleep(0.01)


def test_compact_strip_clips_truecolor():
    row = bytes([65, 201, 120, 20, 0, 0, 0, 66, 201, 120, 20, 0, 0, 0, 67, 3, 4, 5, 6, 7, 8])
    line = TrueColorRow(row, False)
    assert line.text == "ABC"
    assert line.render(None).count("38;2;201;120;20m") == 1
    parts = line.divide([2, 3])
    assert parts[0].text == "AB"
    cropped = line.crop(2, 3)
    assert cropped.text == "C"
    span = Text.from_ansi(cropped.render(None)).spans[0]
    assert span.style.color.triplet == (3, 4, 5)
    assert span.style.bgcolor.triplet == (6, 7, 8)
    assert TrueColorRow(row[:7], True).render(None).startswith("\033[1m")
    assert terminal_row.cache_info().maxsize == 512


def test_geometry_snapshots_and_uncapped_fit(monkeypatch):
    raw = struct.pack("HHHH", 32, 142, 1846, 928)
    monkeypatch.setattr(render, "terminal_geometry", lambda: raw)
    s = Settings()
    assert render.ratio(s, terminal_size=(205, 47)) is None
    assert render.ratio(s, terminal_size=(142, 32)) == 13 / 29
    assert render.ratio(Settings(cell_ratio=0.38), terminal_size=(205, 47)) == 0.38
    for width, height in [(80, 24), (140, 56), (300, 136), (370, 72)]:
        fitted = dimensions(render.demo(), s, "rgb", bounds=(width, height))
        assert fitted.width <= width and fitted.height <= height
        assert fitted.width == width or fitted.height == height
        assert abs(fitted.width * 13 - fitted.height * 29) <= 15


def test_latest_preview_wins_and_cached_toggle(monkeypatch, tmp_path):
    monkeypatch.setattr(ui, "inventory", lambda _: ())

    async def run():
        engine = Studio(Settings(cell_ratio=0.5), Store(tmp_path))
        im = render.demo()
        r = engine.precision(im, dimensions(im, engine.s, "rgb", 240), Control(), lambda _: None)
        engine.remember(r)
        master = r.master.data.copy()
        app = ui.StudioApp(engine)
        calls = []
        entered = threading.Event()
        release = threading.Event()
        real = ui.convert_grid

        def slow(im, s, spec, check):
            calls.append(spec.size)
            if len(calls) == 2:
                entered.set()
                release.wait(3)
                # A late native result may ignore cancellation.
                return real(im, s, spec)
            return real(im, s, spec, check)

        monkeypatch.setattr(ui, "convert_grid", slow)
        async with app.run_test(size=(100, 30)) as pilot:
            app.reopen(r)
            await until(lambda: r.preview is not None)
            await pilot.pause(0.15)
            await pilot.resize_terminal(120, 40)
            await until(entered.is_set)
            try:
                await pilot.press("f8")
                await until(lambda: r.preview is None)
                assert app.query_one(Artwork).precision is r.master
                await pilot.resize_terminal(100, 30)
                await pilot.pause(0.2)
                await pilot.press("f8")
                await until(lambda: r.preview is not None)
            finally:
                release.set()
            await pilot.pause(0.25)
            assert r.preview.spec.size == (52, 26)
            assert len(calls) == 2
            assert np.array_equal(r.master.data, master)
            assert app.query_one(Artwork).precision is r.preview
            assert app.query_one(Input).has_focus

    asyncio.run(run())


def test_resize_during_conversion_and_cancel(monkeypatch, tmp_path):
    monkeypatch.setattr(ui, "inventory", lambda _: ())

    async def run():
        engine = Studio(Settings(cell_ratio=0.5), Store(tmp_path))
        im = render.demo()
        app = ui.StudioApp(engine)
        async with app.run_test(size=(90, 28)) as pilot:
            for cancel in (False, True):
                started = threading.Event()
                done = threading.Event()
                previous = app.result
                real = Studio.precision

                def wait_for_resize(self, *args):
                    started.set()
                    done.wait(3)
                    return real(self, *args)

                with monkeypatch.context() as patch:
                    patch.setattr(Studio, "precision", wait_for_resize)
                    app.start("Local image", im, spec=dimensions(im, engine.s, "gray", 160))
                    await until(started.is_set)
                    app.query_one(Input).value = "draft"
                    try:
                        await pilot.resize_terminal(120, 40 if not cancel else 42)
                        if cancel:
                            await pilot.press("escape")
                    finally:
                        done.set()
                    await until(lambda: not app.busy)
                if cancel:
                    assert app.result is previous
                await until(lambda: app.result.preview.spec.height == (38 if cancel else 36))
                assert app.query_one(Input).value == "draft"
                assert len(engine.store.history()) == 1

    asyncio.run(run())
