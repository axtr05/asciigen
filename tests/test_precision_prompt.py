import asyncio
import json
from contextlib import nullcontext
from unittest.mock import Mock

import numpy as np
import pytest

from asciigen.agent import studio
from asciigen.agent.planner import fallback
from asciigen.cli import main
from asciigen.config import Settings
from asciigen.engine.animation import Cancelled, Control
from asciigen.engine.grid_export import raster
from asciigen.engine.precision import Grid, PrecisionOptions
from asciigen.engine.render import demo
from asciigen.engine.store import Store
from asciigen.ui.app import StudioApp
from asciigen.ui.artwork import Artwork
from asciigen.ui.importer import Importer


@pytest.fixture
def backend(monkeypatch, tmp_path):
    source = demo().resize((72, 64))
    generated = Mock(return_value=source)
    planner = Mock(side_effect=lambda text, *a, **kw: fallback(text))
    monkeypatch.setattr(studio, "plan", planner)
    monkeypatch.setattr(studio, "generate", generated)
    monkeypatch.setattr(studio, "snapshot", lambda _: tmp_path)
    monkeypatch.setattr(studio, "device_lease", lambda _: nullcontext())
    return generated, planner


def test_precision_modes_use_same_source_and_restore_context(tmp_path, backend):
    generate, plan = backend
    engine = studio.Studio(Settings(seed=81, cell_ratio=0.5), Store(tmp_path))
    base = engine.run("banana", precision=PrecisionOptions(resolution=480))
    assert base.master.spec.width == 480 and base.image.size == (72, 64)
    assert len(base.art.splitlines()) == base.master.spec.height
    keys = set()
    for style, background, expected in (
        ("ascii", "black", 0),
        ("ascii", "neutral", 128),
        ("photographic", "black", None),
    ):
        for mode in ("rgb", "gray"):
            options = PrecisionOptions(mode=mode, style=style, background=background, resolution=80)
            result = engine.run(
                base.prompt,
                image=base.image,
                source_key=base.image_key,
                retained=base.plan,
                precision=options,
                bounds=(35, 16),
            )
            keys.add(result.art_key)
            assert result.image_key == base.image_key
            assert result.plan == base.plan and result.seed == base.seed
            assert result.preview.spec.width <= 35
            assert (
                engine.restore(result.history_id).master.data.tobytes()
                == result.master.data.tobytes()
            )
            data = result.master.data
            if mode == "gray":
                assert np.all(data[:, :, 1:2] == data[:, :, 2:4])
            if expected is not None:
                assert result.art.isascii() and np.all(data[:, :, 4:] == expected)
                blank = data.copy()
                blank[:, :, 0] = 32
                assert (
                    raster(Grid(result.master.spec, blank), engine.s).getextrema()
                    == ((expected, expected),) * 3
                )
            else:
                assert np.unique(data[:, :, 4:]).size > 1
    assert len(keys) == 6
    generate.assert_called_once()
    plan.assert_called_once()
    assert engine.run("banana", precision=PrecisionOptions(resolution=480)).cache_hit
    assert engine.run("banana").master is None
    assert generate.call_count == 1
    engine.s.seed = 82
    assert engine.run("banana", precision=PrecisionOptions()).image_key != base.image_key
    engine.s.steps = 2
    assert engine.run("banana", precision=PrecisionOptions()).image_key != base.image_key
    assert generate.call_count == 3


def test_precision_cancel_and_failure_do_not_publish_history(tmp_path, backend):
    generate, _ = backend
    engine = studio.Studio(Settings(seed=81, cell_ratio=0.5), Store(tmp_path))
    ctrl = Control()

    def cancel_during_matching(message):
        if message.startswith("Matching glyphs"):
            ctrl.stop.set()

    with pytest.raises(Cancelled):
        engine.run(
            "banana",
            precision=PrecisionOptions(resolution=480),
            control=ctrl,
            log=cancel_during_matching,
        )
    assert engine.state == studio.State.CANCELLED and not engine.store.history()
    result = engine.run("banana", precision=PrecisionOptions(resolution=480))
    assert generate.call_count == 1 and result.master
    with pytest.raises(ValueError, match="columns"):
        engine.run("banana", precision=PrecisionOptions(resolution=16384))
    assert engine.state == studio.State.ERROR and len(engine.store.history()) == 1
    assert engine.run("banana", precision=PrecisionOptions(resolution=480)).cache_hit


