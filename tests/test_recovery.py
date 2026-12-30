import asyncio
import json
from unittest.mock import Mock

import httpx
import pytest
from textual.widgets import Input

from asciigen.agent import planner, studio
from asciigen.cli import main
from asciigen.config import Settings
from asciigen.engine import store
from asciigen.engine.animation import Control
from asciigen.engine.render import demo
from asciigen.ui.app import StudioApp


def test_truncated_and_invalid_grids_are_rebuilt(tmp_path):
    engine = studio.Studio(Settings(cell_ratio=0.5), store.Store(tmp_path))

    def render():
        return engine.run("sphere", image=demo(), bounds=(40, 20))

    original = render()
    file = tmp_path / (original.art_key + ".txt")
    for damaged in (original.art[:5], "\x07" + original.art[1:]):
        file.write_text(damaged)
        repaired = render()
        assert not repaired.cache_hit and repaired.art == original.art
    assert render().cache_hit
    engine.s.mode = "color"
    color = render()
    assert "\033" in color.art and render().art == color.art and render().cache_hit


def test_cache_metadata_cannot_redirect_reads_or_eviction(tmp_path):
    db = store.Store(tmp_path / "cache", limit=1)
    sentinel = tmp_path / "unrelated.txt"
    sentinel.write_text("keep")
    db.put("old", "keep")
    db.put("other", "keep")
    with db.db() as c:
        c.execute("UPDATE cache SET file=?", (str(sentinel),))
    assert db.get("old") is None
    db.put("new", "x" * (2**20))
    assert sentinel.read_text() == "keep"
    db.put("link", "keep")
    path = db.root / "link.txt"
    path.unlink()
    try:
        path.symlink_to(sentinel)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows account lacks symlink permission")
        raise
    assert db.get("link") is None


def test_exclusive_export_in_new_data_root(tmp_path, monkeypatch):
    db = store.Store(tmp_path / "cache")
    monkeypatch.setattr(store, "ROOT", tmp_path / "data" / "studio")
    monkeypatch.setattr(store, "uuid4", lambda: Mock(hex="01234567"))
    monkeypatch.setattr(store.time, "strftime", lambda fmt: "same")
    path = db.export("hello  ")
    with pytest.raises(FileExistsError):
        db.export("another")
    assert path.read_bytes() == b"hello  \n"


def test_explicit_missing_configuration(tmp_path, capsys):
    assert main(["--config", str(tmp_path / "missing.toml"), "--text", "X"]) == 1
    captured = capsys.readouterr()
    assert "missing.toml" in captured.err and not captured.out


def test_bad_local_service_response(monkeypatch):
    original = httpx.Client
    inventory = {"models": None}

    def serve(req):
        if req.url.path == "/api/tags":
            return httpx.Response(200, json=inventory)
        if req.url.path == "/api/generate" and "prompt" in json.loads(req.content):
            return httpx.Response(200, text='{"response":null}\n')
        return httpx.Response(200, json={})

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(serve), **kw)
    )
    for attempts in (0, 2):
        control = Control()
        result = planner.plan("banana", Settings(), control, lambda _: None)
        assert result.recognized and control.used_fallback and control.llm_calls == attempts
        inventory["models"] = [{"name": "qwen3:8b"}]


def test_preference_and_generation_recovery(tmp_path, monkeypatch):
    db = store.Store(tmp_path)
    db.pref("ui", {"animation": "unknown"})
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("No GPU",))
    monkeypatch.setattr(studio, "plan", lambda text, *a, **k: planner.fallback(text))
    monkeypatch.setattr(studio, "snapshot", lambda _: tmp_path)
    monkeypatch.setattr(
        studio, "generate", Mock(side_effect=RuntimeError("Insufficient free VRAM"))
    )

    async def run():
        app = StudioApp(studio.Studio(Settings(speed=0), db))
        async with app.run_test():
            assert "preferences" in app.state and app.query_one(Input).has_focus

            async def turn(text):
                await app.interact(text)
                async with asyncio.timeout(4):
                    while app.busy:
                        await asyncio.sleep(0.02)

            await turn("/text BEFORE")
            prior = app.result
            await turn("banana")
            assert "VRAM" in app.state and app.result is prior and len(db.history()) == 1
            await turn("/text AFTER")
            assert app.state == "Complete" and app.result.prompt == "AFTER"

    asyncio.run(run())


def test_untrusted_status_and_art_text(tmp_path, capsys):
    from asciigen.cli import log_status
    from asciigen.ui.app import plain_label

    label = "from a model\033[31mred\033[0m"
    log_status(label)
    assert "\033" not in capsys.readouterr().err
    assert "\033" not in plain_label(label)
    db = store.Store(tmp_path)
    db.put("grid", "test\x07")
    engine = studio.Studio(Settings(mode="color"), db)
    with pytest.raises(ValueError, match="evicted"):
        engine.restore(db.record("title", 0, "", "grid"))
