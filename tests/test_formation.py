import asyncio
import time

import numpy as np
import pytest
from PIL import Image
from textual.widgets import Input

from asciigen.agent.studio import Studio
from asciigen.config import Settings
from asciigen.engine.animation import (
    Cancelled,
    Control,
    Formation,
    RevealCache,
    frame_count,
    frames,
    reveal_duration,
    typography,
)
from asciigen.engine.store import Store
from asciigen.ui.app import StudioApp


def fixture():
    im = Image.fromarray(np.tile(np.arange(96, dtype="B") * 2, (24, 1)))
    final = "\n".join(" " * 48 + "@" * 48 for _ in range(24))
    return im, final


@pytest.mark.parametrize(
    "preset,duration", [("quick", 1.1), ("extended", 6.3), ("instant", 0), ("cinematic", 3.8)]
)
def test_stages(preset, duration):
    im, final = fixture()
    s = Settings(animation=preset)
    stages = list(frames(im, final, s, Control()))
    assert reveal_duration(s) == duration and len(stages) == frame_count(s)
    assert stages[-1] == final
    for frame in stages:
        assert frame.isascii()
        assert [len(row) for row in frame.splitlines()] == [96] * 24
    if duration:
        assert len(set(stages)) > 5
        assert len(set(stages[0].splitlines()[0][:8])) == 1
        assert stages[0].splitlines()[0][0] != stages[0].splitlines()[0][-1]


@pytest.mark.parametrize(
    "label", ["Extraordinary", "xqzvtrp", "supercalifragilisticexpialidocious", "ORBIT"]
)
def test_lettering(label):
    final = typography(label, 50)
    stages = list(frames(None, final, Settings(), Control()))
    assert stages[-1] == final and len(set(stages)) > 2
    assert all(len(f.splitlines()) == len(final.splitlines()) for f in stages)


def test_reduced_motion_cache_and_partial_render():
    im, final = fixture()
    cache = RevealCache()
    c = Control()
    s = Settings()
    seq = cache.play("id", im, final, s, c)
    next(seq)
    c.frame_floor = frame_count(s) - 1
    assert list(seq) == [final] and not cache.saved
    assert list(cache.play("id", im, final, Settings(motion=False), Control())) == [final]
    seq = cache.play("id", im, final, s, Control())
    assert len(list(seq)) == frame_count(s)
    c = Control()
    seq = cache.play("id", im, final, s, c)
    next(seq)
    c.stop.set()
    with pytest.raises(Cancelled):
        next(seq)


def test_color_final_bytes():
    text = "\033[38;2;9;88;180m.\033[0m@"
    assert list(frames(fixture()[0], text, Settings(mode="color"), Control()))[-1] == text


def test_playback_controls_and_overrun(tmp_path, monkeypatch):
    original = Formation.sample

    def slow(self, t):
        time.sleep(0.13)
        return original(self, t)

    monkeypatch.setattr(Formation, "sample", slow)

    async def check():
        app = StudioApp(Studio(Settings(animation="quick", timing=True), Store(tmp_path)))
        async with app.run_test(size=(96, 40)) as pilot:
            app.start("Extraordinary", text=True)
            while not app.revealing:
                await asyncio.sleep(0.01)
            box = app.query_one(Input)
            box.value = "next subject"
            await pilot.press("enter")
            assert box.value == "next subject" and app.busy
            while app.busy:
                await asyncio.sleep(0.01)
            assert (
                app.control.timings["reveal_wall"] < 1.6
                and app.control.timings["frames_shown"] < 11
            )
            prev = app.result
            assert app.original_art == prev.art
            await app.command("animation", "extended")
            app.start("other", text=True)
            while not app.revealing:
                await asyncio.sleep(0.01)
            await pilot.resize_terminal(62, 32)
            await pilot.pause(0.5)
            assert not app.busy and app.result.prompt == "other"
            await app.command("animate", "")
            static = app.result.art
            app.live_tick()
            await app.command("pause", "")
            assert app.result.art == static and not app.studio.s.live
            await app.command("motion", "off")
            await app.command("back", "")
            assert not app.studio.s.motion
            await app.command("animation", "quick")
            app.start("instant", text=True)
            while app.busy:
                await asyncio.sleep(0.01)
            assert "animation_preparation" not in app.control.timings

    asyncio.run(check())