def test_prompt_precision_cli(tmp_path, backend, monkeypatch):
    generate, _ = backend
    monkeypatch.setenv("ASCIIGEN_HOME", str(tmp_path))
    dest = tmp_path / "art.ansi"
    assert (
        main(
            [
                "--offline",
                "--prompt",
                "banana",
                "--precision",
                "rgb",
                "--background",
                "neutral",
                "--columns",
                "480",
                "--seed",
                "81",
                "--output",
                str(dest),
            ]
        )
        == 0
    )
    assert b"48;2;128;128;128m" in dest.read_bytes()
    assert generate.call_args.args[-1].closed


def test_precision_prompt_chooser_rerender_and_classic(tmp_path, backend, monkeypatch):
    generate, _ = backend
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Local test",))

    async def exercise():
        app = StudioApp(
            studio.Studio(Settings(seed=81, motion=False, cell_ratio=0.5), Store(tmp_path))
        )

        async def finish(previous):
            async with asyncio.timeout(8):
                while app.busy or app.result is previous:
                    await asyncio.sleep(0.02)
            assert app.result
            return app.result

        async def open_options(command):
            await app.interact(command)
            async with asyncio.timeout(4):
                while not isinstance(app.screen, Importer) or app.screen.spec is None:
                    await asyncio.sleep(0.02)

        async with app.run_test(size=(80, 24)) as pilot:
            await open_options("/precision")
            await pilot.press("up", "right", "right", "down", "down", "left", "enter")
            assert app.studio.s.generation == "balanced"
            assert "Precision · Neutral · RGB · Automatic · Balanced" in app.prompt_settings()
            await app.interact("banana")
            result = await finish(None)
            assert result.master.spec.background == "neutral"
            await open_options("/precision current")
            await pilot.press("right", "down", "left", "enter")
            rerendered = await finish(result)
            assert rerendered.master.spec.mode == "gray"
            assert rerendered.master.spec.style == "photographic"
            assert rerendered.image_key == result.image_key
            assert rerendered.plan == result.plan and rerendered.seed == result.seed
            await app.interact("/columns 480")
            wide = await finish(rerendered)
            assert wide.master.spec.width == 480 and wide.plan == result.plan
            await pilot.press("f11", "f8")
            async with asyncio.timeout(4):
                while wide.preview is not None:
                    await asyncio.sleep(0.02)
            assert generate.call_count == 1
            await pilot.press("escape")
            await app.interact("/classic")
            await app.interact("banana")
            classic = await finish(wide)
            assert classic.master is None and generate.call_count == 1

    asyncio.run(exercise())


