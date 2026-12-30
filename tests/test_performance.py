import asyncio
import inspect
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from asciigen.agent import planner, studio
from asciigen.config import Settings
from asciigen.engine import imagegen
from asciigen.engine.animation import Cancelled, Control
from asciigen.engine.store import Store, key
from asciigen.ui.app import StudioApp


@pytest.mark.parametrize(
    "mode,steps,pixels", [("fast", 1, 512), ("balanced", 4, 512), ("quality", 28, 1024)]
)
def test_mode_preserves_renderer(mode, steps, pixels):
    s = Settings(generation=mode, seed=0, preset="ultra")
    resolved = s.inference_settings()
    assert (resolved.steps, resolved.resolution) == (steps, pixels)
    assert resolved.quality and resolved.candidates == 3 and resolved.canvas == (240, 120)
    assert resolved.scheduler == "checkpoint" and s.steps is None
    assert Settings(checkpoint="local", steps=2).inference_settings().checkpoint == "local"
    with pytest.raises(ValidationError):
        Settings(ram_floor_mb=0)


def test_cache_and_fresh_variations(tmp_path, monkeypatch):
    backend = Mock(return_value=Image.linear_gradient("L").convert("RGB"))
    monkeypatch.setattr(studio, "generate", backend)
    monkeypatch.setattr(studio, "plan", lambda text, *_, **kw: planner.fallback(text))
    monkeypatch.setattr(studio, "snapshot", lambda _: tmp_path)
    app = studio.Studio(Settings(seed=8, generation="fast"), Store(tmp_path))

    def run(prompt="a banana", **kw):
        return app.run(prompt, bounds=(32, 20), **kw)

    first = run()
    again = run("a  banana")
    assert first.report == again.report and again.cache_hit
    app.s.gamma = 1.1
    run()
    assert backend.call_count == 1
    monkeypatch.setattr(studio.secrets, "randbits", lambda _: 22)
    fresh = run(fresh=True, record=False)
    assert fresh.seed == 22 and not fresh.cache_hit and len(app.store.history()) == 3
    app.s.seed = 22
    assert run().cache_hit
    app.s.generation = "balanced"
    run()
    assert backend.call_count == 3
    app.s.generation = "configured"
    app.s.profile = "sdxl"
    app.s.scheduler = "dpm"
    orig = run()
    app.s.scheduler = "checkpoint"
    assert run().image_key != orig.image_key


def test_cached_report_backfill(tmp_path, monkeypatch):
    import hashlib

    s = studio.Studio(Settings(seed=0), Store(tmp_path))

    def run():
        return s.run("image", image=Image.linear_gradient("L"), bounds=(32, 20))

    row = run()
    rk = key("evaluation1", row.art_key, hashlib.sha256(row.art.encode()).hexdigest())
    s.store.put(rk, "broken json")
    backfilled = run()
    assert backfilled.report["ssim"] == row.report["ssim"]
    monkeypatch.setattr(
        studio, "evaluate", Mock(side_effect=AssertionError("unexpected rescoring"))
    )
    assert run().report == backfilled.report


def test_instrumentation_preserves_scheduler_signature():
    class Component:
        def step(self, sample, generator=None):
            return generator

    sched = Component()

    def no_op():
        return None

    pipe = SimpleNamespace(
        scheduler=sched,
        encode_prompt=no_op,
        unet=SimpleNamespace(forward=no_op),
        vae=SimpleNamespace(decode=no_op),
        image_processor=SimpleNamespace(postprocess=no_op),
    )
    control = Control()
    control.profile = True
    with imagegen.profile_pipeline(
        pipe, SimpleNamespace(cuda=SimpleNamespace(synchronize=no_op)), control
    ):
        assert "generator" in inspect.signature(sched.step).parameters
        assert sched.step(1, generator=7) == 7
    assert not vars(sched) and control.timings["scheduler_step"] >= 0


