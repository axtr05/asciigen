import asyncio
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
            await pilot.press("down", "left", "enter")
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
