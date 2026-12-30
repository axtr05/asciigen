import asyncio
import csv
import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image
from pydantic import ValidationError

from asciigen.agent import studio
from asciigen.agent.intent import Intent, resolve_intent
from asciigen.agent.planner import Direction, fallback
from asciigen.config import Settings
from asciigen.engine.store import Store
from asciigen.ui.app import StudioApp

with (Path(__file__).resolve().parent / "fixtures/intent-cases.tsv").open() as file:
    CASES = list(csv.DictReader(file, delimiter="\t"))


@pytest.mark.parametrize("row", CASES, ids=[r["input"] for r in CASES])
def test_routing(row):
    d = resolve_intent(row["input"], row["visual_context"] == "1")
    assert (d.intent, d.path, d.action or "-") == (row["intent"], row["path"], row["action"])


@pytest.mark.parametrize("text", ["", "a\nb", "a" * 801])
def test_invalid(text):
    assert resolve_intent(text).intent == Intent.INVALID


def test_model_cannot_dispatch_commands():
    fields = dict(
        category="object",
        subject="banana",
        style="ink",
        composition="center",
        lighting="soft",
        image_prompt="banana in ink",
    )
    assert Direction(**fields).expand().tool == "generate_image"
    for changes in [dict(tool="export"), dict(category="execute"), dict(image_prompt="")]:
        with pytest.raises(ValidationError):
            Direction(**(fields | changes))


def test_multiturn_ui(tmp_path, monkeypatch):
    planned = []

    def plan(text, s, *_, **kw):
        planned.append((text, s.deep))
        if s.deep:
            req = json.loads(text)
            return fallback(req["subject"]).model_copy(update={"image_prompt": req["latest_edit"]})
        return fallback(text)

    monkeypatch.setattr(studio, "plan", plan)
    backend = Mock(return_value=Image.linear_gradient("L").resize((64, 64)).convert("RGB"))
    monkeypatch.setattr(studio, "generate", backend)
    monkeypatch.setattr(studio, "snapshot", lambda s: tmp_path)

    async def exercise():
        engine = studio.Studio(Settings(speed=0, seed=187), Store(tmp_path))
        app = StudioApp(engine)
        async with app.run_test() as pilot:

            async def turn(text):
                await app.interact(text)
                for _ in range(500):
                    if not app.busy:
                        break
                    await asyncio.sleep(0.01)
                assert not app.busy
                return app.result

            original = await turn("anime girl")
            edited = await turn("make her look towards the moon")
            assert planned[-1][1] and edited.plan.subject == "anime girl"
            high = await turn("render it at 480 columns")
            assert high.image_key == edited.image_key and len(high.art.splitlines()[0]) == 480
            assert len(planned) == 2 and backend.call_count == 2
            variant = await turn("make another version")
            assert (
                variant.seed != high.seed and variant.plan == high.plan and backend.call_count == 3
            )
            assert (await turn("/back")).history_id == high.history_id
            b = await turn("banana")
            assert planned[-1] == ("banana", False) and b.plan.modifications == []
            typ = await turn("extraordinary")
            assert typ.image is None and len(planned) == 3
            assert await turn("/new") is None
            await turn("add rain")
            assert app.result is None and backend.call_count == 4
            restored = await turn(f"/history {original.history_id}")
            assert restored.seed == 187 and restored.plan == original.plan
            await turn("/clear")
            assert app.result is None and len(engine.store.history()) == 6
            await pilot.pause()

    asyncio.run(exercise())


def test_legacy_history_and_eviction(tmp_path):
    e = studio.Studio(Settings(), Store(tmp_path))
    e.store.put("a", "ART")
    idx = e.store.record("title", 3, "", "a")
    assert e.restore(idx).art == "ART" and e.restore(idx).plan is None
    with pytest.raises(ValueError, match="evicted"):
        e.restore(e.store.record("lost", 3, "missing", "a"))


def test_scalar_model_reply_retries(monkeypatch):
    import httpx

    from asciigen.agent.planner import plan
    from asciigen.engine.animation import Control

    def serve(req):
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b", "digest": "local"}]})
        payload = json.loads(req.content) if req.content else {}
        if "prompt" in payload:
            return httpx.Response(200, text='{"response":"null","done":true}\n')
        return httpx.Response(200, json={})

    old = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: old(transport=httpx.MockTransport(serve), **kw)
    )
    c = Control()
    assert plan("banana", Settings(), c, lambda _: None).recognized
    assert c.llm_calls == 2 and c.used_fallback


@pytest.mark.skipif(os.getenv("ASCIIGEN_GPU_TEST") != "1", reason="requires local Qwen and Turbo")
def test_physical_conversation(tmp_path):
    async def exercise():
        app = StudioApp(
            studio.Studio(Settings(generation="fast", speed=0, seed=187), Store(tmp_path))
        )
        async with app.run_test():

            async def turn(text):
                await app.interact(text)
                async with asyncio.timeout(180):
                    while app.busy:
                        await asyncio.sleep(0.05)
                return app.result

            portrait = await turn("anime girl")
            assert portrait and portrait.image and app.control.llm_calls >= 1
            edited = await turn("make her look towards the moon")
            assert edited.image_key != portrait.image_key and app.control.image_calls == 1
            assert edited.plan.modifications[-1] == "make her look towards the moon"
            rerendered = await turn("render it at 480 columns")
            assert (
                rerendered.image_key == edited.image_key
                and len(rerendered.art.splitlines()[0]) == 480
            )
            assert app.control.llm_calls == app.control.image_calls == 0
            assert (await turn("/back")).history_id == edited.history_id

    asyncio.run(exercise())