def test_cancelled_stream_unloads_before_return(monkeypatch):
    ctrl = Control()
    calls = []

    class Stream(httpx.SyncByteStream):
        def __iter__(self):
            yield b'{"response":"{"}\n'
            ctrl.stop.set()
            yield b'{"response":"}"}\n'

    def server(request):
        path = request.url.path
        data = json.loads(request.content) if request.content else {}
        calls.append((path, data))
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b", "digest": "id"}]})
        if "prompt" in data:
            return httpx.Response(200, stream=Stream())
        return httpx.Response(200, json={"models": []})

    old = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: old(transport=httpx.MockTransport(server), **kw)
    )
    with pytest.raises(Cancelled):
        planner.plan("banana", Settings(), ctrl, lambda m: None)
    assert calls[-2:] == [
        ("/api/generate", {"model": "qwen3:8b", "keep_alive": 0}),
        ("/api/ps", {}),
    ]


def test_cancel_reveal_preserves_conversation(tmp_path):
    async def exercise():
        app = StudioApp(studio.Studio(Settings(speed=0.1), Store(tmp_path)))
        async with app.run_test() as pilot:
            app.start("cancel me", text=True)
            for _ in range(100):
                if "Revealing" in str(app.query_one("#status").content):
                    break
                await asyncio.sleep(0.02)
            assert app.busy
            app.action_cancel()
            await pilot.pause(0.2)
            assert not app.busy and app.result is None and app.studio.store.history() == []
            await app.command("balanced", "")
            assert app.studio.s.generation == "balanced"

    asyncio.run(exercise())


@pytest.mark.skipif(os.getenv("ASCIIGEN_GPU_TEST") != "1", reason="requires local Turbo and CUDA")
def test_seeded_reuse_pressure_and_load_cancellation(monkeypatch):
    import torch
    from diffusers import StableDiffusionXLPipeline

    s = Settings(steps=4)
    path = imagegen.snapshot(s)
    slot = imagegen.PipelineSlot()
    ctrl = Control()

    def run(s=s, ctrl=ctrl, log=lambda _: None):
        return imagegen.generate(path, s, "ink wash, banana", 188, ctrl, log, slot)

    original = StableDiffusionXLPipeline.from_pretrained
    loads = 0

    def loader(*args, **kwargs):
        nonlocal loads
        loads += 1
        if loads == 1:
            raise torch.OutOfMemoryError("injected during checkpoint loading")
        return original(*args, **kwargs)

    monkeypatch.setattr(StableDiffusionXLPipeline, "from_pretrained", loader)
    base = run()
    assert slot.pipe is not None and loads == 2
    assert all(
        t.device.type == "cpu"
        for mod in slot.pipe.components.values()
        if isinstance(mod, torch.nn.Module)
        for t in (*mod.parameters(), *mod.buffers())
    )
    ctrl.profile = True
    assert run().tobytes() == base.tobytes() and loads == 2
    assert "pipeline_init" not in ctrl.timings
    # More free RAM than this host physically has is a deterministic pressure signal.
    limited = s.model_copy(update={"ram_floor_mb": 32768})
    assert run(s=limited).tobytes() == base.tobytes() and slot.pipe is None and loads == 3
    during_load = Control()

    def cancel_after_load(*args, **kw):
        pipe = original(*args, **kw)
        during_load.stop.set()
        return pipe

    monkeypatch.setattr(StableDiffusionXLPipeline, "from_pretrained", cancel_after_load)
    with pytest.raises(Cancelled):
        run(ctrl=during_load)
    assert slot.pipe is None
    monkeypatch.setattr(StableDiffusionXLPipeline, "from_pretrained", original)
    first = True

    def fail_denoising(message):
        nonlocal first
        if first and message.startswith("Diffusion ·"):
            first = False
            raise torch.OutOfMemoryError("injected at step callback")

    assert run(log=fail_denoising).tobytes() == base.tobytes()
    slot.clear()


