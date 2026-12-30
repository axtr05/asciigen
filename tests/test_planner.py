import json

import httpx
import pytest

from asciigen.agent import planner
from asciigen.config import Settings
from asciigen.engine.animation import Control
from asciigen.engine.store import Store


@pytest.mark.parametrize("malformed", [False, True])
def test_ollama_protocol(tmp_path, monkeypatch, malformed):
    calls = []
    original = httpx.Client

    def serve(req):
        path = req.url.path
        assert req.url.host == "127.0.0.1"
        payload = json.loads(req.content) if req.content else {}
        calls.append((path, payload))
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b", "digest": "abc"}]})
        if path == "/api/show":
            return httpx.Response(200, json={})
        if "prompt" not in payload:
            return httpx.Response(200, json={"done": True})
        answer = "wrong" if malformed else planner.fallback("cat").model_dump_json()
        return httpx.Response(200, text=json.dumps({"done": True, "response": answer}) + "\n")

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(serve), **kw)
    )
    store = Store(tmp_path)
    p = planner.plan("cat", Settings(), Control(), print, store=store)
    assert p.recognized
    if not malformed:
        planner.plan("cat", Settings(), Control(), print, store=store)
    assert sum("prompt" in payload for _, payload in calls) == (2 if malformed else 1)
    assert any(payload == {"model": "qwen3:8b", "keep_alive": 0} for _, payload in calls)


def test_unavailable(monkeypatch):
    monkeypatch.setattr(
        planner, "local_model", lambda *_: (_ for _ in ()).throw(httpx.ConnectError("offline"))
    )
    assert planner.plan("qvxz", Settings(), Control(), print).tool == "render_typography"