def test_precision_conversation_routes_source_edits_and_views(tmp_path, backend, monkeypatch):
    generate, planner = backend
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Local test",))

    def direction(text, *_args, **_kwargs):
        if text.startswith("{"):
            request = json.loads(text)
            return fallback(request["subject"]).model_copy(
                update={"image_prompt": request["latest_edit"]}
            )
        return fallback(text)

    planner.side_effect = direction

    async def exercise():
        engine = studio.Studio(Settings(seed=81, motion=False, cell_ratio=0.5), Store(tmp_path))
        app = StudioApp(engine, initial_spec=PrecisionOptions(resolution=80))
        async with app.run_test(size=(80, 24)):

            async def turn(text):
                await app.interact(text)
                async with asyncio.timeout(12):
                    while app.busy:
                        await asyncio.sleep(0.02)
                return app.result

            first = await turn("dragon")
            gray = await turn("Make it grayscale.")
            assert gray.master.spec.mode == "gray"
            neutral = await turn("Switch to Neutral")
            assert neutral.master.spec.background == "neutral"
            wide = await turn("Render at 1920 columns")
            assert wide.master.spec.width == 1920
            photo = await turn("Change to Photographic")
            assert photo.master.spec.style == "photographic"
            assert photo.master.spec.mode == "gray" and photo.master.spec.width == 1920
            assert all(
                r.image_key == first.image_key and r.plan == first.plan and r.seed == first.seed
                for r in (gray, neutral, wide, photo)
            )
            assert generate.call_count == planner.call_count == 1

            await turn("Show full resolution")
            await turn("Show full resolution")
            assert not engine.s.fit and app.result is photo
            await turn("Fit to window")
            assert engine.s.fit and app.result.master is photo.master
            assert len(engine.store.history()) == 5

            # Return to the earlier small grid before actual scene edits.
            await turn(f"/history {neutral.history_id}")
            moon = await turn("Add a moon behind the dragon")
            mountain = await turn("Change the background to a snowy mountain")
            assert generate.call_count == planner.call_count == 3
            assert moon.image_key != neutral.image_key and mountain.image_key != moon.image_key
            assert (
                mountain.master.spec.mode == "gray" and mountain.master.spec.background == "neutral"
            )
            assert mountain.plan.modifications == [
                "Add a moon behind the dragon",
                "Change the background to a snowy mountain",
            ]

    asyncio.run(exercise())


def test_evicted_source_preserves_precision_history_master(tmp_path, backend, monkeypatch):
    generate, planner = backend
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Local test",))
    engine = studio.Studio(Settings(seed=81, motion=False, cell_ratio=0.5), Store(tmp_path))
    saved = engine.run("banana", precision=PrecisionOptions(resolution=80))
    with engine.store.db() as db:
        db.execute("DELETE FROM cache WHERE key=?", (saved.image_key,))

    async def exercise():
        app = StudioApp(engine)
        async with app.run_test(size=(80, 24)):
            await app.interact(f"/history {saved.history_id}")
            restored = app.result
            assert restored.image is None and restored.image_key == saved.image_key
            assert restored.master.data.tobytes() == saved.master.data.tobytes()
            assert app.query_one(Artwork).precision is restored.master
            for request in ("/precision current", "Make it grayscale", "/rerender", "/columns 200"):
                await app.interact(request)
                assert "Source image unavailable" in app.state and not app.busy
                assert app.result is restored
            assert len(engine.store.history()) == 1 and not app.display_fit
            assert generate.call_count == planner.call_count == 1

    asyncio.run(exercise())


def test_precision_reveal_cancel_skip_and_retry(tmp_path, backend, monkeypatch):
    generate, _ = backend
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Local test",))

    async def exercise():
        engine = studio.Studio(
            Settings(seed=81, animation="quick", cell_ratio=0.5), Store(tmp_path)
        )
        app = StudioApp(engine, initial_spec=PrecisionOptions(resolution=480))
        async with app.run_test(size=(80, 24)) as pilot:

            async def wait_for(predicate):
                async with asyncio.timeout(8):
                    while not predicate():
                        await asyncio.sleep(0.02)

            await app.interact("banana")
            await wait_for(lambda: app.revealing)
            canvas = app.query_one(Artwork)
            assert canvas.formation is not None and canvas.precision.spec.width < 480
            await pilot.press("escape")
            await wait_for(lambda: not app.busy)
            assert app.result is None and engine.store.history() == [] and canvas.formation is None

            await app.interact("banana")
            await wait_for(lambda: app.revealing)
            await pilot.press("ctrl+k")
            await wait_for(lambda: not app.busy)
            assert app.result.master.spec.width == 480 and canvas.formation is None
            assert canvas.precision is app.result.preview
            assert engine.restore(app.result.history_id).art == app.result.art
            assert len(engine.store.history()) == 1 and generate.call_count == 1

    asyncio.run(exercise())