def test_stage02_source_cache_migration(tmp_path, monkeypatch):
    s = Settings(seed=187, generation="balanced")
    store = Store(tmp_path)
    plan = planner.fallback("banana")
    image = Image.linear_gradient("L").convert("RGB")
    image_id = key(
        "image3",
        "banana",
        planner.illustration_prompt(plan),
        s.checkpoint,
        "revision",
        187,
        512,
        None,
        "turbo",
        True,
    )
    store.put(image_id, image)
    monkeypatch.setattr(studio, "plan", lambda *_, **kw: plan)
    monkeypatch.setattr(studio, "snapshot", lambda s: tmp_path / "revision")
    monkeypatch.setattr(
        studio, "generate", Mock(side_effect=AssertionError("unexpected inference"))
    )
    result = studio.Studio(s, store).run("banana", bounds=(30, 20))
    assert result.image_key == image_id and result.image.tobytes() == image.tobytes()


def test_resource_wait_can_cancel(monkeypatch, tmp_path):
    import threading

    from asciigen import config

    monkeypatch.setattr(config, "ROOT", tmp_path)
    ctrl = Control()
    attempts = []

    def other_session():
        try:
            with imagegen.device_lease(ctrl):
                attempts.append("acquired")
        except Cancelled:
            attempts.append("cancelled")

    with imagegen.device_lease(Control()):
        t = threading.Thread(target=other_session)
        t.start()
        ctrl.stop.set()
        t.join(timeout=1)
    assert attempts == ["cancelled"]
    with imagegen.device_lease(Control()):
        pass


def test_remote_alias_excluded(monkeypatch):
    seen = []

    def server(req):
        seen.append(req.url.path)
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b", "digest": "id"}]})
        assert req.url.path == "/api/show"
        return httpx.Response(200, json={"remote_host": "external"})

    old = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: old(transport=httpx.MockTransport(server), **kw)
    )
    assert planner.plan("banana", Settings(), Control(), lambda _: None).confidence == 0.45
    assert "/api/generate" not in seen


def test_read_ahead_respects_ram_floor(tmp_path, monkeypatch):
    import psutil

    weights = tmp_path / "unet" / "model.fp16.safetensors"
    weights.parent.mkdir()
    weights.write_bytes(bytes(64))
    advise = Mock()
    monkeypatch.setattr(os, "posix_fadvise", advise, raising=False)
    monkeypatch.setattr(os, "POSIX_FADV_WILLNEED", 3, raising=False)
    s = Settings()
    monkeypatch.setattr(
        psutil, "virtual_memory", lambda: SimpleNamespace(available=s.ram_floor_mb * 2**20)
    )
    imagegen.prefetch_weights(tmp_path, s, Control())
    advise.assert_not_called()
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=9999 * 2**20))
    imagegen.prefetch_weights(tmp_path, s, Control())
    advise.assert_called_once()


def test_reveal_cache_is_bounded(monkeypatch):
    from asciigen.engine import animation

    calls = Mock(side_effect=lambda *_: iter(["large frame"]))
    monkeypatch.setattr(animation, "frames", calls)
    ctrl = Control()
    cache = animation.RevealCache(limit=5)
    for _ in range(2):
        assert list(cache.play("id", None, "text", Settings(), ctrl)) == ["large frame"]
    assert not cache.saved and calls.call_count == 2
    cache.limit = 20
    assert list(cache.play("id", None, "text", Settings(), ctrl)) == ["large frame"]
    ctrl.skip.set()
    assert list(cache.play("id", None, "text", Settings(), ctrl)) == [] and calls.call_count == 3


@pytest.mark.skipif(os.getenv("ASCIIGEN_GPU_TEST") != "1", reason="requires local Ollama")
def test_cancel_real_planning():
    import threading
    import time

    ctrl = Control()

    def cancel():
        until = time.monotonic() + 10
        while not ctrl.planner_used and time.monotonic() < until:
            time.sleep(0.01)
        ctrl.stop.set()

    with imagegen.device_lease(ctrl):
        worker = threading.Thread(target=cancel)
        worker.start()
        try:
            with pytest.raises(Cancelled):
                planner.plan("a moonlit forest", Settings(), ctrl, lambda _: None)
        finally:
            worker.join()
        with httpx.Client(base_url=planner.URL, trust_env=False) as client:
            runners = client.get("/api/ps").raise_for_status().json()["models"]
        assert not any(m["name"] == Settings().model and m["size_vram"] for m in runners)
